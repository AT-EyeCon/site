"""SQLite storage. One file, created on first use. Path from INVEST_DB (default ./data/invest.db)."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, stored_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS watchlists (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, tickers TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS holdings (id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, shares REAL NOT NULL, cost_basis REAL, imported_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS paper_accounts (id INTEGER PRIMARY KEY, name TEXT NOT NULL, starting_cash REAL NOT NULL, cash REAL NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS paper_trades (id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL, ticker TEXT NOT NULL, side TEXT NOT NULL,
  shares REAL NOT NULL, price REAL NOT NULL, fill_price REAL NOT NULL, commission REAL NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, decided_on TEXT NOT NULL, rating TEXT NOT NULL,
  thesis TEXT NOT NULL, confidence INTEGER, horizon_days INTEGER NOT NULL DEFAULT 90, price_at_decision REAL,
  price_source TEXT, origin TEXT NOT NULL DEFAULT 'manual', research_id INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_runs (id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, mode TEXT NOT NULL, as_of TEXT,
  result TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spend (id INTEGER PRIMARY KEY, run_id INTEGER, provider TEXT, model TEXT, input_tokens INTEGER,
  output_tokens INTEGER, cost_usd REAL NOT NULL, estimated INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, markdown TEXT NOT NULL, created_at TEXT NOT NULL);
"""

_lock = threading.RLock()
_conns: dict[str, sqlite3.Connection] = {}


def db_path() -> str:
    return os.environ.get("INVEST_DB", str(Path.cwd() / "data" / "invest.db"))


def conn() -> sqlite3.Connection:
    path = db_path()
    with _lock:
        c = _conns.get(path)
        if c is None:
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.executescript(SCHEMA)
            _conns[path] = c
        return c


def reset_connections() -> None:
    with _lock:
        for c in _conns.values():
            c.close()
        _conns.clear()


def rows(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in conn().execute(sql, params).fetchall()]


def one(sql: str, params: tuple = ()) -> dict | None:
    r = rows(sql, params)
    return r[0] if r else None


def execute(sql: str, params: tuple = ()) -> int:
    c = conn()
    with _lock:
        cur = c.execute(sql, params)
        return cur.lastrowid


def get_setting(key: str, default=None):
    r = one("SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(r["value"]) if r else default


def set_setting(key: str, value) -> None:
    execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)))
