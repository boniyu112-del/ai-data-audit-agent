"""Build synthetic orders in a fresh checkout. Never replace existing inputs."""
import sqlite3
from contextlib import closing
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
PAID, PENDING = "已付款", "待付款"
NORMAL = [(1001, 120, PAID), (1002, 80, PENDING), (1003, 200, PAID),
          (1004, 150, PENDING), (1005, 50, PAID)]
ANOMALY = [(1001, 120, PAID), (1002, 95, PENDING), (1003, 200, PENDING),
           (1004, 150, PENDING), (1006, 35, PAID)]


def main():
    cases = [(ROOT / "data", NORMAL), (ROOT / "audit_case/data", ANOMALY)]
    for folder, _ in cases:
        if folder.resolve() != folder:
            raise SystemExit("Refusing redirected data directory")
        for name in ("orders.xlsx", "orders.db", "orders.db-journal", "orders.db-wal", "orders.db-shm"):
            path = folder / name
            if path.exists() or path.is_symlink():
                raise SystemExit("Existing data detected. Use a fresh checkout. No files created.")

    for folder, rows in cases:
        folder.mkdir(parents=True, exist_ok=True)
        book = Workbook()
        book.active.append(["订单ID", "金额", "状态"])
        for row in NORMAL:
            book.active.append(row)
        with (folder / "orders.xlsx").open("xb") as stream:
            book.save(stream)
        db = folder / "orders.db"
        db.touch(exist_ok=False)
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE orders (order_id INTEGER PRIMARY KEY, "
                         "amount INTEGER NOT NULL, status TEXT NOT NULL)")
            conn.executemany("INSERT INTO orders VALUES (?, ?, ?)", rows)
    print("Created synthetic normal and anomaly datasets.")


if __name__ == "__main__":
    main()
