"""What the move leaves behind: queries and VBA. The Access side is played by the lines the Java reader would write."""

import base64
import json
import struct
import types

import pytest
from test_ferry import needs_java, shop  # noqa: F401

from tableferry import core, rewrite as rw
from tableferry.kit import Stop

CODE = """Attribute VB_Name = "Tools"
Option Compare Database
' CurrentDb in a comment is nothing
Public Function Vat(x)
    Vat = x * 1.2
End Function
Sub Clean()
    CurrentDb.Execute "DELETE FROM customer " & _
        "WHERE active = 0"
    MsgBox "select a customer from the list"
    n = DCount("*", "customer")
End Sub
""".replace("\n", "\r\n")


def pack(b):
    """VBA compression without any copying: valid, only not small"""
    out = b"\x01"
    for i in range(0, len(b), 3000):
        part = b[i : i + 3000]
        body = b"".join(b"\x00" + part[j : j + 8] for j in range(0, len(part), 8))
        out += struct.pack("<H", 0xB000 | len(body) - 1) + body
    return out


def project():
    rec = lambda k, v: struct.pack("<HI", k, len(v)) + v
    head = rec(0x03, struct.pack("<H", 1254)) + struct.pack("<HI", 0x09, 4) + b"\0" * 6
    one = (
        rec(0x19, b"Tools") + rec(0x1A, b"XQZ") + rec(0x32, "XQZ".encode("utf-16-le")) + rec(0x31, struct.pack("<I", 5))
    )
    return {"dir": pack(head + one + rec(0x21, b"") + rec(0x2B, b"")), "XQZ": b"junk!" + pack(CODE.encode("cp1254"))}


def col(n, t="TEXT"):
    return {"name": n, "type": t, "len": 50, "p": 0, "s": 0, "auto": False, "need": False, "default": None}


QUERIES = {
    "Good": "SELECT customer.name FROM customer WHERE customer.active=1;",
    "OnGood": "SELECT Good.name FROM Good;",
    "Stars": 'SELECT name FROM customer WHERE name Like "A*";',
    "Cross": "TRANSFORM Count(id) SELECT name FROM customer GROUP BY name PIVOT active;",
    "OnCross": "SELECT * FROM Cross_;",
    "Yes": "SELECT name FROM customer WHERE (customer.active)=-1;",
    "Taxed": "SELECT Vat(id) AS t, Nz(name) FROM customer;",
    "~sq_cOrders~sq_cList1": "SELECT name FROM customer WHERE id=Forms![Orders]!Box;",
}


@pytest.fixture
def access(tmp_path, monkeypatch):
    f = tmp_path / "old.accdb"
    f.write_bytes(b"\0\1\0\0Standard ACE DB\0" + b"\0" * 5000)
    L = [
        {
            "table": "customer",
            "cols": [col("id", "LONG"), col("name"), col("active", "BOOLEAN")],
            "pk": ["id"],
            "idx": [],
            "count": 3,
        }
    ]
    L += [{"query": n, "sql": q} for n, q in QUERIES.items()]
    L += [{"object": "form", "name": "Orders"}, {"object": "macro", "name": "AutoExec"}]
    L += [{"stream": n, "b": base64.b64encode(b).decode()} for n, b in project().items()]
    out = "\n".join(map(json.dumps, L))
    monkeypatch.setattr(rw.core, "java", lambda: [])
    monkeypatch.setattr(rw.lock, "unlocked", lambda f, a, t: f)
    monkeypatch.setattr(rw.kit, "sound", lambda f: None)
    monkeypatch.setattr(
        rw.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=out, stderr="")
    )
    return str(f)


def test_the_compression_of_vba():
    plain = bytes.fromhex("0119B000616263646566676800696A6B6C6D6E6F70007172737475762E")
    assert rw.unpack(plain) == b"abcdefghijklmnopqrstuv."  # nothing to copy
    assert rw.unpack(bytes.fromhex("0103B002614500")) == b"a" * 73  # one letter and one copy
    assert rw.unpack(pack(CODE.encode() * 50)) == CODE.encode() * 50  # more than one chunk
    with pytest.raises(ValueError):
        rw.unpack(b"\x00abc")


@pytest.mark.parametrize("dialect", ["sqlite", "duckdb", "postgres"])
def test_queries_that_need_work(access, dialect):
    r = core.TOOLS["rewrite"][0]({"input": access, "dialect": dialect})
    bad = {q["name"]: " ".join(q["why"]) for q in r["queries_to_rewrite"]}
    assert r["queries_without_findings"][:2] == ["Good", "OnGood"]
    assert "quietly find nothing" in bad["Stars"]
    assert "crosstab" in bad["Cross"]
    assert "Vat" in bad["Taxed"] and "COALESCE" in bad["Taxed"]
    assert "yes/no" in bad["Yes"]
    assert "open form" in bad["~sq_cOrders~sq_cList1"]
    if dialect != "postgres":
        assert "not in this file" in bad["OnCross"]
    assert (
        next(q for q in r["queries_to_rewrite"] if q["name"].startswith("~"))["behind"] == "form Orders, control List1"
    )


def test_lines_of_vba_that_touch_the_data(access):
    r = rw.rewrite({"input": access})
    (m,) = r["vba"]
    assert (m["name"], m["kind"], m["lines"]) == ("Tools", "module", 11)
    assert [(x["line"], x["in"]) for x in m["touches_data"]] == [(7, "Clean"), (10, "Clean")]
    assert "WHERE active = 0" in m["touches_data"][0]["code"]
    assert "domain function" in m["touches_data"][-1]["why"]
    assert r["macros"] == ["AutoExec"]


def test_what_is_no_trouble_is_not_reported():
    for q in (
        "SELECT [a b] FROM t WHERE c='x & y'",
        "SELECT IIf(a,1,2) FROM t",
        "SELECT n FROM t WHERE n Like 'abc'",
        "SELECT a FROM t WHERE a IN (1,2)",
        "SELECT a FROM t WHERE (a-b)=-1",
    ):
        assert rw.reasons(q, "sqlite") == [], q


@needs_java
def test_a_real_file_without_code(shop, tmp_path):  # noqa: F811
    core.convert({"input": shop, "output": str(tmp_path / "a.accdb")})
    r = rw.rewrite({"input": str(tmp_path / "a.accdb")})
    assert r["summary"]["queries"] == 0 and "could_not_read" not in r, r


def test_only_access_files(shop):  # noqa: F811
    with pytest.raises(Stop):
        rw.rewrite({"input": shop})
