"""What the move leaves behind: saved queries and VBA of an Access file, with the reason why each needs rewriting."""

import base64, json, os, re, sqlite3, struct, subprocess
from . import core, kit, lock
from .kit import Stop, ext, tmpdir


# ---------- VBA: from the bytes of the project to text (MS-OVBA) ----------
def unpack(b):
    """the compression of VBA streams: chunks of 4096 bytes, tokens that copy from what is already there"""
    if not b or b[0] != 1:
        raise ValueError("not a compressed VBA stream")
    out, i = bytearray(), 1
    while i + 2 <= len(b):
        head = struct.unpack_from("<H", b, i)[0]
        end, start = min(len(b), i + (head & 0xFFF) + 3), len(out)
        i += 2
        if not head & 0x8000:
            out += b[i:end]
            i = end
            continue
        while i < end:
            flags = b[i]
            i += 1
            for bit in range(8):
                if i >= end:
                    break
                if not flags >> bit & 1:
                    out.append(b[i])
                    i += 1
                    continue
                if i + 2 > end:
                    raise ValueError("a VBA stream is cut")
                token = struct.unpack_from("<H", b, i)[0]
                i += 2
                far = max(4, (len(out) - start - 1).bit_length())
                back, n = (token >> (16 - far)) + 1, (token & (0xFFFF >> far)) + 3
                if back > len(out) - start:
                    raise ValueError("a VBA stream is damaged")
                for _ in range(n):
                    out.append(out[-back])
    return bytes(out)


def modules(streams):
    """name, kind and source of every module; the dir stream says which stream belongs to which"""
    d = unpack(streams["dir"])
    page, now, L, i = "cp1252", None, [], 0
    while i + 6 <= len(d):
        k, n = struct.unpack_from("<HI", d, i)
        n = 6 if k == 0x09 else n
        v = d[i + 6 : i + 6 + n]
        i += 6 + n
        if k == 0x03:
            page = f"cp{struct.unpack('<H', v)[0]}"
        elif k == 0x19:
            now = dict(name=v.decode(page, "replace"), stream=None, at=0, kind="module")
            L.append(now)
        elif now is None:
            continue
        elif k == 0x47:
            now["name"] = v.decode("utf-16-le", "replace")
        elif k == 0x1A:
            now["stream"] = v.decode(page, "replace")
        elif k == 0x32:
            now["stream"] = v.decode("utf-16-le", "replace")
        elif k == 0x31:
            now["at"] = struct.unpack("<I", v)[0]
        elif k == 0x22:
            now["kind"] = "class"
    names = {k.upper(): v for k, v in streams.items()}
    for m in L:
        try:
            text = unpack(names[(m["stream"] or m["name"]).upper()][m["at"] :]).decode(page, "replace")
        except (KeyError, ValueError) as e:
            m["lost"] = f"its source could not be read: {e}"
            continue
        # the editor hides the Attribute lines and does not count them
        m["lines"] = [l for l in re.split(r"\r\n|\r|\n", text) if not l.startswith("Attribute VB_")]
        while m["lines"] and not m["lines"][-1].strip():
            m["lines"].pop()
        if re.match(r"(Form|Report)_", m["name"]):
            m["kind"] = m["name"].split("_")[0].lower()
    return L


TOUCH = [
    (r"\bDoCmd\s*\.\s*(RunSQL|OpenQuery|OpenTable|Transfer\w+)\b", "DoCmd works on the data of Access"),
    (
        r"\bD(Lookup|Count|Sum|Avg|Min|Max|First|Last|StDevP?|VarP?)\s*\(",
        "a domain function asks a table or query of Access",
    ),
    (
        r"\b(CurrentDb|CodeDb|DBEngine|OpenDatabase|OpenRecordset|OpenConnection|RecordsetClone|(Query|Table)Defs?|DAO|ADODB|ADOX|CurrentProject\s*\.\s*(Accessibility|\w*Connection))\b",
        "DAO or ADO opens the database",
    ),
    (
        r"\.\s*(AddNew|Edit|Update|Delete|FindFirst|FindNext|FindLast|FindPrevious|Seek|Execute)\b",
        "works on a recordset or runs a statement",
    ),
    (r"\b(RecordSource|RowSource|ControlSource|Filter)\s*=", "binds a form or a list to data"),
]
SQLISH = re.compile(
    r"^\s*(select\b.*\bfrom\b.*|insert\s+into\b.*|update\s.+\bset\b.*|delete\b.*\bfrom\b.*|transform\s.+|(create|alter|drop)\s+(table|index|view)\b.*)",
    re.I | re.S,
)


