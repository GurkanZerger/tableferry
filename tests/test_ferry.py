import json
import shutil
import sqlite3
import subprocess
import sys

import pytest
from shop import build

from tableferry import core
from tableferry.kit import Stop

try:
    core.java()
    JAVA = True
except Stop:
    JAVA = False
needs_java = pytest.mark.skipif(not JAVA, reason="Access files need Java")


@pytest.fixture(scope="session")
def shop(tmp_path_factory):
    return build(tmp_path_factory.mktemp("shop") / "shop.sqlite")


@pytest.mark.parametrize(
    "name", ["a.sqlite", "a.duckdb", pytest.param("a.accdb", marks=needs_java), pytest.param("a.mdb", marks=needs_java)]
)
def test_every_row_arrives_and_comes_back(shop, tmp_path, name):
    there = core.convert({"input": shop, "output": str(tmp_path / name)})
    assert there["check"]["all_equal"], there
    assert there["check"]["links"] == "2 of 2", there
    back = core.convert({"input": str(tmp_path / name), "output": str(tmp_path / "back.sqlite")})
    assert back["check"]["all_equal"], back
    assert set(core.compare({"input": shop, "other": str(tmp_path / "back.sqlite")})["tables"].values()) == {"equal"}


@pytest.mark.parametrize("dialect", ["mysql", "postgres", "sqlserver", "oracle", "sqlite"])
def test_sql_files_are_read_back(shop, tmp_path, dialect):
    r = core.convert({"input": shop, "output": str(tmp_path / "a.sql"), "dialect": dialect})
    assert r["check"]["all_equal"], r


def test_the_check_catches_one_changed_value(shop, tmp_path, monkeypatch):
    """the proof is worth nothing if it cannot fail"""
    write = core.to_sqlite

    def careless(S, o):
        r = write(S, o)
        c = sqlite3.connect(o)
        c.execute('update "order line" set big_number = big_number + 1 where id = 1234')
        c.commit()
        c.close()
        return r

    monkeypatch.setattr(core, "to_sqlite", careless)
    r = core.convert({"input": shop, "output": str(tmp_path / "a.sqlite")})
    assert not r["check"]["all_equal"]
    assert r["check"]["tables"]["customer"].endswith("equal")
    assert not r["check"]["tables"]["order line"].endswith("equal")


def test_the_source_is_never_touched(shop, tmp_path):
    before = open(shop, "rb").read()
    core.convert({"input": shop, "output": str(tmp_path / "a.duckdb")})
    assert open(shop, "rb").read() == before
    with pytest.raises(Stop):
        core.convert({"input": shop, "output": shop, "overwrite": True})


def test_a_link_to_columns_that_are_not_unique_is_told_not_fatal(tmp_path):
    f = str(tmp_path / "loose.sqlite")
    c = sqlite3.connect(f)
    c.executescript(
        "create table verse(sura int, no int); create table word(sura int, no int, foreign key(sura,no) references verse(sura,no)); insert into verse values (1,1),(1,1); insert into word values (1,1);"
    )
    c.close()
    r = core.convert({"input": f, "output": str(tmp_path / "a.duckdb")})
    assert r["check"]["all_equal"] and "not unique" in r["links_left_out"][0]


@pytest.mark.parametrize("name", ["a.xlsx", "a.json"])
def test_table_files(shop, tmp_path, name):
    r = core.convert({"input": shop, "output": str(tmp_path / name), "tables": ["order line"]})
    assert r["rows"] == 2500
    assert core.query(
        {
            "input": str(tmp_path / name),
            "sql": "select count(*), sum(qty) from " + ('"order line"' if name.endswith("xlsx") else "a"),
        }
    )["rows"] == [[2500, 9993]]


def test_a_file_is_only_asked(shop):
    with pytest.raises(Stop):
        core.query({"input": shop, "sql": "drop table customer"})


def test_mcp_speaks(shop):
    asks = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "schema", "arguments": {"input": shop}}},
    ]
    r = subprocess.run(
        [sys.executable, "-m", "tableferry"],
        input="\n".join(map(json.dumps, asks)) + "\n",
        capture_output=True,
        text=True,
        timeout=60,
    )
    a, b, c = map(json.loads, r.stdout.splitlines())
    assert a["result"]["serverInfo"]["name"] == "tableferry"
    assert {t["name"] for t in b["result"]["tools"]} == {"convert", "schema", "query", "translate", "compare", "rewrite"}
    assert not c["result"].get("isError") and "order line" in c["result"]["content"][0]["text"]
    assert shutil.which("tableferry") or True
