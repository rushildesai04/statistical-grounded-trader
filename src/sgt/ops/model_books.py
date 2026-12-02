"""Lifecycle check of the daily model books (2026-12-02, after the missed close of 2026-12-01).

A daily-model call is held close(t) -> close(t+1) and is not a position unless today's live 15:50 decision renews it
(owner review 2026-11-16). ``flat_without_decision`` enforces that inside the last ten minutes of the session; nothing
checked it afterwards, so a path that skipped the step (11-13: a crashed decision; 12-01: a guard on the month's model
file) left the book holding expired calls and the next session's return read like a model result.

This module only READS and REPORTS: it writes no order and decides no liquidation. It answers, for a book and a
session, "is what the book holds after that close backed by a valid live decision of that session?", so the nightly
digest can name a book that carries expired calls, and both reports can label the return made on them.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.intraday.calendar import default_calendar
from sgt.ops.store import OpsStore

ET = ZoneInfo("America/New_York")
VOID_AFTER = (15, 55)       # = sgt.megacap.live.VOID_AFTER (a test pins the two together)
EPS = 1e-9
# book -> the decision folders (under the reports root) that must ALL hold a live decision for the book to trade
BOOKS: dict[str, tuple[str, ...]] = {
    "megacap": ("megacap_forward/decisions",),
    "megacap_ext": ("megacap_ext/decisions",),
    "megacap_long": ("megacap_forward/decisions", "megacap_ext/decisions"),
}


def read_decision(path: Path) -> dict | None:
    """The decision in ``path``, or None when the file is missing, cut short, not JSON, or not shaped like a decision
    (a date and a position per name). An unreadable file is NO decision: callers fail closed on it."""
    try:
        dec = json.loads(Path(path).read_text())
        date.fromisoformat(dec["date"])
        pos = dec["positions"]
        if not isinstance(pos, dict) or not pos:
            return None
        for v in pos.values():
            int(v["position"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return dec


def was_live(dec: dict) -> bool:
    """True when ``dec`` is a valid live decision of its own date: realtime, stamped that day before the close and not
    after 15:55 ET (the pre-registered void rule). The same test ``sms_control.model_fill`` applies at 15:50, without
    its "is it still today" part, so it can be asked about a past session."""
    try:
        d = date.fromisoformat(dec["date"])
        written = datetime.fromisoformat(str(dec["written_at"]).replace("Z", "+00:00")).astimezone(ET)
    except (KeyError, TypeError, ValueError):
        return False
    cal = default_calendar()
    if dec.get("mode") != "realtime" or not cal.is_session(d):
        return False
    close = cal.bounds(d).rth_close
    return written.date() == d and written < close and (written.hour, written.minute) <= VOID_AFTER


def previous_session(d: date) -> date | None:
    cal, x = default_calendar(), d - timedelta(days=1)
    for _ in range(10):
        if cal.is_session(x):
            return x
        x -= timedelta(days=1)
    return None


def held_after(db: OpsStore, strategy: str, session: date) -> dict[str, float]:
    """What the book holds after ``session``'s close: its latest mark on or before that session, then every order
    still scheduled to fill by that close (so a closing order written at 15:50 counts before the evening mark)."""
    with db.tx() as c:
        r = c.execute("SELECT holdings FROM book_nav WHERE strategy=? AND session<=? ORDER BY session DESC LIMIT 1",
                      (strategy, session.isoformat())).fetchone()
        h = json.loads(r["holdings"] or "{}") if r else {}
        for o in c.execute("SELECT symbol, target FROM book_orders WHERE strategy=? AND status='scheduled' "
                           "AND fill_session<=? ORDER BY fill_session, id", (strategy, session.isoformat())):
            h[o["symbol"]] = o["target"]
    return {s: float(w) for s, w in h.items() if abs(float(w)) > EPS}


def unbacked(db: OpsStore, strategy: str, session: date, root: Path = Path("reports")) -> str | None:
    """Why what ``strategy`` held after ``session``'s close is NOT backed by a live decision of that session, or None
    when it is (or the book held nothing, or the book is not a daily model book). Two cases are named:
    no valid live decision for the session in a folder the book needs, and a held name the decision called flat or
    the other way. A name the decision called and the book does not hold is not flagged: sizing may reject it."""
    folders = BOOKS.get(strategy)
    if not folders:
        return None
    held = held_after(db, strategy, session)
    if not held:
        return None
    called: dict[str, int] = {}
    for folder in folders:
        dec = read_decision(Path(root) / folder / f"{session}.json")
        if dec is None or not was_live(dec):
            return f"no live decision {session:%m-%d}"
        called.update({s: int(v["position"]) for s, v in dec["positions"].items()})
    against = sorted(s for s, w in held.items() if called.get(s, 0) * w <= 0)
    if against:
        return f"{', '.join(against)} held against the {session:%m-%d} decision"
    return None


def carried(db: OpsStore, strategy: str, session: date, root: Path = Path("reports")) -> str | None:
    """Label for the book's return ON ``session``: the reason when it was made on calls no live decision of the
    session before backed (so it is not a model result), else None."""
    prev = previous_session(session)
    return unbacked(db, strategy, prev, root) if prev else None


def open_problems(db: OpsStore, session: date, root: Path = Path("reports")) -> list[str]:
    """One line per model book that, after ``session``'s close, still holds calls with no live decision behind them."""
    from sgt.ops.book import fmt_targets

    out = []
    for strategy in BOOKS:
        why = unbacked(db, strategy, session, root)
        if why:
            out.append(f"{strategy} still holds {fmt_targets(held_after(db, strategy, session))}: {why}; "
                       f"carried into the next session, not a model call")
    return out