def bare(line):
    """a line of VBA without its texts and its comment, and the texts by themselves"""
    texts, out, i = [], "", 0
    while i < len(line):
        if line[i] == '"':
            m = re.compile(r'"((?:[^"]|"")*)("|$)').match(line, i)
            texts.append(m[1].replace('""', '"'))
            out += '""'
            i = m.end()
        elif line[i] == "'":
            break
        else:
            out += line[i]
            i += 1
    return re.sub(r"(^|:)\s*Rem\b.*", r"\1", out, flags=re.I), texts


def touches(lines):
    L, sub, i = [], None, 0
    while i < len(lines):
        first, whole = i, lines[i]
        while re.search(r"\s_\s*$", whole) and i + 1 < len(lines):
            i += 1
            whole = re.sub(r"_\s*$", "", whole) + lines[i].strip()
        i += 1
        code, texts = bare(whole)
        m = re.match(
            r"\s*(?:(?:Public|Private|Friend|Static)\s+)*(?:Sub|Function|Property\s+[GLS]et)\s+(\w+)", code, re.I
        )
        sub = m[1] if m else sub
        why = [w for r, w in TOUCH if re.search(r, code, re.I)]
        said = re.search(
            r"\b(MsgBox|InputBox|Debug\s*\.\s*Print)\b", code, re.I
        )  # words for people, not for the database
        if not said and (any(re.match(r"\s*SELECT\s", t) for t in texts) or SQLISH.match(" ".join(texts))):
            why.insert(0, "SQL written into the code")
        if why:
            L.append(
                {"line": first + 1, **({"in": sub} if sub else {}), "code": whole.strip()[:300], "why": "; ".join(why)}
            )
        if re.match(r"\s*End\s+(Sub|Function|Property)\b", code, re.I):
            sub = None
    return L


# ---------- saved queries ----------
TOKEN = re.compile(r"""(?P<text>"(?:[^"]|"")*"|'(?:[^']|'')*')|(?P<date>\#[^\#\n]{3,30}\#)|(?P<name>\[[^\]]*\])""")
ALL = {"sqlite", "duckdb", "mysql", "postgres", "sqlserver", "oracle"}
F = lambda *n: r"\b(" + "|".join(n) + r")\s*\("
# a pattern in the statement without its texts and names, what to say about it, and where it is no trouble
RULES = [
    (
        r"^\s*TRANSFORM\b",
        "crosstab (TRANSFORM ... PIVOT): write it with CASE or with the PIVOT of the new database",
        (),
    ),
    (r"^\s*PARAMETERS\b", "PARAMETERS: the program that asks has to pass these values now", ()),
    (r"\bDISTINCTROW\b", "DISTINCTROW exists only in Access", ()),
    (
        r"\bSELECT\s+(ALL\s+|DISTINCT\s+)?TOP\s+\d+",
        "TOP: use LIMIT (Oracle: FETCH FIRST); Access also returns ties",
        (),
    ),
    (F("Nz"), "Nz(): use COALESCE()", ()),
    (F("IIf"), "IIf(): use CASE WHEN", ("sqlite", "sqlserver")),
    (F("DLookup", "DCount", "DSum", "DAvg", "DMin", "DMax", "DFirst", "DLast"), "domain function: use a subquery", ()),
    (F("First", "Last"), "First()/Last(): say by which order, then use MIN, MAX or a window function", ("duckdb",)),
    (F("Date", "Time"), "Date()/Time(): use CURRENT_DATE or CURRENT_TIME, and look at the time zone", ()),
    (F("Now"), "Now(): use CURRENT_TIMESTAMP, and look at the time zone", ("mysql", "postgres", "duckdb")),
    (
        F(
            "DateAdd",
            "DateDiff",
            "DatePart",
            "DateSerial",
            "DateValue",
            "TimeSerial",
            "Weekday",
            "MonthName",
            "WeekdayName",
        ),
        "date function of Access",
        (),
    ),
    (F("Format"), "Format(): the patterns of Access are its own", ()),
    (
        F("CStr", "CInt", "CLng", "CDbl", "CSng", "CCur", "CDate", "CBool", "CVDate", "Val", "Str"),
        "conversion function: use CAST",
        (),
    ),
    (
        F(
            "Mid",
            "InStr",
            "InStrRev",
            "StrReverse",
            "StrConv",
            "StrComp",
            "Chr",
            "Asc",
            "Switch",
            "Choose",
            "Partition",
            "IsNull",
            "Fix",
            "Int",
            "Eval",
        ),
        "function with another name or meaning elsewhere",
        (),
    ),
    (
        r"&",
        "& joins texts in Access: use || or CONCAT(); elsewhere it is a bit operation, and NULL behaves differently",
        (),
    ),
    (r"\\", "\\ divides whole numbers in Access", ()),
    (r"\bMOD\b(?!\s*\()", "Mod between two numbers: use % or MOD()", ("mysql",)),
    (r"\b(XOR|EQV|IMP)\b", "operator that few databases know", ()),
    (r"\bIN\s+(?=\"\")|\bIN\s*\[\]", "reads another file (IN ...)", ()),
    (r"^\s*UPDATE\b(?:(?!\bSET\b).)*\bJOIN\b", "UPDATE over a JOIN: write it with FROM or a subquery", ("mysql",)),
    (r"^\s*DELETE\s+(?!FROM\b)", "DELETE with columns (DELETE x.* FROM): only DELETE FROM is common", ()),
    (r"\bSELECT\b.*\bINTO\b.*\bFROM\b", "makes a table: use CREATE TABLE ... AS", ("sqlserver", "postgres")),
    (r"\bWITH\s+OWNERACCESS\s+OPTION\b", "WITH OWNERACCESS OPTION exists only in Access", ()),
]


