"""The way into running databases."""

import os
from .kit import Stop

NAMES = {"mssql": "sqlserver", "postgresql": "postgres", "mariadb": "mysql"}
WHERE = "file (accdb, mdb, sqlite, db, duckdb, sql, xlsx, csv, json, parquet) or address mysql://, postgres://, sqlserver://, oracle://user@host:port/database"
PW = dict(
    password_file="text file holding the password, so it is not written in the talk; for a running database, and for an Access file that has a password (used for that one opening, never kept)"
)
YES = dict(yes="needed only for writing into a running database: say why you may")


def connect(url, a):
    """mysql://user@host:port/db, postgres://…, sqlserver://…, oracle://…; the password comes from a file, never from the talk"""
    from urllib.parse import urlparse, unquote

    u = urlparse(url)
    d = NAMES.get(u.scheme, u.scheme)
    w = (
        open(os.path.expanduser(a["password_file"])).read().strip()
        if a.get("password_file")
        else unquote(u.password or "")
    )
    h, db, user = u.hostname or "127.0.0.1", u.path.lstrip("/"), unquote(u.username or "")
    try:
        return d, *door(d, h, u.port, user, w, db)
    except Stop:
        raise
    except Exception as e:  # the driver's own words name classes and numbers; the reader needs the cause
        s = str(e).lower()
        why = (
            "nothing answers at that address"
            if "refused" in s or "unreachable" in s or "not known" in s or "getaddrinfo" in s
            else "no answer came in time"
            if "timed out" in s or "timeout" in s
            else "the user name or password was not accepted"
            if "denied" in s or "authentication" in s or "password" in s or "login" in s
            else "there is no database of that name"
            if "unknown database" in s or "does not exist" in s
            else "the connection failed"
        )
        raise Stop(
            f"No way into the {d} database at {h}{':' + str(u.port) if u.port else ''}: {why}. Check the address, and that the database is running."
        )


def door(d, h, port, user, w, db):
    if d == "mysql":
        import pymysql

        return pymysql.connect(
            host=h, port=port or 3306, user=user, password=w, database=db or None, charset="utf8mb4"
        ), db
    if d == "postgres":
        import psycopg

        return psycopg.connect(host=h, port=port or 5432, user=user, password=w, dbname=db), "public"
    if d == "sqlserver":
        import pymssql

        return pymssql.connect(server=h, port=str(port or 1433), user=user, password=w, database=db), "dbo"
    if d == "oracle":
        import oracledb

        return oracledb.connect(user=user, password=w, dsn=f"{h}:{port or 1521}/{db}"), user.upper()
    raise Stop("Address: mysql://, postgres://, sqlserver:// or oracle://user@host:port/database")
