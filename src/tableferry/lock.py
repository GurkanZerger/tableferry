"""Access files with a password. Says whether a file has one, tries the password it is given, and makes a copy without
the lock that lives only as long as one opening. The password is used in memory and nowhere else: it is not kept, not written down,
not logged, not said back and not handed to any other program."""

import base64, hashlib, hmac, os, struct
from .kit import Stop, ext


def rc4(key, data):
    try:  # the quick one takes only the usual key lengths; Access's own four-byte keys go the slow way
        from cryptography.hazmat.primitives.ciphers import Cipher

        try:
            from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
        except ImportError:
            from cryptography.hazmat.primitives.ciphers.algorithms import ARC4
        return Cipher(ARC4(bytes(key)), None).encryptor().update(bytes(data))
    except Exception:
        pass
    S = list(range(256))
    j = 0
    for i in range(256):
        j = (j + S[i] + key[i % len(key)]) & 255
        S[i], S[j] = S[j], S[i]
    i = j = 0
    out = bytearray(len(data))
    for n, b in enumerate(data):
        i = (i + 1) & 255
        j = (j + S[i]) & 255
        S[i], S[j] = S[j], S[i]
        out[n] = b ^ S[(S[i] + S[j]) & 255]
    return bytes(out)


def aes(key, iv, data):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    d = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    return d.update(data) + d.finalize()


MASK = rc4(bytes.fromhex("c7da396b"), bytes(128))  # every Access file hides bytes 0x18.. of its first page with this
fit = lambda k, n: k[:n] if len(k) >= n else k + b"\x36" * (n - len(k))


class Wrong(Exception):
    pass


def lock(f):
    """None when nothing locks the file; else what does: word (the database password of an .mdb, as the file holds it), scrambled (.mdb pages), office (the lock of an .accdb)"""
    with open(f, "rb") as h:
        p = bytearray(h.read(4096))
    if len(p) < 2048 or bytes(p[4:19]) not in (b"Standard Jet DB", b"Standard ACE DB"):
        return None
    v = p[0x14]
    for i in range(126 if v == 0 else 128):
        p[0x18 + i] ^= MASK[i]
    key = bytes(p[0x3E:0x42])
    w = None
    if v == 0:
        w = bytes(p[0x42:0x56])
    elif v == 1:  # the password is hidden once more behind the day the file was made
        d = struct.unpack_from("<d", p, 0x72)[0]
        m = struct.pack("<i", max(-(2**31), min(2**31 - 1, int(d))) if d == d and abs(d) != float("inf") else 0)
        w = bytes(b ^ m[i % 4] for i, b in enumerate(p[0x42:0x6A]))
    L = dict(
        kind=v,
        page=2048 if v == 0 else 4096,
        key=key,
        word=w if w and any(w) else None,
        scrambled=v < 2 and any(key),
        office=bytes(p[0x29B : 0x29B + struct.unpack_from("<H", p, 0x299)[0]]) if v >= 2 and any(key) else None,
    )
    return L if L["word"] or L["scrambled"] or L["office"] is not None else None


def fits(L, pw):
    w = L["word"]
    if L["kind"] == 0:
        return any(hmac.compare_digest(pw.encode(c, "replace").ljust(20, b"\0")[:20], w) for c in ("cp1254", "cp1252"))
    return hmac.compare_digest(pw.encode("utf-16-le").ljust(40, b"\0")[:40], w)