def plain(sql):
    """the statement with every text as \"\", every date as ## and every [name] as []; and those parts by themselves"""
    parts = dict(text=[], date=[], name=[])

    def f(m):
        parts[m.lastgroup].append(m[0])
        return {"text": '""', "date": "##", "name": "[]"}[m.lastgroup]

    return TOKEN.sub(f, sql), parts


def reasons(sql, d, own=(), flags=()):
    """why this statement of Access will not run on d, or would answer differently"""
    L = []
    old = re.compile(r"\[\s*(SELECT\b[^\]]*)\]\.", re.I)
    if old.search(sql):
        L.append("old way to write a subquery ([SELECT ...].): use parentheses")
        sql = old.sub(r"(\1)", sql)
    s, P = plain(sql)
    if re.search(r"\[?\b(Forms|Reports|TempVars|Screen)\b\]?\s*!", sql, re.I) and re.search(r"!", s):
        L.append("reads a value from an open form (Forms!...): the program that asks has to pass it")
    L += [w for r, w, fine in RULES if d not in fine and re.search(r, s, re.I | re.S)]
    for m in re.finditer(r"""\bLIKE\s*\(*\s*(?:"((?:[^"]|"")*)"|'((?:[^']|'')*)')""", sql, re.I):
        if re.search(r"[*?#]|\[", m[1] or m[2] or ""):
            L.append("LIKE with * ? #: elsewhere the signs are % and _, and this one would quietly find nothing")
            break
    else:
        if re.search(r'\bLIKE\b[^=<>]*""\s*&|&\s*""', s, re.I) and any("*" in x for x in P["text"]):
            L.append("LIKE with * ? #: elsewhere the signs are % and _, and this one would quietly find nothing")
    for m in re.finditer(r"(?:\[([^\]]+)\]|(\w+))\s*\)*\s*(?:=|<>)\s*-\s*1\b", sql):
        if (m[1] or m[2]).lower() in flags:
            L.append("compares a yes/no column with -1: outside Access true is 1 or TRUE")
            break
    if P["date"]:
        L.append("dates between # signs: write them as '2026-12-31'")
    if any(x[0] == '"' for x in P["text"]) and d not in ("sqlite", "mysql"):
        L.append("texts between double quotes: use single quotes")
    if P["name"] and d not in ("sqlite", "sqlserver"):
        L.append(f"names in [brackets]: use {'`backticks`' if d == 'mysql' else 'double quotes'}")
    mine = sorted({n for n in own if re.search(rf"(?<![\w.]){re.escape(n)}\s*\(", s, re.I)})
    if mine:
        L.append(f"calls a VBA function of this file: {', '.join(mine)}")
    return L


def where(name):
    """Access keeps the statements behind forms and reports as hidden queries with coded names"""
    m = re.match(r"~sq_([a-z])(.*?)(?:~sq_[a-z](.*))?$", name, re.S)
    if not m:
        return None
    what = "report" if m[1] in "rd" else "form"
    return f"{what} {m[2]}" + (f", control {m[3]}" if m[3] else "")


def trial(T, d):
    """empty copies of the tables in memory; the answer is a function that says what a statement stumbles over"""
    if d == "sqlite":
        c, fault = sqlite3.connect(":memory:"), sqlite3.Error
    else:
        import duckdb

        c, fault = duckdb.connect(), duckdb.Error
    for t in T:
        c.execute(core.ddl(t, d))

    def go(name, sql):
        try:
            c.execute("EXPLAIN " + sql).fetchall()
            if re.match(r"\s*select\b", sql, re.I):
                c.execute(f"CREATE VIEW {core.quote(name, d)} AS {sql}")
        except (fault, sqlite3.Warning) as e:
            return re.sub(r"\s+", " ", str(e).split("\n\nLINE")[0])[:240]

    return go


