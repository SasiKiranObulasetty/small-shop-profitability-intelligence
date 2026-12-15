"""SQLite schema management, connection helper, and idempotent CSV seeding."""

from __future__ import annotations

import csv
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from backend.config import get_data_dir, get_db_path, should_seed_on_startup

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS skus (
    sku_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_cost REAL NOT NULL CHECK (unit_cost > 0),
    unit_price REAL NOT NULL CHECK (unit_price > 0),
    stock_on_hand INTEGER NOT NULL CHECK (stock_on_hand >= 0),
    reorder_point INTEGER NOT NULL CHECK (reorder_point >= 0),
    supplier_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_date TEXT NOT NULL,
    tx_type TEXT NOT NULL CHECK (tx_type IN ('sale', 'return', 'wastage')),
    sku_id TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    discount_amount REAL NOT NULL DEFAULT 0.0 CHECK (discount_amount >= 0),
    restocked INTEGER NOT NULL DEFAULT 0 CHECK (restocked IN (0, 1)),
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (sku_id) REFERENCES skus (sku_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions (tx_date);
CREATE INDEX IF NOT EXISTS idx_transactions_sku ON transactions (sku_id);

CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_date TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses (expense_date);
"""


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row factory and foreign keys enabled."""
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(db_path: Path | None = None, seed: bool | None = None) -> None:
    """Create database tables and optionally seed from CSV if empty."""
    do_seed = should_seed_on_startup() if seed is None else seed
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        if not do_seed:
            return

        sku_count = conn.execute("SELECT COUNT(*) FROM skus").fetchone()[0]
        if sku_count == 0:
            _seed_from_csv(conn, get_data_dir())


def _seed_from_csv(conn: sqlite3.Connection, data_dir: Path) -> None:
    skus_file = data_dir / "skus.csv"
    tx_file = data_dir / "transactions.csv"
    exp_file = data_dir / "expenses.csv"
    now = _utc_now_iso()

    if skus_file.exists():
        with skus_file.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        conn.executemany(
            """
            INSERT INTO skus (
                sku_id, name, category, unit_cost, unit_price,
                stock_on_hand, reorder_point, supplier_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["sku_id"].strip(),
                    r["name"].strip(),
                    r["category"].strip(),
                    float(r["unit_cost"]),
                    float(r["unit_price"]),
                    int(r["stock_on_hand"]),
                    int(r["reorder_point"]),
                    r["supplier_name"].strip(),
                )
                for r in rows
            ],
        )

    if tx_file.exists():
        with tx_file.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        conn.executemany(
            """
            INSERT INTO transactions (
                tx_date, tx_type, sku_id, quantity, unit_price,
                unit_cost, discount_amount, restocked, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["tx_date"].strip(),
                    r["tx_type"].strip(),
                    r["sku_id"].strip(),
                    int(r["quantity"]),
                    float(r["unit_price"]),
                    float(r["unit_cost"]),
                    float(r["discount_amount"] or 0.0),
                    int(r.get("restocked", 0) or 0),
                    (r.get("reason") or "").strip(),
                    now,
                )
                for r in rows
            ],
        )

    if exp_file.exists():
        with exp_file.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        conn.executemany(
            """
            INSERT INTO expenses (
                expense_date, category, description, amount, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    r["expense_date"].strip(),
                    r["category"].strip(),
                    r["description"].strip(),
                    float(r["amount"]),
                    now,
                )
                for r in rows
            ],
        )
