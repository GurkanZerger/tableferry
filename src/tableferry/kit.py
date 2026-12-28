"""What the tools share: plain errors, a working folder that goes away, and the MCP side (JSON-RPC over stdio)."""

import contextlib, json, os, re, shutil, signal, subprocess, sys, tempfile, zipfile
from . import __version__ as VERSION

HERE = os.path.dirname(os.path.abspath(__file__))


class Stop(Exception):
    pass


def src(a, k="input"):
    f = os.path.expanduser(a[k])
    if not os.path.exists(f):
        raise Stop(f"No such file: {f}")
    if os.path.isdir(f):
        raise Stop(f"{f} is a folder, not a file")
    return sound(f)


ZIPPED = {
    ".docx",
    ".docm",
    ".dotx",
    ".dotm",
    ".xlsx",
    ".xlsm",
    ".xltx",
    ".pptx",
    ".pptm",
    ".ppsx",
    ".potx",
    ".odt",
    ".ods",
    ".odp",
    ".epub",
}


def sound(f):
    """a file that cannot be what its ending says is named here, before an engine stumbles over it"""
    e = ext(f)
    if e in ZIPPED and os.path.isfile(f) and not zipfile.is_zipfile(f):
        n = os.path.basename(f)
        h = open(f, "rb").read(8)
        if not h:
            raise Stop(f"{n} is empty (0 bytes)")
        if h == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            raise Stop(
                f"{n} is locked with a password, or it is an old Office file that carries a new ending; it cannot be opened here"
            )
        raise Stop(f"{n} is not a real {e} file: it is damaged, or it carries the wrong ending")
    return f


def target(a, k="output"):
    o = os.path.expanduser(a[k])
    i = a.get("input")
    if i and os.path.realpath(o) == os.path.realpath(os.path.expanduser(i)):
        raise Stop("The output must be a new file; the input is never changed")
    if os.path.exists(o) and not a.get("overwrite"):
        raise Stop(f"{o} exists; give overwrite true")
    os.makedirs(os.path.dirname(o) or ".", exist_ok=True)
    return o


ext = lambda f: os.path.splitext(f)[1].lower()


@contextlib.contextmanager
def tmpdir():
    t = tempfile.mkdtemp(prefix="tableferry-")
    try:
        yield t
    finally:
        shutil.rmtree(t, ignore_errors=True)


def run(*c, give=None, ok=(0,), secs=300):
    try:
        r = subprocess.run(
            [str(x) for x in c],
            capture_output=True,
            timeout=secs,
            **(dict(stdin=subprocess.DEVNULL) if give is None else dict(input=give)),
        )  # never the server's own stdin: a program that waits for input would take the client's next words
    except subprocess.TimeoutExpired:
        raise Stop(f"{os.path.basename(str(c[0]))} did not finish within {secs} seconds and was stopped")
    if r.returncode not in ok:
        raise Stop(f"{os.path.basename(str(c[0]))}: {(r.stderr or r.stdout).decode('utf-8', 'replace').strip()[-300:]}")
    return r.stdout


F = {
    "input": "path of the file",
    "output": "path of the new file, its ending says the format; the input is never changed",
    "overwrite": "replace an existing output",
}
num = lambda s="": dict(type="number", description=s)
boo = lambda s="": dict(type="boolean", description=s)
whole = lambda s="": dict(type="integer", description=s)
lst = lambda k="string", s="": dict(type="array", items=dict(type=k), description=s)


def T(fn, about, need, tool_name=None, **props):
    P = {}
    for k in (
        (["input"] if "input" in need or props.pop("input_", None) else [])
        + (["output"] if "output" in need else [])
        + list(props)
        + (["overwrite"] if "output" in need else [])
    ):
        v = props.get(k, F.get(k))
        P[k] = v if isinstance(v, dict) else dict(type="boolean" if k == "overwrite" else "string", description=v)
    n = tool_name or fn.__name__
    return n, (
        fn,
        dict(
            name=n,
            description=about,
            inputSchema=dict(type="object", properties=P, required=need, additionalProperties=False),
        ),
    )


KIND = dict(
    string="text",
    integer="a whole number",
    number="a number",
    boolean="true or false",
    array="a list",
    object="an object {name: value}",
)


def kind_of(v):
    return (
        "boolean"
        if isinstance(v, bool)
        else "integer"
        if isinstance(v, int)
        else "number"
        if isinstance(v, float)
        else "string"
        if isinstance(v, str)
        else "array"
        if isinstance(v, list)
        else "object"
        if isinstance(v, dict)
        else "nothing"
    )


def fits(v, t):
    k = kind_of(v)
    return k == t or (t == "number" and k == "integer") or t not in KIND


def short(v):
    t = json.dumps(v, ensure_ascii=False)
    return t if len(t) <= 60 else t[:57] + "…"


