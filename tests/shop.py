"""A small made-up shop with every awkward thing a real database holds."""

import datetime
import sqlite3

WORDS = [
    "İğdeli şişe",
    "O'Brien & Sons",
    'say "hi"',
    "line\nbreak",
    "日本語",
    "back\\slash",
    "emoji 🕊️",
    "  spaces  ",
    "a,b;c",
    "100%",
]


def build(path, orders=2500):
    c = sqlite3.connect(path)
    c.executescript("""
        create table customer (id integer primary key autoincrement, name varchar(80) not null, note text, since date, active boolean);
        create table product (code varchar(12) primary key, title varchar(120), price decimal(19,4), weight real, photo blob);
        create table "order line" (id integer primary key, customer_id integer not null references customer(id) on delete cascade,
            product varchar(12) references product(code), qty integer, placed datetime, big_number bigint);
        create index ix_line_product on "order line"(product);
        create unique index ux_customer on customer(name, since);
    """)
    day = datetime.date(1999, 12, 31)
    for i in range(200):
        c.execute(
            "insert into customer(name,note,since,active) values (?,?,?,?)",
            (
                f"{WORDS[i % len(WORDS)]} {i}",
                None if i % 7 == 0 else "x" * (i * 5 + 1),
                str(day + datetime.timedelta(i * 31)),
                i % 2,
            ),
        )
    for i in range(50):
        c.execute(
            "insert into product values (?,?,?,?,?)",
            (
                f"P-{i:04}",
                WORDS[-1 - i % len(WORDS)],
                round(i * 1.37, 4),
                i / 7,
                bytes([i, 0, 255, 39, 10]) if i % 3 else None,
            ),
        )
    for i in range(orders):
        c.execute(
            'insert into "order line" values (?,?,?,?,?,?)',
            (
                i + 1,
                i % 200 + 1,
                f"P-{i % 50:04}",
                i % 9,
                f"2024-02-{i % 29 + 1:02} {i % 24:02}:{i % 60:02}:07",
                10**12 + i,
            ),
        )
    c.commit()
    c.close()
    return str(path)
