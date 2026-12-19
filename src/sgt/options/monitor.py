"""The options book's nightly self-check (owner brief #69, 2026-12-19: "Identify the next genuine observation and make
its monitoring automatic").

The report (``book_report._verify``) already gives each entry / exit session one of three answers: verified, problem,
incomplete. This module is how a problem, or a report that was never rewritten after the close, reaches the nightly
report's "needs you" block without anyone opening the site. It reads the two report FILES only (the book's and the
drill's), strictly and bounded; it opens no ledger and no connection. Mechanics only: no price and no result.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
ROOT = Path("reports/options_book")
MAX_BYTES = 2_000_000
MAX_LINES = 4
REPORT_GRACE_MIN = 20          # the report job runs 12 minutes after the close


def _read(path: Path) -> dict | None | str:
    """The report as a dict; None when there is no file; a short reason when it cannot be used."""
    try:
        if not path.exists():
            return None
        if path.stat().st_size > MAX_BYTES:
            return "the report file is too large to read"
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return "the report file could not be read"
    return data if isinstance(data, dict) else "the report file has an unexpected shape"


def _written_on(rep: dict) -> date | None:
    try:
        at = datetime.fromisoformat(str(rep.get("generated_at")))
    except ValueError:
        return None
    return at.astimezone(ET).date() if at.tzinfo is not None else None


def _one(name: str, rep: dict | None | str, day: date, after_close: bool, expected: bool) -> list[str]:
    if rep is None:
        return [f"{name}: no report file was written"] if expected and after_close else []
    if isinstance(rep, str):
        return [f"{name}: {rep}"]
    out: list[str] = []
    if expected and after_close and _written_on(rep) != day:
        out.append(f"{name}: the report was not rewritten after today's close, so today's session is not checked")
    for c in rep.get("checks") or []:
        if isinstance(c, dict) and c.get("state") == "problem":
            out.append(f"{name}: {str(c.get('role'))[:8]} session {str(c.get('session'))[:10]}: "
                       f"{str(c.get('detail'))[:160]}")
    return out


def needs_lines(day: date, now_et: datetime, root: Path = ROOT, cal=None) -> list[str]:
    """Lines for the nightly "needs you" block; empty when both reports are in order or nothing was due.

    The book's report is expected on every session once the book has ever written one (the report job runs daily).
    The drill's is expected only while a drill is unfinished: a finished or never-started drill is silent."""
    root = Path(root)
    if cal is None:
        from sgt.intraday.calendar import default_calendar
        cal = default_calendar()
    session = cal.is_session(day)
    after_close = False
    if session:
        close = cal.bounds(day).rth_close
        after_close = (now_et - close).total_seconds() >= REPORT_GRACE_MIN * 60
    book = _read(root / "book.json")
    lines = _one("options book", book, day, after_close, expected=session and book is not None)
    drill_dir = root / "drill"
    running = (drill_dir / "plan.json").exists() and not (drill_dir / "done").exists()
    drill = _read(drill_dir / "book.json")
    if running or isinstance(drill, dict):
        lines += _one("options drill (machinery check, not performance)", drill, day, after_close,
                      expected=session and running)
    return lines[:MAX_LINES]
