"""The core: Access, SQLite, DuckDB, MySQL, PostgreSQL, SQL Server, Oracle and SQL files: read, ask, and move any into any with keys, links and indexes."""

import base64, contextlib, datetime, decimal, json, os, re, shutil, sqlite3, subprocess, uuid
from . import kit, lock, sheets
from .kit import HERE, Stop, T, boo, ext, lst, target, tmpdir, whole
from .live import PW, WHERE, YES, connect


def java():
    """the Java that reads and writes Access files; everything else works without it"""
    for j in (
        os.environ.get("TABLEFERRY_JAVA"),
        os.path.join(os.environ["JAVA_HOME"], "bin", "java") if os.environ.get("JAVA_HOME") else None,
        shutil.which("java"),
        "/opt/homebrew/opt/openjdk/bin/java",
        "/usr/local/opt/openjdk/bin/java",
    ):
        if j and os.path.exists(j) and subprocess.run([j, "-version"], capture_output=True).returncode == 0:
            return [
                j,
                "-Xmx2g",
                "-cp",
                os.path.join(HERE, "access", "*") + os.pathsep + os.path.join(HERE, "access"),
                "Access",
            ]
    raise Stop(
        "Access files need Java 11 or newer. Install one (macOS: brew install openjdk) or point TABLEFERRY_JAVA at it."
    )


q2 = lambda n: '"' + n.replace('"', '""') + '"'


class Col:
    """one column in our own words: kind is int, big, small, num, real, bool, text, long, date, datetime, time, blob, uuid, json"""

    def __init__(s, name, kind, size=None, p=None, sc=None, need=False, auto=False):
        s.name, s.kind, s.size, s.p, s.sc, s.need, s.auto = name, kind, size, p, sc, need, auto


class Tab:
    def __init__(s, name, cols, pk=(), fks=(), idx=(), rows=None, count=None):
        s.name, s.cols, s.pk, s.fks, s.idx, s.rows, s.count = (
            name,
            cols,
            list(pk),
            list(fks),
            list(idx),
            rows or (lambda: iter(())),
            count,
        )


# ---------- types ----------
def kind(t):
    """a type name of any database -> our kind, size, p, s"""
    u = re.sub(r"\s+", " ", (t or "").upper()).strip()
    m = re.search(r"\((\d+|MAX)(?:\s*,\s*(\d+))?\)", u)
    a, b = (m[1], m[2]) if m else (None, None)
    n = int(a) if a and a.isdigit() else None
    w = re.sub(r"\(.*?\)", "", u).replace(" UNSIGNED", "").strip()
    if w in ("TINYINT",) and n == 1 or w in ("BOOL", "BOOLEAN", "BIT", "YESNO"):
        return "bool", None, None, None
    if w in ("TINYINT", "SMALLINT", "INT2", "BYTE", "YEAR", "SMALLSERIAL", "UTINYINT", "USMALLINT"):
        return "small", None, None, None
    if w in ("INT", "INTEGER", "MEDIUMINT", "INT4", "SERIAL", "LONG", "COUNTER"):
        return "int", None, None, None
    if w in ("BIGINT", "INT8", "BIGSERIAL", "HUGEINT", "UINTEGER", "UBIGINT"):
        return "big", None, None, None
    if w in ("DECIMAL", "NUMERIC", "NUMBER", "DEC", "MONEY", "SMALLMONEY", "CURRENCY"):
        if w == "NUMBER" and n and not b:
            return ("int" if n < 10 else "big" if n < 19 else "num"), None, n, 0
        return (
            ("num", None, 19, 4)
            if "MONEY" in w or w == "CURRENCY"
            else ("num", None, n or (38 if w == "NUMBER" else 18), int(b or 0) if n else (10 if w != "NUMBER" else 10))
        )
    if w.startswith(("REAL", "DOUBLE", "FLOAT", "BINARY_DOUBLE", "BINARY_FLOAT")):
        return "real", None, None, None
    if w == "DATE":
        return "date", None, None, None
    if w.startswith(("DATETIME", "TIMESTAMP", "SMALLDATETIME")):
        return "datetime", None, None, None
    if w.startswith("TIME"):
        return "time", None, None, None
    if w in ("UUID", "UNIQUEIDENTIFIER", "GUID"):
        return "uuid", 36, None, None
    if w in ("JSON", "JSONB"):
        return "json", None, None, None
    if "BLOB" in w or "BINARY" in w or w in ("BYTEA", "IMAGE", "RAW", "LONG RAW"):
        return "blob", None, None, None
    if ("CHAR" in w or w in ("STRING", "SYSNAME")) and n and n <= 4000:
        return "text", n, None, None
    return "long", None, None, None


SAY = {  # our kind -> the word of each database
    "sqlite": dict(
        int="INTEGER",
        big="INTEGER",
        small="INTEGER",
        num="NUMERIC({p},{s})",
        real="REAL",
        bool="BOOLEAN",
        text="VARCHAR({n})",
        long="TEXT",
        date="DATE",
        datetime="DATETIME",
        time="TIME",
        blob="BLOB",
        uuid="TEXT",
        json="TEXT",
    ),
    "duckdb": dict(
        int="INTEGER",
        big="BIGINT",
        small="SMALLINT",
        num="DECIMAL({p},{s})",
        real="DOUBLE",
        bool="BOOLEAN",
        text="VARCHAR",
        long="VARCHAR",
        date="DATE",
        datetime="TIMESTAMP",
        time="TIME",
        blob="BLOB",
        uuid="UUID",
        json="JSON",
    ),
    "mysql": dict(
        int="INT",
        big="BIGINT",
        small="SMALLINT",
        num="DECIMAL({p},{s})",
        real="DOUBLE",
        bool="TINYINT(1)",
        text="VARCHAR({n})",
        long="LONGTEXT",
        date="DATE",
        datetime="DATETIME",
        time="TIME",
        blob="LONGBLOB",
        uuid="CHAR(36)",
        json="JSON",
    ),
    "postgres": dict(
        int="INTEGER",
        big="BIGINT",
        small="SMALLINT",
        num="NUMERIC({p},{s})",
        real="DOUBLE PRECISION",
        bool="BOOLEAN",
        text="VARCHAR({n})",
        long="TEXT",
        date="DATE",
        datetime="TIMESTAMP",
        time="TIME",
        blob="BYTEA",
        uuid="UUID",
        json="JSONB",
    ),
    "sqlserver": dict(
        int="INT",
        big="BIGINT",
        small="SMALLINT",
        num="DECIMAL({p},{s})",
        real="FLOAT",
        bool="BIT",
        text="NVARCHAR({n})",
        long="NVARCHAR(MAX)",
        date="DATE",
        datetime="DATETIME2",
        time="TIME",
        blob="VARBINARY(MAX)",
        uuid="UNIQUEIDENTIFIER",
        json="NVARCHAR(MAX)",
    ),
    "oracle": dict(
        int="NUMBER(10)",
        big="NUMBER(19)",
        small="NUMBER(5)",
        num="NUMBER({p},{s})",
        real="BINARY_DOUBLE",
        bool="NUMBER(1)",
        text="VARCHAR2({n} CHAR)",
        long="CLOB",
        date="DATE",
        datetime="TIMESTAMP",
        time="VARCHAR2(20)",
        blob="BLOB",
        uuid="VARCHAR2(36)",
        json="CLOB",
    ),
}
NAMES = {
    "mssql": "sqlserver",
    "tsql": "sqlserver",
    "sql server": "sqlserver",
    "postgresql": "postgres",
    "pg": "postgres",
    "mariadb": "mysql",
    "sqlite3": "sqlite",
}


def quote(n, d):
    return f"`{n.replace('`', '``')}`" if d == "mysql" else f"[{n.replace(']', ']]')}]" if d == "sqlserver" else q2(n)


def say(c, d, key=False):
    k = c.kind
    t = SAY[d][k if not (k == "long" and key) else "text"].format(
        n=c.size or 255, p=min(38, c.p or 18), s=c.sc if c.sc is not None else 4
    )
    return t


