"""SQLite 连接与表结构初始化。"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Generator, Optional

from app.data_layout import DataLayout, default_data_root

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS "transaction" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_time TEXT NOT NULL,
    type TEXT NOT NULL,
    amount INTEGER NOT NULL,
    category TEXT DEFAULT '',
    merchant TEXT DEFAULT '',
    remark TEXT DEFAULT '',
    trade_no TEXT,
    platform TEXT DEFAULT '',
    source TEXT NOT NULL DEFAULT 'MANUAL',
    create_time TEXT NOT NULL,
    update_time TEXT NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0,
    ai_category TEXT DEFAULT '',
    manual_category TEXT DEFAULT ''
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_transaction_trade_no
    ON "transaction"(trade_no) WHERE trade_no IS NOT NULL AND trade_no != '';

CREATE INDEX IF NOT EXISTS idx_transaction_trade_time ON "transaction"(trade_time);
CREATE INDEX IF NOT EXISTS idx_transaction_deleted ON "transaction"(deleted);

CREATE TABLE IF NOT EXISTS budget (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT,
    category TEXT NOT NULL,
    amount INTEGER NOT NULL,
    source TEXT NOT NULL DEFAULT 'USER',
    status TEXT NOT NULL DEFAULT 'CONFIRMED',
    remark TEXT DEFAULT '',
    create_time TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_budget_date ON budget(date);
CREATE INDEX IF NOT EXISTS idx_budget_category ON budget(category);

CREATE TABLE IF NOT EXISTS system_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS budget_analysis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    period TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    create_time TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_budget_analysis_date_period
    ON budget_analysis(date, period);
"""


def budget_db_path(layout: Optional[DataLayout] = None) -> str:
    root = layout.root if layout else default_data_root()
    stock_dir = os.path.join(root, "stock")
    os.makedirs(stock_dir, exist_ok=True)
    return os.path.join(stock_dir, "budget.db")


def init_db(db_path: Optional[str] = None) -> str:
    path = db_path or budget_db_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(_SCHEMA_SQL)
        conn.commit()
    return path


@contextmanager
def get_conn(db_path: Optional[str] = None) -> Generator[sqlite3.Connection, None, None]:
    path = db_path or budget_db_path()
    init_db(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