def checked(S, a):
    """the arguments held against what the tool takes, and said in plain words before the tool starts"""
    miss = [k for k in S["required"] if k not in a]
    bad = [k for k in a if k not in S["properties"]]
    if miss or bad:
        raise Stop(
            (f"Missing: {', '.join(miss)}. " if miss else "")
            + (f"Unknown: {', '.join(bad)}. " if bad else "")
            + f"Takes: {', '.join(S['properties'])}"
        )
    for k, v in list(a.items()):
        P = S["properties"][k]
        t = P.get("type")
        show = short(v)
        if v is None:
            if k in S["required"]:
                raise Stop(f"{k} is empty")
            del a[k]
            continue
        if t in ("integer", "number") and isinstance(v, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", v):
            v = float(v)
        if t == "integer" and isinstance(v, float) and v.is_integer():
            v = int(v)
        if t == "boolean" and isinstance(v, str) and v.strip().lower() in ("true", "false"):
            v = v.strip().lower() == "true"
        if t == "string" and kind_of(v) in ("integer", "number"):
            v = str(v)
        if not fits(v, t):
            raise Stop(f"{k} must be {KIND[t]}, but {show} is {KIND.get(kind_of(v), 'nothing')}")
        if k in S["required"] and v in ("", [], {}, None):
            raise Stop(f"{k} is empty")
        if "enum" in P and v not in P["enum"]:
            raise Stop(f"{k} is one of: {', '.join(map(str, P['enum']))}; {show} is not among them")
        if t in ("integer", "number"):
            low = 1 if k in ("page", "slide") else 0
            if v < low:
                raise Stop(f"{k} cannot be below {low}")
            if k == "dpi" and not 20 <= v <= 600:
                raise Stop("dpi is between 20 and 600")
        it = (P.get("items") or {}).get("type")
        ap = P.get("additionalProperties")
        for i, x in enumerate(v if t == "array" and it else ()):
            if not fits(x, it):
                raise Stop(
                    f"{k}: entry {i + 1} must be {KIND[it]}, but {short(x)} is {KIND.get(kind_of(x), 'nothing')}"
                )
        if t == "object" and isinstance(ap, dict) and ap.get("type") == "string":
            v = {n: str(x) if kind_of(x) in ("integer", "number") else x for n, x in v.items()}
            w = next((n for n, x in v.items() if not isinstance(x, str)), None)
            if w is not None:
                raise Stop(f"{k}: the value of {w!r} must be text")
        a[k] = v
    return a


SAY = {
    FileNotFoundError: "No such file or folder: {f}",
    IsADirectoryError: "{f} is a folder, where a file is needed",
    NotADirectoryError: "{f} is a file, where a folder is needed",
    FileExistsError: "{f} is already there, and it is not a folder",
    PermissionError: "This Mac does not let the tool read or write {f}",
    zipfile.BadZipFile: "The file is not what its ending says, or it is damaged",
    MemoryError: "This is too big for the memory at hand",
    RecursionError: "This is nested too deeply to be read",
}


def words(e):
    """what went wrong, for the one who asked: our own Stop as it is, the common faults of files in plain words, and anything else named as a fault of the tool"""
    if isinstance(e, Stop):
        t = str(e)
    else:
        t = (
            next(
                (w.format(f=getattr(e, "filename", None) or "a file") for c, w in SAY.items() if isinstance(e, c)), None
            )
            or f"The tool stumbled over this input and could not say why in plain words ({type(e).__name__}: {str(e)[:300]}). If the arguments are right, this is a fault of the tool."
        )
    return re.sub(r"\S*/tableferry-\w+/", "(working copy) ", t)  # our own working folder means nothing to the reader


def serve(name, TOOLS):
    real = sys.stdout
    sys.stdout = sys.stderr
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so that the engines are stopped on the way out
    out = lambda m: (
        real.write(json.dumps(dict(jsonrpc="2.0", **m), ensure_ascii=False, default=str) + "\n"),
        real.flush(),
    )
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except Exception:
            continue
        i, q, p = m.get("id"), m.get("method"), m.get("params") or {}
        if i is None:
            continue
        if q == "initialize":
            out(
                dict(
                    id=i,
                    result=dict(
                        protocolVersion=p.get("protocolVersion", "2025-06-18"),
                        capabilities=dict(tools={}),
                        serverInfo=dict(name=name, version=VERSION),
                    ),
                )
            )
        elif q == "ping":
            out(dict(id=i, result={}))
        elif q == "tools/list":
            out(dict(id=i, result=dict(tools=[t for _, t in TOOLS.values()])))
        elif q == "tools/call":
            fn, t = TOOLS.get(p.get("name"), (None, None))
            a = p.get("arguments") or {}
            try:
                if not fn:
                    raise Stop(f"No tool called {p.get('name')!r}. There are: {', '.join(TOOLS)}")
                if not isinstance(a, dict):
                    raise Stop("The arguments must be an object {name: value}")
                r = fn(checked(t["inputSchema"], dict(a)))
                r = r if isinstance(r, list) else [r]
                c = [
                    dict(type="image", data=x["_image"], mimeType=x.get("_kind", "image/jpeg"))
                    if isinstance(x, dict) and "_image" in x
                    else dict(
                        type="text", text=x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str)
                    )
                    for x in r
                ]
                out(dict(id=i, result=dict(content=c)))
            except Exception as e:
                out(dict(id=i, result=dict(isError=True, content=[dict(type="text", text=words(e))])))
        else:
            out(dict(id=i, error=dict(code=-32601, message="Method not found")))