def ddl(t, d, links=False):
    K = {x for x in t.pk} | {c for i in t.idx for c in i["cols"]}
    L = []
    for c in t.cols:
        solo = c.auto and t.pk == [c.name]
        s = f"  {quote(c.name, d)} "
        if solo and d == "sqlite":
            L.append(s + "INTEGER PRIMARY KEY AUTOINCREMENT")
            continue
        s += say(c, d, c.name in K)
        s += " NOT NULL" if c.need or c.name in t.pk else ""
        s += (
            {
                "mysql": " AUTO_INCREMENT",
                "postgres": " GENERATED BY DEFAULT AS IDENTITY",
                "sqlserver": " IDENTITY(1,1)",
                "oracle": " GENERATED BY DEFAULT AS IDENTITY",
            }.get(d, "")
            if solo and c.kind in ("int", "big", "small")
            else ""
        )
        L.append(s)
    if t.pk and not (d == "sqlite" and len(t.pk) == 1 and any(c.auto and c.name == t.pk[0] for c in t.cols)):
        L.append("  PRIMARY KEY (" + ", ".join(quote(x, d) for x in t.pk) + ")")
    if links:
        L += [
            f"  FOREIGN KEY ({', '.join(quote(x, d) for x in f['cols'])}) REFERENCES {quote(f['to'], d)} ({', '.join(quote(x, d) for x in f['tocols'])})"
            + (" ON DELETE CASCADE" if f.get("cascade") and d != "duckdb" else "")
            for f in t.fks
        ]
    return (
        f"CREATE TABLE {quote(t.name, d)} (\n"
        + ",\n".join(L)
        + "\n)"
        + (" ENGINE=InnoDB DEFAULT CHARSET=utf8mb4" if d == "mysql" else "")
    )


def after(t, d):
    out = []
    n = 0
    for i in t.idx:
        n += 1
        out.append(
            f"CREATE {'UNIQUE ' if i.get('unique') else ''}INDEX {quote(re.sub(r'[^0-9A-Za-z_]', '_', f'ix_{t.name}_{i.get("name") or n}')[:60], d)} ON {quote(t.name, d)} ({', '.join(quote(c, d) for c in i['cols'])})"
        )
    return out


def links(t, d):
    return [
        f"ALTER TABLE {quote(t.name, d)} ADD CONSTRAINT {quote(re.sub(r'[^0-9A-Za-z_]', '_', f'fk_{t.name}_{n}')[:60], d)} FOREIGN KEY ({', '.join(quote(x, d) for x in f['cols'])}) REFERENCES {quote(f['to'], d)} ({', '.join(quote(x, d) for x in f['tocols'])})"
        + (" ON DELETE CASCADE" if f.get("cascade") else "")
        for n, f in enumerate(t.fks, 1)
    ]


def clean(v, c):
    """a value in the kind of its column"""
    if v is None:
        return None
    k = c.kind
    try:
        if k == "bool":
            return (
                bool(int(v)) if not isinstance(v, str) else v.strip().lower() in ("1", "true", "t", "yes", "-1", "evet")
            )
        if k in ("int", "big", "small"):
            return int(v) if not isinstance(v, str) or re.fullmatch(r"-?\d+", v.strip()) else int(float(v))
        if k == "real":
            return float(v)
        if k == "num":
            return decimal.Decimal(str(round(v, c.sc) if isinstance(v, float) and c.sc is not None else v))
        if k in ("datetime", "date") and isinstance(v, str):
            x = (
                datetime.datetime.fromisoformat(v.strip().replace(" ", "T").replace("Z", "+00:00"))
                if v.strip()
                else None
            )
            return x.date() if x and k == "date" else x
        if k == "date" and isinstance(v, datetime.datetime):
            return v.date() if not (v.hour or v.minute or v.second) else v
        if k in ("text", "long", "json", "uuid"):
            return (
                v
                if isinstance(v, str)
                else json.dumps(v, ensure_ascii=False, default=str)
                if isinstance(v, (dict, list))
                else str(v)
            )
        if k == "blob":
            return (
                bytes(v)
                if not isinstance(v, str)
                else bytes.fromhex(v[2:])
                if re.fullmatch(r"\\x([0-9a-fA-F]{2})*", v)
                else v.encode()
            )
    except (ValueError, TypeError, decimal.InvalidOperation):
        return str(v)
    return v


