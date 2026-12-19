"""The simulated options book's ledger: orders, executions, positions, marks and events in its own sqlite file
(owner brief #68, 2026-12-18). No order is ever sent anywhere; a stored price is a quote, never a fill.

The file is ``reports/options_book/book.db`` (created on first use). Writes run under ``BEGIN IMMEDIATE`` so a repeated
cron minute or a restart cannot interleave. Order ids are deterministic (``opt:tom_call:<exit YYYY-MM>:entry|exit``),
so the same leg is one row forever: a retry updates it, it is never duplicated. A leg that could not act is stored with
a ``not_opened`` / ``not_closed`` status and its reason, never silently dropped.

Refuses to run as root against state that belongs to the job user (sgt.core.runas, the same guard OpsStore uses).
Light imports only (stdlib sqlite3), so it is cheap on the throttled runner.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from sgt.core import runas

DB_PATH = Path("reports/options_book") / "book.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY, event TEXT NOT NULL, side TEXT NOT NULL, contract TEXT,
    qty INTEGER, status TEXT NOT NULL, reason TEXT,
    decided_at TEXT, request_at TEXT, quote_at TEXT, received_at TEXT, execution_delay_s REAL,
    price REAL, fee REAL, underlying_bid REAL, underlying_ask REAL,
    bid_size REAL, ask_size REAL, delta REAL, attempts INTEGER NOT NULL DEFAULT 0, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS executions (
    order_id TEXT PRIMARY KEY, event TEXT NOT NULL, side TEXT NOT NULL, contract TEXT NOT NULL,
    qty INTEGER NOT NULL, price REAL NOT NULL, fee REAL NOT NULL,
    decided_at TEXT, request_at TEXT, quote_at TEXT, received_at TEXT, execution_delay_s REAL,
    underlying_bid REAL, underlying_ask REAL, bid_size REAL, ask_size REAL
);
CREATE TABLE IF NOT EXISTS positions (
    event TEXT PRIMARY KEY, contract TEXT NOT NULL, underlying TEXT NOT NULL, type TEXT NOT NULL,
    strike REAL NOT NULL, expiration TEXT NOT NULL, multiplier REAL NOT NULL, qty INTEGER NOT NULL,
    entry_price REAL NOT NULL, entry_at TEXT NOT NULL, entry_fee REAL NOT NULL, premium_paid REAL NOT NULL,
    underlying_entry_ask REAL NOT NULL, entry_session TEXT NOT NULL, exit_session TEXT NOT NULL,
    status TEXT NOT NULL, days_to_expiration INTEGER, entry_delta REAL,
    mark_bid REAL, mark_mid REAL, mark_at TEXT, mark_stale INTEGER NOT NULL DEFAULT 0, feed TEXT
);
CREATE TABLE IF NOT EXISTS marks (
    event TEXT NOT NULL, session TEXT NOT NULL, value REAL, mid REAL, quote_at TEXT,
    stale INTEGER NOT NULL DEFAULT 0, day_label TEXT, PRIMARY KEY (event, session)
);
CREATE TABLE IF NOT EXISTS events (
    event TEXT PRIMARY KEY, entry_session TEXT NOT NULL, exit_session TEXT NOT NULL,
    contract TEXT, qty INTEGER, status TEXT NOT NULL, reason TEXT,
    premium_paid REAL, fees REAL, option_pnl REAL, stock_pnl REAL,
    underlying_entry_ask REAL, underlying_exit_bid REAL, expiration TEXT, intrinsic REAL, note TEXT,
    entry_fee REAL, entry_delta REAL, entry_spread REAL, exit_spread REAL
);
"""

# Columns added after the first ledger shipped (owner brief #69, 2026-12-19): the two-basis performance figures and
# the cost lines. Added by an idempotent migration so a ledger written by the pre-#69 code keeps its rows and gains
# the columns (NULL for every existing row). {table: {column: "TYPE"}}.
_MIGRATIONS = {
    "positions": {"entry_delta": "REAL"},
    "events": {"entry_fee": "REAL", "entry_delta": "REAL", "entry_spread": "REAL", "exit_spread": "REAL"},
}


