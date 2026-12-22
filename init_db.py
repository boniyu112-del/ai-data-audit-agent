"""One-time import. Existing databases are only checked."""
import sqlite3
from contextlib import closing

from server import _DB, _FIELDS, _connect, read_excel


def main():
    rows = sorted(tuple(order[k] for k in _FIELDS) for order in read_excel())
    if len(rows) != 5 or len({r[0] for r in rows}) != 5 or any(
        type(i) is not int or type(a) is not int or s not in ("已付款", "待付款")
        for i, a, s in rows
    ):
        raise ValueError("Unexpected Excel data")
    if _DB.parent.resolve(strict=True) != _DB.parent:
        raise ValueError("Unexpected data directory")
    try:
        _DB.touch(exist_ok=False)
    except FileExistsError:
        print("Existing database: checking read-only")
    else:
        with closing(sqlite3.connect(_DB)) as conn, conn:
            conn.execute("BEGIN")
            conn.execute("""
                CREATE TABLE orders (
                    order_id INTEGER PRIMARY KEY,
                    amount INTEGER NOT NULL,
                    status TEXT NOT NULL
                )
            """)
            conn.executemany("INSERT INTO orders VALUES (?, ?, ?)", rows)
    with closing(_connect()) as conn:
        schema = conn.execute("PRAGMA table_info(orders)").fetchall()
        if [(r[1], r[2], r[5]) for r in schema] != [
            ("order_id", "INTEGER", 1), ("amount", "INTEGER", 0), ("status", "TEXT", 0)
        ]:
            raise ValueError("Unexpected orders schema; database left unchanged")
        if conn.execute("SELECT * FROM orders ORDER BY order_id").fetchall() != rows:
            raise ValueError("Database differs from Excel; no overwrite")
    print("Verified 5 orders")


if __name__ == "__main__":
    main()