def literal(v, d):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return ("TRUE" if v else "FALSE") if d in ("postgres", "duckdb") else str(int(v))
    if isinstance(v, (int, float, decimal.Decimal)):
        return "NULL" if isinstance(v, float) and v != v else str(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        h = bytes(v).hex()
        return {"postgres": f"'\\x{h}'", "sqlserver": f"0x{h or '00'}", "oracle": f"HEXTORAW('{h}')"}.get(d, f"X'{h}'")
    if isinstance(v, datetime.datetime):
        s = v.isoformat(sep=" ")
        return f"TIMESTAMP '{s}'" if d == "oracle" else f"'{s if d != 'sqlserver' else v.isoformat()[:27]}'"
    if isinstance(v, datetime.date):
        return f"DATE '{v}'" if d == "oracle" else f"'{v}'"
    s = str(v).replace("'", "''")
    s = s.replace("\\", "\\\\") if d == "mysql" else s
    if d == "oracle" and len(s) > 1900:
        return " || ".join(f"TO_CLOB('{x}')" for x in re.findall(r"(?:''|[^']){1,1900}", s, re.S))
    return ("N" if d == "sqlserver" else "") + f"'{s}'"


def order(L):
    """tables that others point to come first"""
    by = {t.name: t for t in L}
    out, seen = [], set()

    def go(t, way=()):
        if t.name in seen or t.name in way:
            return
        [go(by[f["to"]], way + (t.name,)) for f in t.fks if f["to"] in by]
        if t.name not in seen:
            seen.add(t.name)
            out.append(t)

    [go(t) for t in L]
    return out


# ---------- sources ----------
class Source:
    def __init__(s, tabs, what, extra=None, close=None):
        s.tabs, s.what, s.extra, s.close = tabs, what, extra or {}, close or (lambda: None)


def from_sqlite(c, what="SQLite"):
    out = []
    for n, sql in c.execute(
        "select name, sql from sqlite_master where type='table' and name not like 'sqlite_%'"
    ).fetchall():
        I = c.execute(f"pragma table_info({q2(n)})").fetchall()
        pk = [r[1] for r in sorted((r for r in I if r[5]), key=lambda r: r[5])]
        C = []
        for r in I:
            k, size, p, sc = kind(r[2])
            C.append(
                Col(
                    r[1],
                    "long" if not r[2] else k,
                    size,
                    p,
                    sc,
                    bool(r[3]),
                    pk == [r[1]] and (r[2] or "").upper() == "INTEGER",
                )
            )
        F = {}
        [
            F.setdefault(r[0], dict(cols=[], to=r[2], tocols=[], cascade=r[6] == "CASCADE"))
            and (F[r[0]]["cols"].append(r[3]), F[r[0]]["tocols"].append(r[4]))
            for r in c.execute(f"pragma foreign_key_list({q2(n)})").fetchall()
        ]
        for f in F.values():
            f["tocols"] = (
                f["tocols"]
                if all(f["tocols"])
                else [r[1] for r in c.execute(f"pragma table_info({q2(f['to'])})").fetchall() if r[5]]
            )
        X = [
            dict(
                name=r[1],
                unique=bool(r[2]),
                cols=[z[2] for z in c.execute(f"pragma index_info({q2(r[1])})").fetchall()],
            )
            for r in c.execute(f"pragma index_list({q2(n)})").fetchall()
            if r[3] != "pk"
        ]
        t = Tab(
            n,
            C,
            pk,
            F.values(),
            [x for x in X if all(x["cols"])],
            count=c.execute(f"select count(*) from {q2(n)}").fetchone()[0],
        )
        t.rows = lambda n=n, C=C: ([clean(v, k) for v, k in zip(r, C)] for r in c.execute(f"select * from {q2(n)}"))
        out.append(sharpen(c, t))
    V = dict(c.execute("select name, sql from sqlite_master where type='view'").fetchall())
    return Source(out, what, dict(views=V) if V else {}, c.close)


def sharpen(c, t):
    """SQLite does not hold to its own types: the real values say how wide a column must be"""
    for x in t.cols:
        n = q2(x.name)
        q = lambda s: c.execute(f"select {s} from {q2(t.name)}").fetchone()[0]
        if x.kind == "num":
            if q(f"sum(typeof({n}) not in ('integer','real','null'))"):
                m = q(f"max(length({n}))")
                x.kind, x.size = ("long", None) if m > 255 else ("text", 255)
            elif (q(f"max(abs(round({n},{x.sc or 0})-{n}))") or 0) > 1e-9 * (1 + (q(f"max(abs({n}))") or 0)):
                x.kind = "real"
        elif x.kind == "text" and (m := q(f"max(length({n}))") or 0) > (x.size or 255):
            x.kind, x.size = ("long", None) if m > 4000 else ("text", m)
        elif x.kind in ("int", "small", "bool") and q(
            f"sum(typeof({n})='text' or typeof({n})='real' and {n}<>cast({n} as integer))"
        ):
            x.kind, x.size = "long", None
        elif x.kind in ("int", "small") and (q(f"max(abs({n}))") or 0) > (2**31 - 1 if x.kind == "int" else 32767):
            x.kind = "big"
    return t


AK = dict(
    BOOLEAN="bool",
    BYTE="small",
    INT="small",
    LONG="int",
    BIG_INT="big",
    MONEY="num",
    FLOAT="real",
    DOUBLE="real",
    SHORT_DATE_TIME="datetime",
    EXT_DATE_TIME="datetime",
    TEXT="text",
    MEMO="long",
    GUID="uuid",
    NUMERIC="num",
    BINARY="blob",
    OLE="blob",
    COMPLEX_TYPE="long",
)


def access_tab(o):
    C = [
        Col(
            x["name"],
            AK.get(x["type"], "long"),
            x["len"] if x["type"] == "TEXT" else 36 if x["type"] == "GUID" else None,
            19 if x["type"] == "MONEY" else x["p"],
            4 if x["type"] == "MONEY" else x["s"],
            x["need"],
            x["auto"],
        )
        for x in o["cols"]
    ]
    return Tab(o["table"], C, o["pk"], idx=o["idx"], count=0)


def from_access(f, tmp):
    """Access -> a small store of our own on disk, so that big files do not fill the memory"""
    p = subprocess.Popen(java() + ["read", f], stdout=-1, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    c = sqlite3.connect(tmp + "/a.db")
    L, Q, lost = [], {}, []
    t = None
    hold = []

    def flush():
        if hold:
            c.executemany(f"insert into t{len(L) - 1} values ({','.join('?' * len(t.cols))})", hold)
            hold.clear()

    for l in p.stdout:
        o = json.loads(l)
        if "r" in o:
            hold.append(
                [
                    base64.b64decode(v["b"])
                    if isinstance(v, dict) and set(v) == {"b"}
                    else json.dumps(v, ensure_ascii=False)
                    if isinstance(v, (dict, list))
                    else v
                    for v in o["r"]
                ]
            )
            t.count += 1
            flush() if len(hold) >= 5000 else None
            continue
        flush() if t else None
        if "table" in o:
            t = access_tab(o)
            C = t.cols
            L.append(t)
            k = len(L) - 1
            c.execute(f"create table t{k} ({','.join(f'c{i}' for i in range(len(C)))})")
            t.rows = lambda k=k, C=C: ([clean(v, z) for v, z in zip(r, C)] for r in c.execute(f"select * from t{k}"))
        elif "fk" in o:
            next(z for z in L if z.name == o["fk"]).fks.append(
                dict(cols=o["cols"], to=o["to"], tocols=o["tocols"], cascade=o["cascade"])
            )
        elif "query" in o:
            Q[o["query"]] = o["sql"]
        elif "lost" in o:
            lost.append(o)
    flush() if t else None
    err = p.stderr.read()
    if p.wait() and not L:
        raise Stop("Access file could not be read: " + (re.findall(r"Exception[^\n]*", err) or [err[-300:]])[0])
    for t in L:  # a date column without hours is a date
        for i, x in enumerate(t.cols):
            if (
                x.kind == "datetime"
                and t.count
                and not c.execute(
                    f"select 1 from t{[z.name for z in L].index(t.name)} where c{i} is not null and c{i} not like '%T00:00' limit 1"
                ).fetchone()
            ):
                x.kind = "date"
    return Source(L, "Access", {k: v for k, v in dict(queries=Q, could_not_read=lost).items() if v}, c.close)


def dialect_of(s):
    if re.search(r"ENGINE\s*=|AUTO_INCREMENT|/\*!\d{5}|`\w+`", s):
        return "mysql"
    if re.search(r"^GO\s*$|\[dbo\]|IDENTITY\s*\(|NVARCHAR|SET ANSI_NULLS", s, re.M | re.I):
        return "tsql"
    if re.search(r"VARCHAR2|NUMBER\(|TO_DATE\(", s, re.I):
        return "oracle"
    if re.search(
        r"^COPY .* FROM stdin|::\w+|pg_catalog|\bBYTEA\b|\bSERIAL\b|OWNER TO|character varying", s, re.M | re.I
    ):
        return "postgres"
    return "sqlite"


def pieces(s, d):
    """cuts a dump into statements, respecting quotes; COPY blocks of Postgres come as (statement, rows)"""
    i, n, start, out = 0, len(s), 0, []
    while i < n:
        ch = s[i]
        if ch in "'\"`" or ch == "[" and d == "tsql":
            e = "]" if ch == "[" else ch
            i += 1
            while i < n:
                if s[i] == "\\" and d == "mysql" and ch != "`":
                    i += 2
                    continue
                if s[i] == e:
                    if i + 1 < n and s[i + 1] == e:
                        i += 2
                        continue
                    break
                i += 1
        elif s.startswith("--", i) or ch == "#" and d == "mysql":
            j = s.find("\n", i)
            j = n if j < 0 else j
            s = s[:i] + " " * (j - i) + s[j:] if j - i < 400 else s
            i = j
            continue
        elif s.startswith("/*", i) and not s.startswith("/*!", i):
            i = s.find("*/", i) + 1 if s.find("*/", i) > 0 else n
        elif ch == "$" and d == "postgres" and (m := re.match(r"\$\w*\$", s[i : i + 40])):
            j = s.find(m[0], i + len(m[0]))
            i = j + len(m[0]) - 1 if j > 0 else n
        elif ch == ";" or d == "tsql" and ch == "\n" and re.match(r"\nGO[ \t]*(\r?\n|$)", s[i : i + 8], re.I):
            q = s[start:i].strip()
            start = i + 1 if ch == ";" else i + 3
            if re.match(r"COPY\s", q, re.I) and re.search(r"FROM\s+stdin", q, re.I):
                j = s.find("\n\\.", i)
                body = s[s.find("\n", i) + 1 : j + 1 if j >= 0 else n]
                out.append((q, body))
                start = i = s.find("\n", j + 1) if j >= 0 else n
                i = i if i >= 0 else n
                start = max(0, i)
                continue
            if q:
                out.append((q, None))
        i += 1
    if s[start:].strip():
        out.append((s[start:].strip(), None))
    return out


def from_sql(f, tmp, d=None):
    import sqlglot
    from sqlglot import exp

    b = open(f, "rb").read()
    s = next(
        (
            b.decode(e)
            for e in (["utf-16"] if b[:2] in (b"\xff\xfe", b"\xfe\xff") else []) + ["utf-8-sig", "cp1254"]
            if not bad(b, e)
        ),
        b.decode("latin-1"),
    )
    d = {"sqlserver": "tsql"}.get(NAMES.get(d, d), d) or dialect_of(s[:400000])
    c = sqlite3.connect(tmp + "/s.db")
    L, by, skipped = [], {}, []
    lambda x: x.name if hasattr(x, "name") else str(x)

    def val(x):
        if isinstance(x, exp.Neg):
            v = val(x.this)
            return -v if v is not None else None
        if isinstance(x, exp.Null):
            return None
        if isinstance(x, exp.Boolean):
            return x.this
        if isinstance(x, (exp.HexString,)):
            return bytes.fromhex(x.this) if re.fullmatch(r"([0-9a-fA-F]{2})*", x.this) else int(x.this, 16)
        if isinstance(x, exp.DPipe):
            return (val(x.this) or "") + (val(x.expression) or "")
        if (
            isinstance(x, (exp.Anonymous, exp.Unhex))
            and x.name.upper() in ("HEXTORAW", "UNHEX", "")
            and x.sql().upper().startswith(("HEXTORAW", "UNHEX"))
        ):
            z = x.find(exp.Literal)
            return bytes.fromhex(z.this)
        if isinstance(x, exp.National):
            return x.this if isinstance(x.this, str) else x.this.name
        if isinstance(x, exp.Literal):
            return (
                x.this if x.is_string else (int(x.this) if re.fullmatch(r"-?\d+", x.this) else decimal.Decimal(x.this))
            )
        if isinstance(
            x,
            (
                exp.Cast,
                exp.StrToDate,
                exp.StrToTime,
                exp.TsOrDsToDate,
                exp.Paren,
                exp.Introducer,
                exp.Date,
                exp.Timestamp,
            ),
        ):
            return val(x.expression if isinstance(x, exp.Introducer) else x.this)
        lit = x.find(exp.Literal)
        return lit.this if lit is not None else None

    def add(t, R):
        c.executemany(
            f"insert into t{L.index(t)} values ({','.join('?' * len(t.cols))})",
            [[str(v) if isinstance(v, decimal.Decimal) else v for v in r] for r in R],
        )
        t.count += len(R)

    for q, copy in pieces(s, d):
        q = re.sub(r"/\*!\d*(.*?)\*/", r"\1", q, flags=re.S).strip()
        head = re.sub(r"\s+", " ", q[:60]).upper()
        if copy is not None:
            m = re.match(r"COPY\s+([^\s(]+)\s*(?:\(([^)]*)\))?", q, re.I)
            t = by.get(m[1].split(".")[-1].strip('"'))
            esc = {"\\t": "\t", "\\n": "\n", "\\r": "\r", "\\\\": "\\"}
            if t:
                H = [x.strip().strip('"') for x in m[2].split(",")] if m[2] else [x.name for x in t.cols]
                P = [H.index(x.name) if x.name in H else None for x in t.cols]
                R = []
                for l in copy.split("\n"):
                    if l == "" and len(H) > 1 or l == "\\.":
                        continue
                    v = [None if x == "\\N" else re.sub(r"\\[tnr\\]", lambda z: esc[z[0]], x) for x in l.split("\t")]
                    R.append(
                        [
                            bytes.fromhex(v[p][2:])
                            if p is not None
                            and v[p] is not None
                            and t.cols[k].kind == "blob"
                            and v[p].startswith("\\x")
                            else v[p]
                            if p is not None
                            else None
                            for k, p in enumerate(P)
                        ]
                    )
                add(t, R)
            continue
        if not re.match(
            r"(CREATE (UNIQUE |TEMP |TEMPORARY )?(TABLE|INDEX)|CREATE UNIQUE|INSERT|ALTER TABLE|REPLACE|CREATE VIEW)",
            head,
        ):
            continue
        try:
            x = sqlglot.parse_one(q, dialect=d)
        except Exception:
            skipped.append(q[:80])
            continue
        if isinstance(x, exp.Create) and x.kind == "TABLE" and isinstance(x.this, exp.Schema):
            t = Tab(x.this.this.name, [], count=0)
            L.append(t)
            by[t.name] = t
            for e in x.this.expressions:
                if isinstance(e, exp.ColumnDef):
                    ty = e.args.get("kind")
                    raw = ty.sql(dialect=d) if ty is not None else ""
                    k, size, p, sc = kind(raw)
                    cs = [z.kind for z in e.constraints]
                    pkc = any(isinstance(z, exp.PrimaryKeyColumnConstraint) for z in cs)
                    t.cols.append(
                        Col(
                            e.name,
                            k,
                            size,
                            p,
                            sc,
                            any(
                                isinstance(z, exp.NotNullColumnConstraint) and not z.args.get("allow_null") for z in cs
                            ),
                            any(
                                isinstance(
                                    z, (exp.AutoIncrementColumnConstraint, exp.GeneratedAsIdentityColumnConstraint)
                                )
                                for z in cs
                            )
                            or "SERIAL" in raw.upper()
                            or pkc
                            and d == "sqlite"
                            and raw.upper() == "INTEGER",
                        )
                    )
                    t.pk += [e.name] if pkc else []
                    if any(isinstance(z, exp.UniqueColumnConstraint) for z in cs):
                        t.idx.append(dict(name=f"u_{e.name}", cols=[e.name], unique=True))
                    r = next((z for z in cs if isinstance(z, exp.Reference)), None)
                    if r is not None:
                        t.fks.append(
                            dict(
                                cols=[e.name],
                                to=r.this.this.name if isinstance(r.this, exp.Schema) else r.this.name,
                                tocols=[z.name for z in r.this.expressions] if isinstance(r.this, exp.Schema) else [],
                                cascade="CASCADE" in r.sql().upper(),
                            )
                        )
                else:
                    rule(t, e, exp)
            k = len(L) - 1
            c.execute(f"create table t{k} ({','.join(f'c{i}' for i in range(len(t.cols)))})")
            t.rows = lambda k=k, t=t: (
                [clean(v, z) for v, z in zip(r, t.cols)] for r in c.execute(f"select * from t{k}")
            )
        elif isinstance(x, exp.Insert):
            z = x.this
            t = by.get((z.this if isinstance(z, exp.Schema) else z).name)
            if t is None:
                skipped.append(q[:80])
                continue
            H = [e.name for e in z.expressions] if isinstance(z, exp.Schema) else [y.name for y in t.cols]
            P = [H.index(y.name) if y.name in H else None for y in t.cols]
            V = x.args["expression"]
            if not isinstance(V, exp.Values):
                skipped.append(q[:80])
                continue
            add(t, [[val(r.expressions[p]) if p is not None else None for p in P] for r in V.expressions])
        elif isinstance(x, exp.Alter):
            t = by.get(x.this.name)
            for ac in x.args.get("actions") or []:
                for e in ac.find_all(exp.PrimaryKey, exp.ForeignKey, exp.UniqueColumnConstraint) if t else []:
                    rule(t, e, exp)
                if (
                    t
                    and isinstance(ac, exp.AlterColumn)
                    and ("AUTO" in ac.sql().upper() or "IDENTITY" in ac.sql().upper())
                ):
                    [setattr(y, "auto", True) for y in t.cols if y.name == ac.name]
        elif isinstance(x, exp.Create) and x.kind == "INDEX":
            i = x.this
            tb = i.args.get("table")
            t = by.get(tb.name) if tb is not None else None
            if t:
                t.idx.append(
                    dict(name=i.name, cols=[y.name for y in i.find_all(exp.Column)], unique=bool(x.args.get("unique")))
                )
    for t in L:
        t.pk = list(dict.fromkeys(t.pk))
        for f_ in t.fks:
            f_["tocols"] = f_["tocols"] or (by[f_["to"]].pk if f_["to"] in by else [])
        t.fks = [f_ for f_ in t.fks if f_["to"] in by and f_["tocols"]]
    if not L:
        raise Stop("No CREATE TABLE was found in this SQL file")
    return Source(
        L, f"SQL ({'sqlserver' if d == 'tsql' else d})", dict(could_not_read=skipped[:20]) if skipped else {}, c.close
    )


def bad(b, e):
    try:
        b.decode(e)
        return False
    except UnicodeDecodeError:
        return True


def rule(t, e, exp):
    if isinstance(e, exp.Constraint):
        [rule(t, z, exp) for z in e.expressions]
        return
    if isinstance(e, exp.PrimaryKey):
        t.pk = [z.name if not isinstance(z, exp.Ordered) else z.this.name for z in e.expressions]
    elif isinstance(e, exp.ForeignKey):
        r = e.args["reference"]
        sc = r.this
        t.fks.append(
            dict(
                cols=[z.name for z in e.expressions],
                to=sc.this.name if isinstance(sc, exp.Schema) else sc.name,
                tocols=[z.name for z in sc.expressions] if isinstance(sc, exp.Schema) else [],
                cascade="ON DELETE CASCADE" in e.sql().upper(),
            )
        )
    elif isinstance(e, exp.UniqueColumnConstraint) and e.this is not None:
        C = [z.name for z in e.this.expressions]
        t.idx.append(dict(name="u_" + "_".join(C), cols=C, unique=True)) if C else None
    elif isinstance(e, exp.IndexColumnConstraint):
        C = [z.this.name if isinstance(z, exp.Ordered) else z.name for z in e.expressions]
        t.idx.append(dict(name=e.name or "_".join(C), cols=C, unique=False)) if C else None


def from_live(url, a):
    d, c, sch = connect(url, a)
    k = c.cursor()
    L = []
    ph = ":1" if d == "oracle" else "%s"
    if d == "oracle":
        k.execute("select table_name from user_tables order by 1")
        N = [r[0] for r in k.fetchall()]
    else:
        k.execute(
            f"select table_name from information_schema.tables where table_schema={ph} and table_type='BASE TABLE' order by 1",
            (sch,),
        )
        N = [r[0] for r in k.fetchall()]
    for n in N:
        if d == "oracle":
            k.execute(
                "select column_name,data_type,char_length,data_precision,data_scale,nullable,identity_column from user_tab_columns where table_name=:1 order by column_id",
                (n,),
            )
        else:
            k.execute(
                f"select column_name,{'column_type' if d == 'mysql' else 'data_type'},character_maximum_length,numeric_precision,numeric_scale,is_nullable,{'extra' if d == 'mysql' else 'is_identity' if d == 'postgres' else 'columnproperty(object_id(table_name),column_name,' + chr(39) + 'IsIdentity' + chr(39) + ')'}{',column_default' if d == 'postgres' else ''} from information_schema.columns where table_schema={ph} and table_name={ph} order by ordinal_position",
                (sch, n),
            )
        C = []
        for r in k.fetchall():
            y, size, p, sc = kind(r[1])
            size = r[2] if r[2] and 0 < r[2] <= 4000 else None
            y = "text" if size and y == "long" and "CHAR" in r[1].upper() else "long" if y == "text" and not size else y
            if y == "num" and r[3]:
                p, sc = r[3], r[4] or 0
            C.append(
                Col(
                    r[0],
                    y,
                    size,
                    p,
                    sc,
                    r[5] in ("NO", "N"),
                    "auto_increment" in str(r[6]).lower()
                    or str(r[6]).upper() in ("YES", "1")
                    or len(r) > 7
                    and str(r[7] or "").startswith("nextval"),
                )
            )
        if d == "oracle":
            k.execute(
                "select c.constraint_type,c.constraint_name,k.column_name,r.table_name,rk.column_name,c.delete_rule from user_constraints c join user_cons_columns k on k.constraint_name=c.constraint_name left join user_constraints r on r.constraint_name=c.r_constraint_name left join user_cons_columns rk on rk.constraint_name=r.constraint_name and rk.position=k.position where c.table_name=:1 and c.constraint_type in ('P','R','U') order by c.constraint_name,k.position",
                (n,),
            )
            R = [({"P": "PRIMARY KEY", "R": "FOREIGN KEY", "U": "UNIQUE"}[r[0]], *r[1:]) for r in k.fetchall()]
        elif d == "mysql":
            k.execute(
                "select t.constraint_type,k.constraint_name,k.column_name,k.referenced_table_name,k.referenced_column_name,rc.delete_rule from information_schema.key_column_usage k join information_schema.table_constraints t on t.constraint_schema=k.constraint_schema and t.constraint_name=k.constraint_name and t.table_name=k.table_name left join information_schema.referential_constraints rc on rc.constraint_schema=k.constraint_schema and rc.constraint_name=k.constraint_name where k.table_schema=%s and k.table_name=%s order by k.constraint_name,k.ordinal_position",
                (sch, n),
            )
            R = k.fetchall()
        else:
            k.execute(
                "select t.constraint_type,k.constraint_name,k.column_name,f.table_name,f.column_name,rc.delete_rule from information_schema.key_column_usage k join information_schema.table_constraints t on t.constraint_schema=k.constraint_schema and t.constraint_name=k.constraint_name and t.table_name=k.table_name left join information_schema.referential_constraints rc on rc.constraint_schema=k.constraint_schema and rc.constraint_name=k.constraint_name left join information_schema.key_column_usage f on f.constraint_schema=rc.unique_constraint_schema and f.constraint_name=rc.unique_constraint_name and f.ordinal_position=k.ordinal_position where k.table_schema=%s and k.table_name=%s order by k.constraint_name,k.ordinal_position",
                (sch, n),
            )
            R = k.fetchall()
        pk = [r[2] for r in R if r[0] == "PRIMARY KEY"]
        F, X = {}, {}
        for r in R:
            if r[0] == "FOREIGN KEY":
                f = F.setdefault(r[1], dict(cols=[], to=r[3], tocols=[], cascade=r[5] == "CASCADE"))
                f["cols"].append(r[2])
                f["tocols"].append(r[4])
            elif r[0] == "UNIQUE":
                X.setdefault(r[1], dict(name=r[1], cols=[], unique=True))["cols"].append(r[2])
        k.execute(f"select count(*) from {quote(n, d)}")
        t = Tab(n, C, pk, F.values(), X.values(), count=k.fetchone()[0])

        def rows(n=n, C=C):
            q = c.cursor()
            q.execute(f"select {', '.join(quote(x.name, d) for x in C)} from {quote(n, d)}")
            while True:
                B = q.fetchmany(5000)
                if not B:
                    return
                for r in B:
                    yield [clean(v.read() if hasattr(v, "read") else v, z) for v, z in zip(r, C)]

        t.rows = rows
        L.append(t)
    return Source(L, d, {}, c.close)


def from_duck(c, what="DuckDB"):
    L = []
    for (n,) in c.execute(
        "select table_name from information_schema.tables where table_schema='main' and table_type='BASE TABLE' order by 1"
    ).fetchall():
        C = [Col(r[1], *kind(r[2]), need=bool(r[3])) for r in c.execute(f"pragma table_info({q2(n)})").fetchall()]
        pk = [r[1] for r in c.execute(f"pragma table_info({q2(n)})").fetchall() if r[5]]
        F = [
            dict(cols=r[0], to=r[1], tocols=r[2], cascade=False)
            for r in c.execute(
                "select constraint_column_names, referenced_table, referenced_column_names from duckdb_constraints() where constraint_type='FOREIGN KEY' and table_name=?",
                [n],
            ).fetchall()
        ]
        t = Tab(n, C, pk, F, count=c.execute(f"select count(*) from {q2(n)}").fetchone()[0])

        def rows(n=n, C=C):
            q = c.cursor()
            q.execute(f"select * from {q2(n)}")
            while B := q.fetchmany(5000):
                for r in B:
                    yield [clean(v, z) for v, z in zip(r, C)]

        t.rows = rows
        L.append(t)
    return Source(L, what, {}, c.close)


def from_book_file(f):
    L = []
    for s in sheets.book(f):
        t = tab_of(s)
        if t:
            L.append(t)
    if not L:
        raise Stop("No table was found in this file")
    return Source(L, ext(f)[1:])


def tab_of(s):
    """a sheet as a table: names from the first row, kinds from the values"""
    if not s.rows:
        return None
    H, seen = [], set()
    for j, c in enumerate(s.rows[0]):
        n = " ".join(sheets.shown(c.v).split()) or f"column{j + 1}"
        b, k = n, 1
        while n.lower() in seen:
            k += 1
            n = f"{b}_{k}"
        seen.add(n.lower())
        H.append(n)
    B = [[c.v for c in r] for r in s.rows[1:]]
    C = []
    for j, n in enumerate(H):
        V = [r[j] for r in B if r[j] is not None]
        k = {type(v) for v in V}
        if not V:
            C.append(Col(n, "long"))
        elif k == {bool}:
            C.append(Col(n, "bool"))
        elif k == {int}:
            C.append(
                Col(n, "int" if max(map(abs, V)) < 2**31 else "big" if max(map(abs, V)) < 2**63 else "num", p=38, sc=0)
            )
        elif k <= {int, float, decimal.Decimal}:
            C.append(Col(n, "real"))
        elif k <= {datetime.datetime, datetime.date}:
            C.append(
                Col(
                    n,
                    "date"
                    if all(
                        not isinstance(v, datetime.datetime) or not (v.hour or v.minute or v.second or v.microsecond)
                        for v in V
                    )
                    else "datetime",
                )
            )
        elif k == {bytes}:
            C.append(Col(n, "blob"))
        else:
            m = max(len(sheets.shown(v)) for v in V)
            C.append(Col(n, "text" if m <= 255 else "long", 255 if m > 100 else max(20, 50 * -(-m // 50))))
            [r.__setitem__(j, sheets.shown(r[j])) for r in B if r[j] is not None]
    t = Tab(s.name, C, count=len(B))
    t.rows = lambda: ([clean(v, c) for v, c in zip(r, C)] for r in B)
    return t


@contextlib.contextmanager
def source(where, a=None):
    a = a or {}
    if re.match(r"\w+://", where):
        s = from_live(where, a)
        try:
            yield s
        finally:
            s.close()
        return
    f = os.path.expanduser(where)
    e = ext(f)
    if not os.path.exists(f):
        raise Stop(f"No such file: {f}")
    if os.path.isdir(f):
        raise Stop(f"{f} is a folder, not a file")
    kit.sound(f)
    with tmpdir() as t:
        if e in (".accdb", ".mdb"):
            s = from_access(
                lock.unlocked(f, a, t), t
            )  # a locked one is opened with the password of this call, as a copy that goes with t
        elif e == ".sql":
            s = from_sql(f, t, a.get("from_dialect"))
        elif e == ".duckdb":
            import duckdb

            s = from_duck(duckdb.connect(f, read_only=True))
        elif e in (".sqlite", ".sqlite3", ".db", ".db3"):
            if open(f, "rb").read(15) != b"SQLite format 3":
                raise Stop("This .db file is not SQLite")
            s = from_sqlite(sqlite3.connect(f"file:{f.replace('?', '%3f').replace('#', '%23')}?mode=ro", uri=True))
        else:
            s = from_book_file(f)
        try:
            yield s
        finally:
            s.close()


# ---------- targets ----------
def to_sqlite(S, o):
    c = sqlite3.connect(o)
    c.execute("pragma journal_mode=off")
    c.execute("pragma synchronous=off")
    for t in order(S.tabs):
        c.execute(ddl(t, "sqlite", True))
        c.executemany(
            f"insert into {q2(t.name)} values ({','.join('?' * len(t.cols))})",
            (
                [
                    str(v)
                    if isinstance(v, (decimal.Decimal, uuid.UUID))
                    else v.isoformat(sep=" ")
                    if isinstance(v, datetime.datetime)
                    else str(v)
                    if isinstance(v, (datetime.date, datetime.time))
                    else int(v)
                    if isinstance(v, bool)
                    else v
                    for v in r
                ]
                for r in t.rows()
            ),
        )
        [c.execute(q) for q in after(t, "sqlite")]
    c.commit()
    broken = c.execute("pragma foreign_key_check").fetchall()
    c.close()
    return dict(broken_links=len(broken)) if broken else {}


def to_sql(S, o, d):
    with open(o, "w", encoding="utf-8") as h:
        h.write(
            f"-- written by tableferry for {d}\n"
            + ("SET NAMES utf8mb4;\nSET FOREIGN_KEY_CHECKS=0;\n" if d == "mysql" else "")
            + ("BEGIN;\n" if d in ("postgres", "sqlite") else "")
        )
        end = "\nGO\n" if d == "sqlserver" else ";\n"
        for t in order(S.tabs):
            h.write("\n" + ddl(t, d, d in ("sqlite", "duckdb")) + end)
            auto = d == "sqlserver" and any(c.auto and t.pk == [c.name] for c in t.cols)
            H = ", ".join(quote(c.name, d) for c in t.cols)
            hold = []
            if auto:
                h.write(f"SET IDENTITY_INSERT {quote(t.name, d)} ON{end}")

            def flush():
                if hold:
                    h.write(
                        (f"INSERT INTO {quote(t.name, d)} ({H}) VALUES\n" + ",\n".join(hold) + end)
                        if d != "oracle"
                        else "".join(f"INSERT INTO {quote(t.name, d)} ({H}) VALUES {x}{end}" for x in hold)
                    )
                    hold.clear()

            for r in t.rows():
                hold.append("(" + ", ".join(literal(v, d) for v in r) + ")")
                if len(hold) >= 500:
                    flush()
            flush()
            if auto:
                h.write(f"SET IDENTITY_INSERT {quote(t.name, d)} OFF{end}")
            [h.write(q + end) for q in after(t, d)]
            if d == "postgres":
                [
                    h.write(
                        f"SELECT setval(pg_get_serial_sequence('{quote(t.name, d)}', '{c.name}'), COALESCE(MAX({quote(c.name, d)}), 1)) FROM {quote(t.name, d)};\n"
                    )
                    for c in t.cols
                    if c.auto and t.pk == [c.name]
                ]
        if d not in ("sqlite", "duckdb"):
            [h.write(q + end) for t in S.tabs for q in links(t, d)]
        h.write(
            ("SET FOREIGN_KEY_CHECKS=1;\n" if d == "mysql" else "")
            + ("COMMIT;\n" if d in ("postgres", "sqlite") else "")
        )
    return dict(dialect=d)


KA = dict(
    int="LONG",
    big="DOUBLE",
    small="INT",
    num="NUMERIC",
    real="DOUBLE",
    bool="BOOLEAN",
    text="TEXT",
    long="MEMO",
    date="SHORT_DATE_TIME",
    datetime="SHORT_DATE_TIME",
    time="TEXT",
    blob="OLE",
    uuid="TEXT",
    json="MEMO",
)


def to_access(S, o):
    p = subprocess.Popen(
        java() + ["write", o, "mdb" if ext(o) == ".mdb" else "accdb"],
        stdin=-1,
        stdout=-1,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    note = []
    names = {}

    def ok(n, used):
        z = re.sub(r"[.!`\[\]]", "_", n).strip()[:64] or "x"
        b, _k = z, 1
        return next(
            z
            for z in [b] + [f"{b[:60]}_{i}" for i in range(2, 999)]
            if z.lower() not in used and not used.add(z.lower())
        )

    used = set()
    TN = {t.name: ok(t.name, used) for t in S.tabs}
    try:
        for t in order(S.tabs):
            u = set()
            CN = names[t.name] = {c.name: ok(c.name, u) for c in t.cols}
            keyed = set(t.pk) | {x for i in t.idx for x in i["cols"]}
            K = []
            for c in t.cols:
                k = KA[c.kind]
                k = (
                    "MONEY"
                    if c.kind == "num" and (c.p, c.sc) == (19, 4)
                    else "DOUBLE"
                    if c.kind == "num" and (c.p or 18) > 28
                    else k
                )
                k = (
                    "TEXT"
                    if k == "MEMO" and c.name in keyed or k == "TEXT" and (c.size or 255) <= 255
                    else "MEMO"
                    if k == "TEXT"
                    else k
                )
                K.append(k)
                if c.kind == "big":
                    note.append(f"{t.name}.{c.name}: big whole numbers became Double (exact up to 15 digits)")
            need = set()
            p.stdin.write(
                json.dumps(
                    dict(
                        table=TN[t.name],
                        cols=[
                            dict(
                                name=CN[c.name],
                                type=k,
                                len=c.size or 255,
                                p=c.p or 18,
                                s=c.sc if c.sc is not None else 4,
                                auto=bool(c.auto and t.pk == [c.name]),
                                need=bool(c.need and c.name not in t.pk),
                            )
                            for c, k in zip(t.cols, K)
                        ],
                        pk=[CN[x] for x in t.pk],
                        idx=[
                            dict(
                                name=ok(i.get("name") or "ix", need),
                                cols=[CN[x] for x in i["cols"]],
                                unique=bool(i.get("unique")),
                            )
                            for i in t.idx
                            if i["cols"] != t.pk
                        ],
                    ),
                    ensure_ascii=False,
                )
                + "\n"
            )
            for r in t.rows():
                R = []
                for v, k, c in zip(r, K, t.cols):
                    if v is None:
                        R.append(None)
                    elif k == "SHORT_DATE_TIME":
                        x = (
                            v
                            if isinstance(v, datetime.datetime)
                            else datetime.datetime(v.year, v.month, v.day)
                            if isinstance(v, datetime.date)
                            else None
                        )
                        x = x.replace(tzinfo=None, microsecond=0) if x else None
                        R.append(x.isoformat() if x and x.year >= 100 else None)
                    elif isinstance(v, (bytes, bytearray)):
                        R.append(dict(b=base64.b64encode(v).decode()))
                    elif k == "MONEY" or k == "NUMERIC":
                        R.append(str(v))
                    elif isinstance(v, decimal.Decimal):
                        R.append(float(v))
                    elif k == "TEXT":
                        s = str(v)
                        note.append(f"{t.name}.{c.name}: text cut to 255 letters") if len(s) > 255 else None
                        R.append(s[:255])
                    elif k == "MEMO":
                        R.append(str(v))
                    else:
                        R.append(v)
                p.stdin.write(json.dumps(dict(r=R), ensure_ascii=False) + "\n")
        for t in S.tabs:
            for f in t.fks:
                p.stdin.write(
                    json.dumps(
                        dict(
                            fk=TN[t.name],
                            cols=[names[t.name][x] for x in f["cols"]],
                            to=TN[f["to"]],
                            tocols=[names[f["to"]][x] for x in f["tocols"]],
                            cascade=bool(f.get("cascade")),
                        )
                    )
                    + "\n"
                ) if f["to"] in TN else None
        p.stdin.close()
    except BrokenPipeError:
        pass
    out = p.stdout.read()
    err = p.stderr.read()
    if p.wait():
        raise Stop("Access could not be written: " + (re.findall(r"Exception[^\n]*", err) or [err[-300:]])[0])
    lost = [json.loads(l) for l in out.split("\n") if l.startswith("{") and "lost" in l]
    return {k: v for k, v in dict(notes=sorted(set(note))[:20], not_carried=lost).items() if v}


def to_duck(S, o):
    import duckdb

    c = duckdb.connect(o)
    fill(c, S)
    c.close()
    return {}


def fill(c, S, links_=True):
    for t in order(S.tabs):
        c.execute(ddl(t, "duckdb", links_))
        len(t.cols)
        import csv, tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".csv", newline="", encoding="utf-8", delete=False) as h:
            w = csv.writer(h, quoting=csv.QUOTE_NONNUMERIC)
            for r in t.rows():
                w.writerow(
                    [
                        "\x01"
                        if v is None
                        else "".join(f"\\x{b:02X}" for b in v)
                        if isinstance(v, (bytes, bytearray))
                        else str(v).lower()
                        if isinstance(v, bool)
                        else str(v)
                        if isinstance(v, (datetime.datetime, datetime.date, datetime.time, decimal.Decimal))
                        else v
                        for v in r
                    ]
                )
        try:
            if t.count != 0:
                c.execute(
                    f"copy {q2(t.name)} from '{h.name}' (format csv, header false, nullstr '\x01', quote '\"', escape '\"', delimiter ',', auto_detect false, strict_mode false, max_line_size 100000000, parallel false)"
                )
        finally:
            os.remove(h.name)


def to_live(S, url, a):
    if not a.get("yes"):
        raise Stop("Writing into a running database needs yes.")
    d, c, sch = connect(url, a)
    k = c.cursor()
    have = set()
    try:
        k.execute(
            "select table_name from "
            + ("user_tables" if d == "oracle" else f"information_schema.tables where table_schema='{sch}'")
        )
        have = {r[0].lower() for r in k.fetchall()}
    except Exception:
        pass
    clash = [t.name for t in S.tabs if t.name.lower() in have]
    if clash:
        raise Stop(f"These tables are already there, nothing was written: {', '.join(clash[:10])}")
    n = 0
    for t in order(S.tabs):
        k.execute(ddl(t, d))
        auto = d == "sqlserver" and any(x.auto and t.pk == [x.name] for x in t.cols)
        k.execute(f"SET IDENTITY_INSERT {quote(t.name, d)} ON") if auto else None
        q = f"INSERT INTO {quote(t.name, d)} ({', '.join(quote(x.name, d) for x in t.cols)}) VALUES ({', '.join(f':{i + 1}' if d == 'oracle' else '%s' for i in range(len(t.cols)))})"
        hold = []
        for r in t.rows():
            hold.append(tuple(r))
            n += 1
            if len(hold) >= 1000:
                k.executemany(q, hold)
                hold = []
        if hold:
            k.executemany(q, hold)
        k.execute(f"SET IDENTITY_INSERT {quote(t.name, d)} OFF") if auto else None
        [k.execute(x) for x in after(t, d)]
        if d == "postgres":
            [
                k.execute(
                    f"SELECT setval(pg_get_serial_sequence(%s, %s), COALESCE(MAX({quote(x.name, d)}), 1)) FROM {quote(t.name, d)}",
                    (quote(t.name, d), x.name),
                )
                for x in t.cols
                if x.auto and t.pk == [x.name]
            ]
    [k.execute(x) for t in S.tabs for x in links(t, d)]
    c.commit()
    c.close()
    return dict(written_rows=n)


def pour_out(S, o, a):
    e = ext(o)
    if re.match(r"\w+://", o):
        return to_live(S, o, a)
    if e in (".sqlite", ".sqlite3", ".db", ".db3"):
        return to_sqlite(S, o)
    if e == ".duckdb":
        return to_duck(S, o)
    if e == ".sql":
        d = NAMES.get((a.get("dialect") or "").lower(), (a.get("dialect") or "").lower())
        d = d or "mysql"
        return to_sql(S, o, d) if d in SAY else (_ for _ in ()).throw(Stop(f"dialect: {', '.join(SAY)}"))
    if e in (".accdb", ".mdb"):
        return to_access(S, o)
    B = []
    for t in S.tabs:
        s = sheets.Sheet(t.name)
        s.rows = [[sheets.Cell(c.name, b=True) for c in t.cols]] + [
            [sheets.Cell(float(v) if isinstance(v, decimal.Decimal) else v) for v in r] for r in t.rows()
        ]
        s.freeze = "A2"
        B.append(s)
        if e == ".xlsx" and len(s.rows) > 1048576:
            raise Stop(f"{t.name} has more rows than Excel holds; use parquet, csv or duckdb")
    return sheets.write(B, o, a)


def as_target(a):
    return a["output"] if re.match(r"\w+://", a["output"]) else target(a)


def norm(v):
    """one way to write a value, whichever database it comes from; nothing and an empty text are two things"""
    if v is None:
        return "\x00"
    if isinstance(v, bool):
        return str(int(v))
    if isinstance(v, int):
        return str(v)
    if isinstance(v, decimal.Decimal):
        return format(v.normalize(), "f") if v else "0"
    if isinstance(v, float):
        return (
            str(int(v))
            if v.is_integer() and abs(v) < 2**53
            else format(decimal.Decimal("%.15g" % v).normalize(), "f")
            if v == v and abs(v) != float("inf")
            else str(v)
        )
    if isinstance(v, datetime.datetime):
        return v.isoformat(sep=" ").removesuffix(" 00:00:00")
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).hex()
    return str(v)


def check(S, o, a):
    """the new file is read again: rows of every table, and sums of every column"""

    def print_(t):
        import hashlib

        n = 0
        h = 0
        for r in t.rows():
            n += 1
            h = (h + int.from_bytes(hashlib.md5("\x1f".join(norm(v) for v in r).encode()).digest()[:8], "big")) % 2**64
        return n, h

    with source(o, a) as Z:
        N = {re.sub(r"\W", "_", t.name).lower(): t for t in Z.tabs}
        out = {}
        allsame = True
        for t in S.tabs:
            z = N.get(re.sub(r"\W", "_", t.name).lower())
            if z is None:
                out[t.name] = "missing"
                allsame = False
                continue
            x, y = print_(t), print_(z)
            same = x == y
            allsame &= same
            out[t.name] = (
                f"{x[0]} rows, equal"
                if same
                else f"{x[0]} rows before, {y[0]} after, "
                + ("some values are written differently" if x[0] == y[0] else "ROWS DIFFER")
            )
        return dict(
            all_equal=allsame,
            tables=out,
            links=f"{sum(len(t.fks) for t in Z.tabs)} of {sum(len(t.fks) for t in S.tabs)}",
        )


def loosen(S):
    """Access also keeps a relation that points at columns which are not unique; every other database refuses it. It is left out and told, the rows stay."""
    out = []
    T_ = {t.name: t for t in S.tabs}
    for t in S.tabs:
        keep = []
        for f in t.fks:
            z = T_.get(f["to"])
            C = set(f["tocols"])
            firm = z is not None and (set(z.pk) == C or any(i.get("unique") and set(i["cols"]) == C for i in z.idx))
            keep.append(f) if firm else out.append(
                f"{t.name} ({', '.join(f['cols'])}) to {f['to']} ({', '.join(f['tocols'])}): "
                + ("these columns are not unique there" if z is not None else "that table is not in this copy")
            )
        t.fks = keep
    return out


def convert(a):
    o = as_target(a)
    with source(a["input"], a) as S:
        if a.get("tables"):
            miss = [n for n in a["tables"] if n not in {t.name for t in S.tabs}]
            if miss:
                raise Stop(f"No table {miss[0]!r}. There are: {', '.join(t.name for t in S.tabs)}")
            S.tabs = [t for t in S.tabs if t.name in a["tables"]]
        if not S.tabs:
            raise Stop("There is no table in this database")
        loose = loosen(S) if ext(o) not in (".accdb", ".mdb") else []
        if re.match(r"\w+://", o):
            r = pour_out(S, o, a)
        else:  # made beside its place, and moved there only when it is whole
            made = os.path.join(os.path.dirname(o), ".making-" + uuid.uuid4().hex[:8] + " " + os.path.basename(o))
            try:
                r = pour_out(S, made, a)
                if "files" in r:
                    P = [(x, x.replace(os.path.splitext(made)[0], os.path.splitext(o)[0])) for x in r["files"]]
                    [os.replace(x, y) for x, y in P]
                    r["files"] = [y for _, y in P]
                else:
                    os.replace(made, o)
            finally:
                for x in (made, made + "-journal", made + ".wal"):
                    os.path.exists(x) and os.remove(x)
        c = (
            check(S, o, a)
            if ext(o) in (".sqlite", ".sqlite3", ".db", ".duckdb", ".sql", ".accdb", ".mdb", ".xlsx") or "://" in o
            else None
        )
        return dict(
            output=o,
            read_from=S.what,
            tables=len(S.tabs),
            rows=sum(t.count or 0 for t in S.tabs),
            **r,
            **({"check": c} if c else {}),
            **({"links_left_out": loose} if loose else {}),
            **{k: (list(v) if isinstance(v, dict) else v) for k, v in S.extra.items()},
            **(
                {"note": "saved queries and views are not carried over; read them with schema"}
                if S.extra.get("queries") or S.extra.get("views")
                else {}
            ),
        )


def schema(a):
    with source(a["input"], a) as S:
        T_ = [t for t in S.tabs if not a.get("table") or t.name == a["table"]]
        d = NAMES.get((a.get("dialect") or "").lower(), (a.get("dialect") or "").lower())
        if a.get("table") and not T_:
            raise Stop(f"No table {a['table']!r}. There are: {', '.join(t.name for t in S.tabs)}")
        if d and d not in SAY:
            raise Stop(f"dialect: {', '.join(SAY)}")
        if d:
            return dict(
                sql=";\n\n".join(
                    [ddl(t, d, d == "sqlite") for t in order(T_)]
                    + [q for t in T_ for q in after(t, d) + (links(t, d) if d != "sqlite" else [])]
                )
                + ";"
            )
        return dict(
            kind=S.what,
            tables=[
                dict(
                    name=t.name,
                    rows=t.count,
                    columns=[
                        f"{c.name}: {c.kind}{f'({c.size})' if c.kind == 'text' and c.size else ''}{' key' if c.name in t.pk else ''}{' auto' if c.auto else ''}{' needed' if c.need else ''}"
                        for c in t.cols
                    ],
                    **(
                        {"links": [f"{', '.join(f['cols'])} -> {f['to']}({', '.join(f['tocols'])})" for f in t.fks]}
                        if t.fks
                        else {}
                    ),
                    **(
                        {"indexes": [f"{', '.join(i['cols'])}{' unique' if i.get('unique') else ''}" for i in t.idx]}
                        if t.idx
                        else {}
                    ),
                )
                for t in T_
            ],
            **S.extra,
        )


def query(a):
    import duckdb

    I = a["input"] if isinstance(a["input"], dict) else {None: a["input"]}
    c = duckdb.connect()
    if not all(isinstance(w, str) and w for w in I.values()):
        raise Stop("input is a file, an address, or {name: file}")
    sql = a["sql"].strip().rstrip(";")
    if not sql:
        raise Stop("sql is empty")
    if len(I) == 1 and re.match(r"\w+://", next(iter(I.values()))):
        d, k, _ = connect(next(iter(I.values())), a)
        cur = k.cursor()
        if not re.match(r"(select|with|show|explain|describe|desc)\b", sql, re.I) and not a.get("yes"):
            raise Stop("This changes a running database; it needs yes.")
        cur.execute(sql)
        H = [x[0] for x in cur.description or []]
        R = [list(r) for r in cur.fetchall()] if cur.description else []
        k.commit()
        k.close()
    else:
        asking(sql)
        with contextlib.ExitStack() as X:
            for n, w in I.items():
                S = X.enter_context(source(w, a))
                for t in S.tabs:
                    t.name = f"{n}_{t.name}" if n else t.name
                    t.fks = []
                fill(c, S, False)
        try:
            q = c.execute(sql)
            H = [x[0] for x in q.description]
            R = [list(r) for r in q.fetchall()]
        except duckdb.Error as e:
            raise sql_fault(e, c)
    if a.get("output"):
        o = target({**a, "input": None})
        s = sheets.Sheet("Result")
        s.rows = [[sheets.Cell(h, b=True) for h in H]] + [[sheets.Cell(v) for v in r] for r in R]
        return dict(output=o, rows=len(R), **(sheets.write([s], o, a) or {}))
    return dict(
        columns=H,
        rows=[
            [
                v
                if isinstance(v, (int, float, str, bool, type(None)))
                else f"<{len(v)} bytes>"
                if isinstance(v, bytes)
                else str(v)
                for v in r
            ]
            for r in R[: a.get("rows", 200)]
        ],
        count=len(R),
    )


def translate(a):
    import sqlglot

    f, t = (NAMES.get(a[k].lower(), a[k].lower()) for k in ("from", "to"))
    bad = [a[k] for k, x in (("from", f), ("to", t)) if x not in SAY]
    if bad:
        raise Stop(f"{bad[0]!r} is not a database this tool translates. It knows: {', '.join(SAY)}")
    try:
        return dict(
            sql=";\n".join(
                sqlglot.transpile(
                    a["sql"], read=f.replace("sqlserver", "tsql"), write=t.replace("sqlserver", "tsql"), pretty=True
                )
            )
        )
    except sqlglot.errors.SqlglotError as e:
        raise Stop(
            "The SQL could not be read: "
            + re.sub(r"<Token token_type: [^>]*?text: ([^,>]*),[^>]*>", r"'\1'", re.sub(r"\x1b\[[0-9;]*m", "", str(e)))[
                :600
            ]
        )


def compare(a):
    with source(a["input"], a) as A, source(a["other"], a) as B:
        x, y = {t.name: t for t in A.tabs}, {t.name: t for t in B.tabs}
        out = {}
        for n in x.keys() & y.keys():
            u, v = x[n], y[n]
            H = [c.name for c in u.cols]
            w = [c.name for c in v.cols]
            d = {}
            if H != w:
                d["columns"] = dict(only_first=[h for h in H if h not in w], only_second=[h for h in w if h not in H])
            both = [h for h in H if h in w]
            key = [k for k in u.pk if k in both] or both
            f = lambda t, R: {tuple(norm(r[t.index(k)]) for k in key): [norm(r[t.index(h)]) for h in both] for r in R}
            P, Q = f(H, u.rows()), f(w, v.rows())
            d.update(
                rows=[u.count, v.count],
                only_first=[list(k) for k in list(P.keys() - Q.keys())[:20]],
                only_second=[list(k) for k in list(Q.keys() - P.keys())[:20]],
                changed=[
                    dict(key=list(k), **{h: [m, z] for h, m, z in zip(both, P[k], Q[k]) if m != z})
                    for k in [k for k in P.keys() & Q.keys() if P[k] != Q[k]][:20]
                ],
            )
            same = not any(d[k] for k in ("only_first", "only_second", "changed")) and "columns" not in d
            out[n] = "equal" if same else d
        return dict(only_in_first=sorted(x.keys() - y.keys()), only_in_second=sorted(y.keys() - x.keys()), tables=out)


@contextlib.contextmanager
def opened(f):
    import duckdb

    c = duckdb.connect()
    with source(f) as S:
        fill(c, S, False)
    try:
        yield c
    finally:
        c.close()


names = lambda c: [
    r[0] for r in c.execute("select table_name from information_schema.tables where table_schema='main'").fetchall()
]


def asking(sql):
    """a statement over files may only ask; one that would change or write something is refused before it runs"""
    if re.match(
        r"\s*(insert|update|delete|drop|alter|create|truncate|replace|merge|copy|attach|detach|install|load|export|import|set|call|vacuum|checkpoint)\b",
        sql,
        re.I,
    ):
        raise Stop("A file is only read here, and this statement would change it. convert makes a new database.")


def sql_fault(e, c=None):
    """what DuckDB said about a statement, in its own plain sentence, with the tables that are there"""
    t = re.sub(r'\nDid you mean "(duckdb_|sqlite_|pg_)[^\n]*', "", re.sub(r"^[A-Za-z ]+ Error: ", "", str(e).strip()))
    return Stop(
        "The SQL did not run: "
        + t[:700]
        + (f"\nTables here: {', '.join(names(c)) or 'none'}" if c is not None and "does not exist" in t else "")
    )


from .rewrite import rewrite  # noqa: E402  it uses the types above

TOOLS = dict(
    [
        T(
            convert,
            "Any database to any database, both ways: Access (accdb, mdb), SQLite, DuckDB, MySQL, PostgreSQL, SQL Server, Oracle, SQL files of all these, and tables (xlsx, csv, json, parquet). Types, primary keys, auto numbers, links and indexes go along; then the new one is read again and compared row by row.",
            ["input", "output"],
            input=WHERE,
            output="new " + WHERE,
            tables=lst("string", "only these"),
            dialect=dict(
                enum=["mysql", "postgres", "sqlserver", "oracle", "sqlite", "duckdb"],
                description="for an .sql output, default mysql",
            ),
            from_dialect="for an .sql input, when guessing goes wrong",
            **PW,
            **YES,
        ),
        T(
            schema,
            "Tables, columns, keys, links, indexes and row counts; with dialect the CREATE statements in that language.",
            ["input"],
            input=WHERE,
            table="only this one",
            dialect="mysql, postgres, sqlserver, oracle, sqlite, duckdb",
            from_dialect="for an .sql input",
            **PW,
        ),
        T(
            query,
            "Ask with SQL. Files answer in DuckDB SQL, also several at once with {name: file} (tables are then name_table); a running database answers in its own. With output the answer becomes a table file.",
            ["input", "sql"],
            input=dict(description=WHERE + "; or {name: file}"),
            sql="one statement",
            rows=whole("shown, default 200"),
            output="table file for the answer",
            overwrite=boo(),
            **PW,
            **YES,
        ),
        T(
            translate,
            "Turn SQL of one database into that of another.",
            ["sql", "from", "to"],
            sql="text",
            **{"from": "mysql, postgres, sqlserver, oracle, sqlite, duckdb", "to": "the same names"},
        ),
        T(
            compare,
            "What differs between two databases of any kinds: tables, columns, rows, values.",
            ["input", "other"],
            input=WHERE,
            other="the second one",
            **PW,
        ),
        T(
            rewrite,
            "What has to be rewritten by hand after an Access file has moved: every saved query (also those behind forms and reports) with the reason why it will not run or would answer differently, and every line of VBA that touches the data. For SQLite and DuckDB each query is really tried on empty copies of the tables. Changes nothing.",
            ["input"],
            input="an Access file (.accdb, .mdb)",
            dialect="where it goes: sqlite (default), duckdb, mysql, postgres, sqlserver, oracle",
            all=boo("also show the queries that need no change"),
            **PW,
        ),
    ]
)
