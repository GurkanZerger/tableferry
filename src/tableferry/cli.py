"""tableferry on the command line; without a command it is an MCP server."""

import argparse, json, sys
from . import __version__
from .kit import serve, words


def main():
    p = argparse.ArgumentParser(
        prog="tableferry", description="Move a database into another kind and prove that every row arrived."
    )
    p.add_argument("--version", action="version", version=__version__)
    s = p.add_subparsers(dest="command")
    c = s.add_parser("convert", help="move INPUT into OUTPUT, read OUTPUT again and compare every row")
    c.add_argument("input"), c.add_argument("output")
    c.add_argument("--tables", nargs="+", help="only these tables")
    c.add_argument(
        "--dialect", choices=["mysql", "postgres", "sqlserver", "oracle", "sqlite", "duckdb"], help="for an .sql output"
    )
    c.add_argument("--overwrite", action="store_true")
    c.add_argument("--yes", action="store_const", const="command line", help="allow writing into a running database")
    c = s.add_parser("schema", help="tables, columns, keys, links, indexes")
    c.add_argument("input"), c.add_argument("--table"), c.add_argument("--dialect")
    c = s.add_parser("query", help="ask a file or a running database with SQL")
    c.add_argument("input"), c.add_argument("sql"), c.add_argument("--rows", type=int), c.add_argument("--output")
    c = s.add_parser("compare", help="what differs between two databases of any kinds")
    c.add_argument("input"), c.add_argument("other")
    c = s.add_parser("rewrite", help="the saved queries and VBA lines of an Access file that need work after the move")
    c.add_argument("input"), c.add_argument("--dialect", help="where it goes, default sqlite")
    c.add_argument("--all", action="store_true", help="also show the queries that need no change")
    s.add_parser("mcp", help="run as an MCP server over stdio (the default)")
    for n, q in s.choices.items():
        if n != "mcp":
            q.add_argument("--password-file", dest="password_file")
    a = {k: v for k, v in vars(p.parse_args()).items() if v not in (None, False)}
    from .core import TOOLS

    command = a.pop("command", "mcp")
    if command == "mcp":
        return serve("tableferry", TOOLS)
    try:
        r = TOOLS[command][0](a)
    except Exception as e:
        sys.exit("tableferry: " + words(e))
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    # a copy that is not the same is a failure for scripts too
    if command == "convert" and r.get("check", {}).get("all_equal") is False:
        sys.exit(2)


if __name__ == "__main__":
    main()
