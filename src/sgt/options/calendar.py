"""The options book's event calendar (owner brief #69, 2026-12-19).

Two concerns live here, both pure and light (stdlib + the exchange calendar only):

1. The turn-of-month window as functions on the exchange calendar (moved out of ``tom_call`` 2026-12-19 so that module
   stays under ~500 lines; ``tom_call`` re-exports them, so every existing import keeps working and a test still pins
   ``tom_role`` equal to ``scripts.sms_control.tom_role``).
2. ``EventCalendar``: the object ``tom_call.step`` asks for a session's role, the event id and the planned exit. The
   real book uses ``book_calendar()`` (the turn-of-month calendar, unchanged behaviour). A machinery drill hands in a
   different ``EventCalendar`` (``sgt.options.drill``) so a synthetic entry/exit pair can stand in for the real window
   WITHOUT monkeypatching the step path. A test pins that the real book ignores any drill plan.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sgt.intraday.calendar import default_calendar

ET = ZoneInfo("America/New_York")

# These mirror ``tom_call.Spec`` defaults; ``book_calendar`` is built from the live SPEC so the two never drift.
SNAPSHOT_LEAD_MIN = 5
EXP_MIN_DAYS_AFTER_EXIT = 7
EXP_WINDOW_DAYS = 21


# --------------------------------------------------------------------------------------------------------------------
# The turn-of-month window, as pure functions on the exchange calendar (equal to sms_control.tom_role).
# --------------------------------------------------------------------------------------------------------------------

def _valid(y: int, m: int, k: int) -> bool:
    try:
        date(y, m, k)
        return True
    except ValueError:
        return False


def _month_sessions(y: int, m: int, cal: Any) -> list[date]:
    return [date(y, m, k) for k in range(1, 32) if _valid(y, m, k) and cal.is_session(date(y, m, k))]


def tom_role(d: date, cal: Any = None) -> str | None:
    """'entry' on the 2nd-to-last session of a month, 'exit' on the 3rd session (A3 windows). Equal to
    scripts.sms_control.tom_role; a test pins the equality over a year of dates."""
    cal = cal or default_calendar()
    if not cal.is_session(d):
        return None
    sessions = _month_sessions(d.year, d.month, cal)
    if len(sessions) >= 2 and d == sessions[-2]:
        return "entry"
    if len(sessions) >= 3 and d == sessions[2]:
        return "exit"
    return None


def _next_month(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def _prev_month(y: int, m: int) -> tuple[int, int]:
    return (y - 1, 12) if m == 1 else (y, m - 1)


def exit_month_of_entry(d: date) -> str:
    y, m = _next_month(d.year, d.month)
    return f"{y:04d}-{m:02d}"


def event_key(exit_month: str) -> str:
    return f"opt:tom_call:{exit_month}"


def parse_exit_month(event: str) -> tuple[int, int]:
    y, m = event.rsplit(":", 1)[1].split("-")
    return int(y), int(m)


def exit_session_for_month(y: int, m: int, cal: Any) -> date | None:
    s = _month_sessions(y, m, cal)
    return s[2] if len(s) >= 3 else None


def entry_session_for_exit_month(y: int, m: int, cal: Any) -> date | None:
    py, pm = _prev_month(y, m)
    s = _month_sessions(py, pm, cal)
    return s[-2] if len(s) >= 2 else None


def snapshot_window(day: date, cal: Any, lead_min: int = SNAPSHOT_LEAD_MIN) -> tuple[datetime, datetime] | None:
    if not cal.is_session(day):
        return None
    close = cal.bounds(day).rth_close
    return close - timedelta(minutes=lead_min), close


def next_window(today: date, cal: Any = None) -> dict:
    cal = cal or default_calendar()
    d = today
    for _ in range(420):
        if tom_role(d, cal) == "entry":
            ey, em = _next_month(d.year, d.month)
            ex = exit_session_for_month(ey, em, cal)
            return {"entry_session": d.isoformat(), "exit_session": ex.isoformat() if ex else None,
                    "note": "the next turn-of-month entry; exit on the third session of the following month"}
        d += timedelta(days=1)
    return {"entry_session": None, "exit_session": None, "note": "no entry session in the look-ahead window"}


# --------------------------------------------------------------------------------------------------------------------
# EventCalendar: what step() asks for. The real book's is the turn-of-month calendar; a drill hands in its own.
# --------------------------------------------------------------------------------------------------------------------

class EventCalendar:
    """The turn-of-month event calendar used by the real book (kind ``"book"``). Behaviour is exactly the pre-#69
    step path: the exchange calendar for sessions and snapshot windows, A3 roles, and the deterministic
    ``opt:tom_call:<exit YYYY-MM>`` event id. ``kind`` labels the ledger/report; a drill subclass overrides the role
    and exit mapping only (``sgt.options.drill``)."""

    kind = "book"

    def __init__(self, cal: Any = None, *, lead_min: int = SNAPSHOT_LEAD_MIN,
                 exp_min_days_after_exit: int = EXP_MIN_DAYS_AFTER_EXIT, exp_window_days: int = EXP_WINDOW_DAYS) -> None:
        self.cal = cal or default_calendar()
        self.lead_min = lead_min
        self.exp_min_days_after_exit = exp_min_days_after_exit
        self.exp_window_days = exp_window_days

    def is_session(self, day: date) -> bool:
        return self.cal.is_session(day)

    def snapshot_window(self, day: date) -> tuple[datetime, datetime] | None:
        return snapshot_window(day, self.cal, self.lead_min)

    def role(self, day: date) -> str | None:
        return tom_role(day, self.cal)

    def event_for_entry(self, entry_day: date) -> str:
        return event_key(exit_month_of_entry(entry_day))

    def exit_session_for_entry(self, entry_day: date) -> date | None:
        ey, em = _next_month(entry_day.year, entry_day.month)
        return exit_session_for_month(ey, em, self.cal)

    def event_for_exit(self, exit_day: date) -> str:
        """The event whose planned exit is this session: the window's exit month is the month of the exit session."""
        return event_key(f"{exit_day.year:04d}-{exit_day.month:02d}")

    def chain_dates(self, day: date, role: str | None, open_pos: dict | None) -> tuple[date, date]:
        """The (fromDate, toDate) window handed to the chain fetch. Holding a position: the held expiration only.
        An entry day: around the planned exit. Otherwise a safe window around today (never used to act)."""
        if open_pos is not None:
            exp = date.fromisoformat(open_pos["expiration"])
            return exp, exp
        if role == "entry":
            ex = self.exit_session_for_entry(day)
            if ex is not None:
                return ex + timedelta(days=self.exp_min_days_after_exit), ex + timedelta(days=self.exp_window_days)
        return day + timedelta(days=self.exp_min_days_after_exit), day + timedelta(days=self.exp_window_days)

    def next_window(self, today: date) -> dict:
        return next_window(today, self.cal)