def opener(info, key, pw):
    """the lock of an .accdb, as Office writes it into the first page -> what opens one page; Wrong when the password does not fit"""
    if len(info) < 8:
        raise Stop("This Access file is locked, but the note that says how is damaged; it cannot be opened here.")
    major, minor = struct.unpack_from("<HH", info)
    P = pw.encode("utf-16-le")
    block = lambda n: bytes(
        a ^ b for a, b in zip(key, struct.pack("<I", n))
    )  # a page's key comes from its number and four bytes of the first page
    if (major, minor) == (4, 4):  # Access 2010 and later
        from defusedxml import ElementTree

        try:
            x = ElementTree.fromstring(info[8:].rstrip(b"\0"))
            kd = next(e for e in x.iter() if e.tag.endswith("}keyData")).attrib
            ek = next(e for e in x.iter() if e.tag.endswith("}encryptedKey")).attrib
            un = base64.b64decode
            spin = int(ek["spinCount"])
            H = lambda a: lambda *b: hashlib.new(a.replace("-", "").lower(), b"".join(b)).digest()
            he, hk = H(ek["hashAlgorithm"]), H(kd["hashAlgorithm"])
            he(b""), hk(b"")
        except Exception:
            raise Stop(
                "This Access file is locked, but the note that says how could not be read; it cannot be opened here."
            )
        if (ek["cipherAlgorithm"], ek["cipherChaining"], kd["cipherAlgorithm"], kd["cipherChaining"]) != (
            "AES",
            "ChainingModeCBC",
        ) * 2 or spin > 10_000_000:
            raise Stop("This Access file is locked in a way this tool does not know; it cannot be opened here.")
        salt = un(ek["saltValue"])
        h = he(salt, P)
        for i in range(spin):
            h = he(struct.pack("<I", i), h)
        dec = lambda b, d: aes(
            fit(he(h, bytes.fromhex(b)), int(ek["keyBits"]) // 8), fit(salt, int(ek["blockSize"])), un(d)
        )
        if not hmac.compare_digest(
            he(dec("fea7d2763b4b9e79", ek["encryptedVerifierHashInput"])[: int(ek["saltSize"])]),
            dec("d7aa0f6d3061344e", ek["encryptedVerifierHashValue"])[: int(ek["hashSize"])],
        ):
            raise Wrong
        secret = dec("146e0be7abacd0d6", ek["encryptedKeyValue"])[: int(kd["keyBits"]) // 8]
        ks, bs = un(kd["saltValue"]), int(kd["blockSize"])
        return lambda n, page: aes(secret, fit(hk(ks, block(n)), bs), page)
    if minor == 2 and major in (2, 3, 4) and len(info) >= 44:  # Access 2007
        size = struct.unpack_from("<I", info, 8)[0]
        alg, hashed, bits = struct.unpack_from("<III", info, 20)
        v = 12 + size
        if (
            alg == 0x6801
            and hashed in (0x8004, 0)
            and len(info) >= v + 60
            and struct.unpack_from("<I", info, v)[0] == 16
        ):
            salt, sealed = info[v + 4 : v + 20], info[v + 20 : v + 36] + info[v + 40 : v + 60]
            bits = bits or 40
            h0 = hashlib.sha1(salt + P).digest()
            k = lambda b: (lambda x: x.ljust(16, b"\0") if bits == 40 else x)(
                hashlib.sha1(h0 + b).digest()[: bits // 8]
            )
            d = rc4(k(bytes(4)), sealed)
            if not hmac.compare_digest(hashlib.sha1(d[:16]).digest(), d[16:36]):
                raise Wrong
            return lambda n, page: rc4(k(block(n)), page)
    raise Stop(
        f"This Access file is locked in a way this tool does not know (kind {major}.{minor}); it cannot be opened here."
    )


def word(a):
    """the password for this one opening: the first line of the text file the caller names; None when none is named"""
    p = (a or {}).get("password_file")
    if not p:
        return None
    p = os.path.expanduser(p)
    if not os.path.isfile(p):
        raise Stop(f"No such password file: {p}")
    b = open(p, "rb").read(4096).split(b"\n")[0].rstrip(b"\r")
    try:
        w = b.decode("utf-8-sig")
    except UnicodeDecodeError:
        w = b.decode("cp1254", "replace")
    if not w:
        raise Stop(f"The password file is empty: {p}")
    return w


def unlocked(f, a, tmp):
    """the file itself when nothing locks it. A locked one: the password of this opening is tried, and a copy without the lock is made in tmp, which goes when the opening ends"""
    with open(f, "rb") as h:
        head = h.read(19)
    if head[4:19] not in (b"Standard Jet DB", b"Standard ACE DB"):
        raise Stop(f"{os.path.basename(f)} is not an Access file: it is damaged, or it carries the wrong ending")
    L = lock(f)
    if not L:
        return f
    name = os.path.basename(f)
    pw = word(a)
    if pw is None:
        raise Stop(
            f"{name} has a password. Give it for this one opening as password_file (a text file that holds the password) to a tool of Zerger Database: schema, query, convert, compare or insides. It is used once and not kept."
        )
    no = Stop(f"The password is not right for {name}. Nothing was opened.")
    if L["word"] and not fits(L, pw):
        raise no
    if not L["scrambled"] and L["office"] is None:
        return f  # an old database password locks the door, not the pages
    try:
        page = (
            (lambda n, p: rc4(bytes(x ^ y for x, y in zip(L["key"], struct.pack("<I", n))), p))
            if L["scrambled"]
            else opener(L["office"], L["key"], pw)
        )
    except Wrong:
        raise no
    o = os.path.join(tmp, "open" + ext(f))
    size = L["page"]
    with open(f, "rb") as i, os.fdopen(os.open(o, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as h:
        p = bytearray(i.read(size))
        p[0x3E:0x42] = MASK[0x26:0x2A]
        p[0x299:0x29B] = b"\0\0" if L["office"] is not None else p[0x299:0x29B]
        h.write(p)
        n = 1  # the first page is never locked; only the mark of the lock comes off
        while p := i.read(size):
            p = page(n, p) if len(p) == size else p
            if n == 2 and p[:2] != b"\x02\x01":
                raise Stop(
                    f"{name} could not be opened: its lock is of a kind this tool reads wrongly."
                )  # the third page of every Access file is the list of its tables
            h.write(p)
            n += 1
    return o
