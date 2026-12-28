# tableferry

**Move a database into another kind, and prove that every row arrived.**

Access, SQLite, DuckDB, MySQL, PostgreSQL, SQL Server, Oracle, SQL dumps and Excel, in both directions. When the copy is made, tableferry opens it again, reads every row of every table and compares it with the source. You do not get "done"; you get this:

```console
$ tableferry convert shop.accdb shop.sqlite
{
 "read_from": "Access",
 "tables": 3,
 "rows": 2750,
 "check": {
  "all_equal": true,
  "tables": {
   "customer": "200 rows, equal",
   "product": "50 rows, equal",
   "order line": "2500 rows, equal"
  },
  "links": "2 of 2"
 }
}
```

If a single value differs, the table is named and the command ends with exit code 2.

## Why it exists

It was made for a real case: the Access files behind a study database of the words of the Quran. Access does not run on a Mac, and a converter that only says "finished" is not enough for work that cannot be made again. The largest of those files is 136 MB with 17 tables and 429,590 rows. tableferry carried it into SQLite in about ten seconds on a Mac Studio, and every row was equal.

## Install

```console
uv tool install "tableferry[all] @ git+https://github.com/GurkanZerger/tableferry"
```

Python 3.12 or newer. Access files also need Java 11 or newer (macOS: `brew install openjdk`); everything else works without it. Microsoft Access itself is never needed.

## On the command line

```console
tableferry convert old.accdb new.sqlite                 # Access to SQLite
tableferry convert old.mdb dump.sql --dialect postgres  # a dump for PostgreSQL
tableferry convert shop.sqlite shop.accdb               # and back into Access
tableferry convert shop.accdb mysql://root@127.0.0.1/shop --yes
tableferry schema shop.accdb                            # tables, keys, links, indexes
tableferry query shop.accdb "select count(*) from customer"
tableferry compare before.accdb after.duckdb            # what differs, row by row
tableferry rewrite old.accdb --dialect sqlite           # queries and VBA that need work after the move
```

## With Claude or another assistant (MCP)

Without a command, tableferry is an MCP server over stdio:

```json
{ "mcpServers": { "tableferry": { "command": "tableferry" } } }
```

It offers six tools: `convert`, `schema`, `query`, `translate` (SQL of one database into that of another), `compare` and `rewrite`. Then you can say: *"Move this Access file to SQLite and tell me whether anything was lost."*

## What still has to be rewritten

The rows arrive by themselves. The saved queries and the VBA do not, and `rewrite` tells you which of them need your hand, and why:

```console
$ tableferry rewrite old.accdb
{
 "to": "sqlite",
 "summary": {"queries": 28, "queries_to_rewrite": 14, "vba_modules": 8, "vba_lines": 412, "vba_lines_that_touch_data": 8, ...},
 "queries_to_rewrite": [
  {
   "name": "~sq_cOrders~sq_cProducts",
   "behind": "form Orders, control Products",
   "sql": "SELECT code, title FROM product WHERE maker=Forms![Orders]!Maker;",
   "why": ["reads a value from an open form (Forms!...): the program that asks has to pass it", ...]
  }, ...
```

- **Queries**: all of them, also the hidden ones behind forms, reports and lists. For SQLite and DuckDB each one is tried on empty copies of the tables. For the others it is only read. A query that would run but answer differently is named too: `Like "A*"` finds nothing outside Access, and says nothing about it.
- **VBA**: every line that touches the data, with its module, procedure and line number: SQL written into the code, DAO and ADO, `DoCmd.RunSQL`, `DLookup` and its family, `RowSource` and the like. The source is read out of the file itself; Access is not needed.
- **Not seen**: SQL that the code puts together from small pieces, what macros do (only their names are listed), and the VBA of files in the Access 2000 format. The list is a careful reader, not a guarantee.

## What goes along

| | |
|---|---|
| Carried over | tables, column types, primary keys, auto numbers, links (foreign keys), indexes, binary data, Access files with a password |
| Not carried over | saved queries and views (shown by `schema`, judged by `rewrite`), forms, reports, macros, VBA, triggers, stored procedures |
| Told, never hidden | links that the new database would refuse, text that Access has to cut at 255 letters, whole numbers that Access keeps as Double |

The source is opened for reading only. The new file is written beside its place and moved there when it is whole. Writing into a running database needs `--yes`, and tables that already exist are never replaced.

## What the check is worth

Every row becomes a fingerprint of all its values, and the fingerprints of source and copy are compared. An empty text and nothing are two different things. Numbers with a fraction are compared to 15 digits, which is what a double can hold. The order of rows is not compared. One of the tests changes a single value behind the back of the converter and expects the check to notice.

Tested there and back: Access (`.accdb`, `.mdb`), SQLite, DuckDB, and a running MySQL and PostgreSQL. Dumps for SQL Server and Oracle are written and read again by tableferry, but they have not been tried on running servers yet. Reports are welcome.

## Others that may suit you better

- [AccessConverter](https://github.com/clytras/AccessConverter): Access into MySQL, SQLite or JSON, with Java inside the package.
- [Bani](https://bani.tools/): a migration engine between the large servers, with MCP.
- [db-migration-validator](https://github.com/IgnacioMendozaRojas/db-migration-validator): checks a migration that something else has made.
- [mdbtools](https://github.com/mdbtools/mdbtools): the classic reader for Access files.

tableferry is for the case where you want both, the move and the proof, for a file on your desk.

## Thanks

The Access format is read and written by [Jackcess](https://jackcess.sourceforge.io). Questions are answered by [DuckDB](https://duckdb.org), and SQL is translated by [SQLGlot](https://github.com/tobymao/sqlglot).

Apache License 2.0. Made by Gürkan Zergeroğlu in Ankara, with Claude.