class Book:
    """The ledger. One connection per process; writes are atomic transactions."""

    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = Path(path)
        runas.check(self.path)                       # root must not create/alter state owned by the job user
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.path), timeout=30.0, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript(_SCHEMA)          # executescript runs in its own transaction; not wrapped in BEGIN
        self._migrate()

    def _migrate(self) -> None:
        """Add any column a newer code version needs that an older ledger file lacks. Idempotent: a column that is
        already present is left alone. SQLite ``ADD COLUMN`` is a cheap metadata change (existing rows read NULL)."""
        for table, cols in _MIGRATIONS.items():
            have = {r[1] for r in self._db.execute(f"PRAGMA table_info({table})").fetchall()}
            for name, decl in cols.items():
                if name not in have:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "Book":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    class _Tx:
        def __init__(self, db: sqlite3.Connection) -> None:
            self._db = db

        def __enter__(self) -> sqlite3.Connection:
            self._db.execute("BEGIN IMMEDIATE")
            return self._db

        def __exit__(self, exc_type: object, *_: object) -> None:
            self._db.execute("ROLLBACK" if exc_type else "COMMIT")

    def _tx(self) -> "Book._Tx":
        return Book._Tx(self._db)

    # -- reads -----------------------------------------------------------------
    def order(self, order_id: str) -> dict | None:
        r = self._db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        return dict(r) if r else None

    def execution(self, order_id: str) -> dict | None:
        r = self._db.execute("SELECT * FROM executions WHERE order_id=?", (order_id,)).fetchone()
        return dict(r) if r else None

    def open_position(self) -> dict | None:
        r = self._db.execute("SELECT * FROM positions WHERE status IN ('open','not_closed') "
                             "ORDER BY entry_at DESC LIMIT 1").fetchone()
        return dict(r) if r else None

    def positions(self) -> list[dict]:
        return [dict(r) for r in self._db.execute("SELECT * FROM positions ORDER BY entry_at").fetchall()]

    def orders(self) -> list[dict]:
        return [dict(r) for r in self._db.execute("SELECT * FROM orders ORDER BY event, side DESC").fetchall()]

    def events(self) -> list[dict]:
        return [dict(r) for r in self._db.execute("SELECT * FROM events ORDER BY exit_session").fetchall()]

    def marks(self, limit: int = 400) -> list[dict]:
        rows = self._db.execute("SELECT * FROM marks ORDER BY session DESC, event DESC LIMIT ?",
                                (max(1, int(limit)),)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def event(self, event: str) -> dict | None:
        r = self._db.execute("SELECT * FROM events WHERE event=?", (event,)).fetchone()
        return dict(r) if r else None

    # -- writes ----------------------------------------------------------------
    # Each public write wraps ONE ``BEGIN IMMEDIATE``. The ``_i_*`` helpers hold the SQL only, so the composite writes
    # (``open_entry`` / ``close_exit``) run every statement of a lifecycle step inside a SINGLE transaction: a crash
    # between the order row and the position row cannot leave a half-written event (owner brief #69, 2026-12-19).
    _ORDER_COLS = ("event", "side", "contract", "qty", "status", "reason", "decided_at", "request_at", "quote_at",
                   "received_at", "execution_delay_s", "price", "fee", "underlying_bid", "underlying_ask",
                   "bid_size", "ask_size", "delta", "updated_at")
    _EXEC_COLS = ("event", "side", "contract", "qty", "price", "fee", "decided_at", "request_at", "quote_at",
                  "received_at", "execution_delay_s", "underlying_bid", "underlying_ask", "bid_size", "ask_size")
    _POS_COLS = ("event", "contract", "underlying", "type", "strike", "expiration", "multiplier", "qty",
                 "entry_price", "entry_at", "entry_fee", "premium_paid", "underlying_entry_ask",
                 "entry_session", "exit_session", "status", "days_to_expiration", "entry_delta")
    _EVENT_COLS = ("entry_session", "exit_session", "contract", "qty", "status", "reason", "premium_paid", "fees",
                   "option_pnl", "stock_pnl", "underlying_entry_ask", "underlying_exit_bid", "expiration",
                   "intrinsic", "note", "entry_fee", "entry_delta", "entry_spread", "exit_spread")

    def _i_order(self, db: sqlite3.Connection, order_id: str, fields: dict[str, Any]) -> None:
        cols = self._ORDER_COLS
        db.execute(
            "INSERT INTO orders (id, attempts, " + ", ".join(cols) + ") "
            "VALUES (:id, 1, " + ", ".join(f":{c}" for c in cols) + ") "
            "ON CONFLICT(id) DO UPDATE SET attempts=attempts+1, "
            + ", ".join(f"{c}=excluded.{c}" for c in cols),
            {"id": order_id, **{k: fields.get(k) for k in cols}})

    def _i_execution(self, db: sqlite3.Connection, order_id: str, fields: dict[str, Any]) -> bool:
        cols = self._EXEC_COLS
        cur = db.execute(
            "INSERT OR IGNORE INTO executions (order_id, " + ", ".join(cols) + ") "
            "VALUES (:order_id, " + ", ".join(f":{c}" for c in cols) + ")",
            {"order_id": order_id, **{k: fields.get(k) for k in cols}})
        return cur.rowcount == 1

    def _i_position(self, db: sqlite3.Connection, fields: dict[str, Any]) -> None:
        cols = self._POS_COLS
        db.execute(
            "INSERT OR IGNORE INTO positions (" + ", ".join(cols) + ") "
            "VALUES (" + ", ".join(f":{c}" for c in cols) + ")",
            {k: fields.get(k) for k in cols})

    def _i_event(self, db: sqlite3.Connection, event: str, fields: dict[str, Any]) -> None:
        cols = self._EVENT_COLS
        db.execute(
            "INSERT INTO events (event, " + ", ".join(cols) + ") "
            "VALUES (:event, " + ", ".join(f":{c}" for c in cols) + ") "
            "ON CONFLICT(event) DO UPDATE SET "
            + ", ".join(f"{c}=excluded.{c}" for c in cols),
            {"event": event, **{k: fields.get(k) for k in cols}})

    def _i_set_mark(self, db: sqlite3.Connection, event: str, *, mark_bid, mark_mid, mark_at, stale,
                    days_to_expiration, feed) -> None:
        db.execute("UPDATE positions SET mark_bid=?, mark_mid=?, mark_at=?, mark_stale=?, "
                   "days_to_expiration=COALESCE(?, days_to_expiration), feed=? WHERE event=?",
                   (mark_bid, mark_mid, mark_at, 1 if stale else 0, days_to_expiration, feed, event))

    def record_order(self, order_id: str, fields: dict[str, Any]) -> None:
        """Upsert the single row for this leg, bumping its attempt count. The deterministic id makes this idempotent:
        a repeated minute updates the row, never adds one."""
        with self._tx() as db:
            self._i_order(db, order_id, fields)

    def record_execution(self, order_id: str, fields: dict[str, Any]) -> bool:
        """Store the one execution for a leg. Returns False when it already exists (the leg already acted): the first
        usable quote acts, a later minute does nothing."""
        with self._tx() as db:
            return self._i_execution(db, order_id, fields)

    def open_the_position(self, fields: dict[str, Any]) -> None:
        with self._tx() as db:
            self._i_position(db, fields)

    def open_entry(self, order_id: str, order: dict[str, Any], execution: dict[str, Any], position: dict[str, Any],
                   event: str, event_fields: dict[str, Any]) -> bool:
        """The whole entry (order, execution, position, event) in ONE transaction. Returns whether the execution was
        the first (the leg acted): a repeated minute or a restart after a crash finds the execution already there and
        changes nothing. Atomic, so a crash can never leave an order without its position (owner brief #69)."""
        with self._tx() as db:
            self._i_order(db, order_id, order)
            acted = self._i_execution(db, order_id, execution)
            if acted:
                self._i_position(db, position)
                self._i_event(db, event, event_fields)
            return acted

    def close_exit(self, order_id: str, order: dict[str, Any], execution: dict[str, Any], event: str,
                   event_fields: dict[str, Any], *, mark: dict[str, Any]) -> None:
        """The whole exit (order, execution, the final mark, the position status, the event) in ONE transaction."""
        with self._tx() as db:
            self._i_order(db, order_id, order)
            self._i_execution(db, order_id, execution)
            self._i_set_mark(db, event, **mark)
            db.execute("UPDATE positions SET status='closed' WHERE event=?", (event,))
            self._i_event(db, event, event_fields)

    def set_position_status(self, event: str, status: str) -> None:
        with self._tx() as db:
            db.execute("UPDATE positions SET status=? WHERE event=?", (status, event))

    def set_position_mark(self, event: str, *, mark_bid: float | None, mark_mid: float | None, mark_at: str | None,
                          stale: bool, days_to_expiration: int | None, feed: str | None) -> None:
        with self._tx() as db:
            self._i_set_mark(db, event, mark_bid=mark_bid, mark_mid=mark_mid, mark_at=mark_at, stale=stale,
                             days_to_expiration=days_to_expiration, feed=feed)

    def record_mark(self, event: str, session: str, *, value: float | None, mid: float | None,
                    quote_at: str | None, stale: bool, day_label: str | None) -> None:
        with self._tx() as db:
            db.execute(
                "INSERT INTO marks (event, session, value, mid, quote_at, stale, day_label) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(event, session) DO UPDATE SET "
                "value=excluded.value, mid=excluded.mid, quote_at=excluded.quote_at, stale=excluded.stale, "
                "day_label=excluded.day_label",
                (event, session, value, mid, quote_at, 1 if stale else 0, day_label))

    def upsert_event(self, event: str, fields: dict[str, Any]) -> None:
        with self._tx() as db:
            self._i_event(db, event, fields)


def write_json(path: Path, obj: dict) -> Path:
    """Write the site's report atomically (temp file, then rename)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str))
    os.replace(tmp, path)
    return path
