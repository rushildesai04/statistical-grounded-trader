"""Machinery drill for the simulated options book (owner brief #69, 2026-12-19).

A drill runs the SAME ``tom_call.step`` / book / report code as the real book, but with a synthetic entry/exit pair
standing in for the turn-of-month window and on a SEPARATE ledger (``reports/options_book/drill/book.db``). It is the
way to verify the whole registered path against LIVE broker quotes now, instead of waiting for the first real event on
2026-12-30. The date substitution is an explicit ``EventCalendar`` handed to the step path, never a monkeypatch; the
real book builds its own calendar and never reads a drill plan.

Everything a drill writes is labelled ``"kind": "drill"`` with the sentence "machinery drill: synthetic event dates,
live quotes; not a strategy event and not performance". A drill's ledger, report and comparison are its own files, so a
drill row can never reach the real book's ledger, report totals or comparison. One drill runs at a time; a finished
drill stays on disk (a new ``drill-start`` archives it under ``history/`` before starting, so history is preserved) and
``drill-start`` refuses while a drill is still unfinished.

This package imports no broker connection (the script hands the live fetch in, as ``chain.py`` is handed its client).
"""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

from sgt.options import book as bk
from sgt.options import calendar as oc
from sgt.options import tom_call as tc

DEFAULT_ROOT = Path("reports/options_book")
DRILL_NOTE = "machinery drill: synthetic event dates, live quotes; not a strategy event and not performance"


class DrillCalendar(oc.EventCalendar):
    """A synthetic entry/exit pair standing in for the turn-of-month window. Sessions and snapshot windows still come
    from the real exchange calendar (a drill uses live quotes at real session times); only the role, the event id and
    the planned exit are the drill's. ``kind`` labels every ledger and report row as a drill."""

    kind = "drill"

    def __init__(self, entry: date, exit_: date, event: str, cal: Any = None) -> None:
        super().__init__(cal, lead_min=tc.SPEC.snapshot_lead_min,
                         exp_min_days_after_exit=tc.SPEC.exp_min_days_after_exit,
                         exp_window_days=tc.SPEC.exp_window_days)
        self.entry = entry
        self.exit = exit_
        self.event = event

    def role(self, day: date) -> str | None:
        if day == self.entry:
            return "entry"
        if day == self.exit:
            return "exit"
        return None

    def event_for_entry(self, entry_day: date) -> str:
        return self.event

    def event_for_exit(self, exit_day: date) -> str:
        return self.event

    def exit_session_for_entry(self, entry_day: date) -> date | None:
        return self.exit

    def next_window(self, today: date) -> dict:
        return {"entry_session": self.entry.isoformat(), "exit_session": self.exit.isoformat(),
                "note": "machinery drill: a synthetic entry/exit pair, not a turn-of-month event"}


# -- paths & plan -----------------------------------------------------------------------------------------------------

def _dir(root: Path) -> Path:
    return Path(root) / "drill"


def plan_path(root: Path) -> Path:
    return _dir(root) / "plan.json"


def book_path(root: Path) -> Path:
    return _dir(root) / "book.db"


def report_path(root: Path) -> Path:
    return _dir(root) / "book.json"


def off_path(root: Path) -> Path:
    return _dir(root) / "OFF"


def done_path(root: Path) -> Path:
    return _dir(root) / "done"


def load_plan(root: Path) -> dict | None:
    """The current drill plan, strictly bounded; None when there is none or it cannot be read."""
    p = plan_path(root)
    try:
        if not p.exists() or p.stat().st_size > 10_000:
            return None
        data = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        date.fromisoformat(str(data["entry"]))
        date.fromisoformat(str(data["exit"]))
        if not isinstance(data["event"], str):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return data


def unfinished(root: Path) -> bool:
    """A drill is unfinished when a plan exists and the ``done`` marker is absent. The runner's shell checks exactly
    this before starting the interpreter (the CPU is throttled)."""
    return load_plan(root) is not None and not done_path(root).exists()


def _calendar(cal: Any = None) -> Any:
    from sgt.options.calendar import default_calendar
    return cal or default_calendar()


# -- start ------------------------------------------------------------------------------------------------------------

