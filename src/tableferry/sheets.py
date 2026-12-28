"""Table files: Excel, CSV, JSON and Parquet as rows, both ways."""

import csv, datetime, decimal, json, os
from .kit import Stop, ext


class Cell:
    def __init__(self, v, b=False):
        self.v, self.b = v, b


class Sheet:
    def __init__(self, name):
        self.name, self.rows, self.freeze = name, [], None


def shown(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer() and abs(v) < 2**53:
        return str(int(v))
    return str(v)


def of(name, head, rows):
    s = Sheet(name)
    s.rows = [[Cell(h) for h in head]] + [[Cell(v) for v in r] for r in rows]
    return s


def book(f):
    e, name = ext(f), os.path.splitext(os.path.basename(f))[0]
    if e in (".xlsx", ".xlsm"):
        import openpyxl

        w = openpyxl.load_workbook(f, read_only=True, data_only=True)
        out = []
        for ws in w.worksheets:
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            while rows and all(v is None for v in rows[-1]):
                rows.pop()
            if rows:
                out.append(of(ws.title, rows[0], rows[1:]))
        w.close()
        return out
    if e in (".csv", ".tsv", ".parquet"):
        import duckdb

        # every column of a CSV is read as it is meant, but a number that would lose its leading zero stays text
        q = (
            duckdb.execute("select * from read_parquet(?)", [f])
            if e == ".parquet"
            else duckdb.execute("select * from read_csv(?, sample_size=-1)", [f])
        )
        return [of(name, [c[0] for c in q.description], q.fetchall())]
    if e == ".json":
        x = json.load(open(f, encoding="utf-8"))
        tables = (
            {name: x}
            if isinstance(x, list)
            else {k: v for k, v in x.items() if isinstance(v, list)}
            if isinstance(x, dict)
            else {}
        )
        out = []
        for n, rows in tables.items():
            if rows and all(isinstance(r, dict) for r in rows):
                head = list(dict.fromkeys(k for r in rows for k in r))
                out.append(
                    of(
                        n,
                        head,
                        [
                            [
                                json.dumps(v, ensure_ascii=False) if isinstance(v := r.get(k), (dict, list)) else v
                                for k in head
                            ]
                            for r in rows
                        ],
                    )
                )
        return out
    raise Stop(f"tableferry does not read {e or 'a file without an ending'}")


def plain(v):
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    return (
        bytes(v).hex() if isinstance(v, (bytes, bytearray)) else float(v) if isinstance(v, decimal.Decimal) else str(v)
    )


def write(sheets, o, a=None):
    e = ext(o)
    if e == ".xlsx":
        import openpyxl

        w = openpyxl.Workbook(write_only=True)
        for s in sheets:
            ws = w.create_sheet(s.name[:31])
            ws.freeze_panes = s.freeze
            for r in s.rows:
                ws.append(
                    [
                        c.v
                        if c.v is None
                        or isinstance(c.v, (str, int, float, bool, datetime.datetime, datetime.date, datetime.time))
                        else plain(c.v)
                        for c in r
                    ]
                )
        w.save(o)
        return {}
    if e == ".json":
        x = {s.name: [dict(zip([c.v for c in s.rows[0]], [c.v for c in r])) for r in s.rows[1:]] for s in sheets}
        json.dump(
            x if len(x) > 1 else next(iter(x.values())),
            open(o, "w", encoding="utf-8"),
            ensure_ascii=False,
            indent=1,
            default=plain,
        )
        return {}
    if e not in (".csv", ".parquet"):
        raise Stop(f"tableferry does not write {e or 'a file without an ending'}")
    files = []
    for s in sheets:
        f = o if len(sheets) == 1 else f"{os.path.splitext(o)[0]} - {s.name.replace('/', '_')}{e}"
        if e == ".csv":
            with open(f, "w", newline="", encoding="utf-8") as h:
                csv.writer(h).writerows(
                    [
                        [
                            plain(c.v) if isinstance(c.v, (bytes, bytearray, datetime.datetime, datetime.date)) else c.v
                            for c in r
                        ]
                        for r in s.rows
                    ]
                )
        else:
            import pyarrow, pyarrow.parquet

            head = [c.v for c in s.rows[0]]
            pyarrow.parquet.write_table(pyarrow.table({h: [r[i].v for r in s.rows[1:]] for i, h in enumerate(head)}), f)
        files.append(f)
    return {} if len(files) == 1 else {"files": files}