def rewrite(a):
    f = os.path.expanduser(a["input"])
    d = core.NAMES.get((a.get("dialect") or "sqlite").lower(), (a.get("dialect") or "sqlite").lower())
    if d not in ALL:
        raise Stop(f"dialect: {', '.join(sorted(ALL))}")
    if ext(f) not in (".accdb", ".mdb"):
        raise Stop(
            "rewrite looks into Access files (.accdb, .mdb): only they carry saved queries and VBA together with the data"
        )
    if not os.path.isfile(f):
        raise Stop(f"No such file: {f}")
    kit.sound(f)
    T, Q, streams, objects, trouble = [], {}, {}, {}, {}
    with tmpdir() as t:
        p = subprocess.run(
            core.java() + ["code", lock.unlocked(f, a, t)], capture_output=True, text=True, encoding="utf-8"
        )
    if p.returncode:
        raise Stop(
            "Access file could not be read: " + (re.findall(r"Exception[^\n]*", p.stderr) or [p.stderr[-300:]])[0]
        )
    for l in p.stdout.splitlines():
        o = json.loads(l)
        if "table" in o:
            T.append(core.access_tab(o))
        elif "query" in o:
            Q[o["query"]] = o
        elif "object" in o:
            objects.setdefault(o["object"], []).append(o["name"])
        elif "stream" in o:
            streams[o["stream"]] = base64.b64decode(o["b"])
        elif "lost" in o:
            trouble[f"table {o['lost']}"] = o["why"]
        elif "trouble" in o:
            trouble[o["trouble"]] = o["why"]
    try:
        M = modules(streams) if "dir" in streams else []
    except (ValueError, struct.error, LookupError) as e:
        M, trouble["vba"] = [], f"The VBA project could not be read: {e}"
    own = {
        m[1]
        for x in M
        for l in x.get("lines", [])
        if (m := re.match(r"\s*(?:(?:Public|Static)\s+)*Function\s+(\w+)", l, re.I))
    }

    flags = {c.name.lower() for t in T for c in t.cols if c.kind == "bool"}
    try_it = trial(T, d) if d in ("sqlite", "duckdb") else None
    faults, todo = {}, [n for n, o in Q.items() if o["sql"]]
    while try_it and todo:  # a query may stand on another one: go round until nothing new runs
        left = [n for n in todo if (faults.update({n: try_it(n, Q[n]["sql"].strip().rstrip(";"))}) or faults[n])]
        if len(left) == len(todo):
            break
        todo = left

    work, fine = [], []
    for n, o in Q.items():
        r = dict(name=n, **({"behind": where(n)} if where(n) else {}), sql=o["sql"])
        if not o["sql"]:
            work.append({**r, "why": [f"its SQL could not be read (kind: {o['kind']})"]})
            continue
        why = reasons(o["sql"], d, own, flags)
        if faults.get(n):
            m = re.search(r"no such table: (.+)|Table with name (.+?) does not exist", faults[n])
            on = m and (m[1] or m[2])
            if on and on.lower() in {k.lower() for k in Q}:
                why.append(f"stands on the query {on}, which needs work first")
            elif on:
                why.append(f"asks {on}, which is not in this file")
            else:
                why.append(f"tried on {d}: {faults[n]}")
        (work if why else fine).append({**r, "why": why} if why else r)

    V = []
    for m in M:
        x = dict(name=m["name"], kind=m["kind"])
        if "lost" in m:
            V.append({**x, "lost": m["lost"]})
        else:
            V.append({**x, "lines": len(m["lines"]), "touches_data": touches(m["lines"])})
    V.sort(key=lambda x: -len(x.get("touches_data", [])))
    return dict(
        to=d,
        summary=dict(
            queries=len(Q),
            queries_to_rewrite=len(work),
            vba_modules=len(V),
            vba_lines=sum(x.get("lines", 0) for x in V),
            vba_lines_that_touch_data=sum(len(x.get("touches_data", [])) for x in V),
            forms=len(objects.get("form", [])),
            reports=len(objects.get("report", [])),
            macros=len(objects.get("macro", [])),
        ),
        queries_to_rewrite=work,
        **({"queries_without_findings": fine if a.get("all") else [x["name"] for x in fine]} if fine else {}),
        **({"vba": V} if V else {}),
        **({"macros": objects["macro"]} if objects.get("macro") else {}),
        **({"could_not_read": trouble} if trouble else {}),
        notes=[
            "Every query was tried on empty copies of the tables."
            if try_it
            else f"The queries were read, not run: {d} was not asked.",
            "Access compares texts without regard to upper and lower case; most other databases do not.",
            "Forms, reports, macros and the rest of the VBA live only in Access. If Access stays as the front with linked tables, the lines listed here are the ones to look at; if it goes, all of it has to be made anew.",
        ],
    )