def start(root: Path, entry_s: str | None, exit_s: str | None, now: datetime, *, cal: Any = None,
          say: Callable[[str], None] = print) -> int:
    if not entry_s or not exit_s:
        say("drill-start needs --entry YYYY-MM-DD and --exit YYYY-MM-DD")
        return 2
    try:
        entry = date.fromisoformat(entry_s)
        exit_ = date.fromisoformat(exit_s)
    except ValueError:
        say("drill-start: --entry and --exit must be YYYY-MM-DD dates")
        return 2
    if entry >= exit_:
        say("drill-start: the entry date must be before the exit date")
        return 2
    if unfinished(root):
        pl = load_plan(root)
        say(f"drill-start refused: a drill is still unfinished (entry {pl['entry']}, exit {pl['exit']}); "
            "let it finish or remove its done-state before starting another")
        return 2
    cal = _calendar(cal)
    if not cal.is_session(entry) or not cal.is_session(exit_):
        say("drill-start: both --entry and --exit must be exchange sessions (live quotes act at the close)")
        return 2

    d = _dir(root)
    # A previous drill has finished (plan present, done present): archive it so its history is preserved.
    if plan_path(root).exists() and done_path(root).exists():
        _archive(root, say)
    d.mkdir(parents=True, exist_ok=True)
    # a fresh ledger for the new drill (the archived one kept its own copy)
    book_path(root).unlink(missing_ok=True)
    report_path(root).unlink(missing_ok=True)
    done_path(root).unlink(missing_ok=True)
    event = f"opt:tom_call:drill:{entry.isoformat()}_{exit_.isoformat()}"
    plan = {"kind": "drill", "entry": entry.isoformat(), "exit": exit_.isoformat(), "event": event,
            "started_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"), "note": DRILL_NOTE}
    bk.write_json(plan_path(root), plan)
    say(f"drill started: synthetic entry {entry}, exit {exit_}; {DRILL_NOTE}")
    return 0


def _archive(root: Path, say: Callable[[str], None]) -> None:
    pl = load_plan(root) or {}
    stamp = str(pl.get("started_at") or datetime.now(timezone.utc).isoformat(timespec="seconds"))
    safe = stamp.replace(":", "").replace("+", "_")
    dest = _dir(root) / "history" / safe
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("plan.json", "book.db", "book.json", "done"):
        src = _dir(root) / name
        if src.exists():
            shutil.move(str(src), str(dest / name))
    say(f"previous finished drill archived to {dest}")


# -- step -------------------------------------------------------------------------------------------------------------

def _finished(book: bk.Book, plan: dict, now: datetime, cal: Any) -> bool:
    """Finished = nothing held, and either the exit is booked and that session has CLOSED, or the window has fully
    passed. Waiting for the close matters: the report's session checks turn from "incomplete" to their answer only in
    a report written after the close, and the job stops running once the ``done`` marker exists (2026-12-19)."""
    ev = book.event(plan["event"])
    if book.open_position() is not None:
        return False
    today = now.astimezone(tc.ET).date()
    if ev is not None and ev.get("status") == "closed":
        win = oc.snapshot_window(today, cal) if cal.is_session(today) else None
        return win is None or now >= win[1]
    return today > date.fromisoformat(plan["exit"])          # the window has fully passed; nothing more will act


def step(root: Path, now: datetime, *, make_fetch: Callable[[Callable], tuple], cal: Any = None,
         say: Callable[[str], None] = print) -> int:
    plan = load_plan(root)
    if plan is None:
        say("drill-step: no drill plan; nothing to do")
        return 0
    if done_path(root).exists():
        say("drill-step: the current drill has finished; nothing to do (start a new one to run again)")
        return 0
    cal = _calendar(cal)
    dc = DrillCalendar(date.fromisoformat(plan["entry"]), date.fromisoformat(plan["exit"]), plan["event"], cal)
    fetch, close = make_fetch(lambda: datetime.now(timezone.utc))
    book = bk.Book(book_path(root))
    try:
        line = tc.step(now, book=book, fetch=fetch, report_path=report_path(root), off_path=off_path(root), events=dc)
        if _finished(book, plan, now, cal):
            done_path(root).write_text(now.astimezone(timezone.utc).isoformat(timespec="seconds") + "\n")
            line += " (drill finished)"
    finally:
        close()
        book.close()
    say(f"options drill: {line}")
    return 0


def main(args: Any, now: datetime, *, make_fetch: Callable[[Callable], tuple], say: Callable[[str], None] = print,
         root: Path = DEFAULT_ROOT) -> int:
    if args.action == "drill-start":
        return start(root, args.entry, args.exit_, now, say=say)
    return step(root, now, make_fetch=make_fetch, say=say)
