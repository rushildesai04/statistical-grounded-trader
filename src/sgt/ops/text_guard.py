"""Trade texts that are never lost silently (owner 2026-11-18: "all of the trades, not just the ones that actually
make money, but the ones that are losing money too").

Every opened trade has always been texted twice, entry and exit, whatever it made (checked against the audit log for
every session to 2026-11-18). Two ways a text could still vanish without a trace, both closed here:
- the per-day limit of its book was reached: the text was skipped and nothing said so;
- the send failed: one log line, no second try, no record.
Now a text over the limit is recorded (``<event>_dropped``) and the FIRST one of the day sends a one-line notice; a
failed send is tried once more and then recorded (``<event>_failed``, with the refusal's status). The nightly digest
lists both. The limits stay: they are the brake on a runaway loop, set far above any real day.
"""
from __future__ import annotations

import logging
import json
from datetime import date, datetime, timedelta
from typing import Callable

from sgt.fast.fade import ET
from sgt.ops.sms_style import units
from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)
TRIES = 2


def day_start(now: datetime) -> datetime:
    return datetime.combine(now.astimezone(ET).date(), datetime.min.time(), tzinfo=ET)


def send_capped(db: OpsStore, send: Callable[[str], None], event: str, cap: int, text: str, label: str,
                now: datetime | None = None) -> str:
    """Send one text under ``event``'s daily limit. Returns "sent", "dropped" (over the limit) or "failed"."""
    since = day_start(now or utcnow())
    if db.count_events(event, since) >= cap:
        first = db.count_events(f"{event}_dropped", since) == 0
        db.audit(f"{event}_dropped", n=len(text))
        log.error("%s text over the daily limit of %d: not sent", label, cap)
        if first:
            try:
                send(f"[SGT] Text limit reached for {label} today ({cap}). Further {label} texts are not sent today; "
                     "every trade is still on the site and in tonight's summary.")
            except Exception as exc:  # noqa: BLE001 - the notice is best effort; the drop is already recorded
                log.error("%s limit notice failed: %s", label, type(exc).__name__)
        return "dropped"
    why, status, done = "unknown", None, 0
    for _ in range(TRIES):
        try:
            send(text)
        except Exception as exc:  # noqa: BLE001 - tried again once, then recorded; a text never stops a book
            why = type(exc).__name__
            status = getattr(exc, "status", None)        # 2026-12-01: the refusal's status (four texts failed with
            done = getattr(exc, "sent", 0)               # only "RuntimeError" on record), and parts already out
            status = status if isinstance(status, int) else None
            done = done if isinstance(done, int) else 0
            if done:                                     # a second try would text the delivered part twice
                break
            continue
        db.audit(event, n=len(text))
        return "sent"
    db.audit(f"{event}_failed", n=len(text), units=units(text), why=why, status=status, parts_sent=done)
    log.error("%s text failed: %s (status %s, %d parts out)", label, why, status, done)
    return "failed"


def missed_line(db: OpsStore, day: date) -> str | None:
    """Digest line: texts that were not delivered that ET day (None when every text went out)."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=ET)
    end = start.replace(hour=23, minute=59, second=59)
    with db.tx() as c:
        rows = c.execute("SELECT event, COUNT(*) FROM audit WHERE at>=? AND at<=? AND (event LIKE '%\\_dropped' ESCAPE '\\' "
                         "OR event LIKE '%\\_failed' ESCAPE '\\') GROUP BY event ORDER BY event",
                         (iso(start), iso(end))).fetchall()
    if not rows:
        return None
    bits = [f"{n} {e.rsplit('_', 1)[0].replace('_', ' ')} ({'over the daily limit' if e.endswith('_dropped') else 'send failed'})"
            for e, n in rows]
    return "texts NOT delivered today: " + ", ".join(bits) + "; the trades themselves are on the site"


# 2026-12-08 (owner: "verify that message-generation failures are visible and uncommon"): a short text that could not
# be built is replaced by a stand-in (``sgt.fast.brief.safe``, ``sgt.ops.day_brief``). Until now only the job log said
# so. Each one is recorded here and the nightly report names them, so a fault in the wording cannot go on unseen.
FALLBACK = "text_fallback"


def fallback_note(db: OpsStore) -> Callable[[str, BaseException], None]:
    """The ``note`` for ``brief.safe``: records which text fell back and the fault's type. Never the fault's message
    (it can carry data), never a secret."""
    def note(what: str, exc: BaseException) -> None:
        db.audit(FALLBACK, what=str(what)[:80], error=type(exc).__name__)
    return note


def fallback_line(db: OpsStore, now: datetime) -> str | None:
    """Report line: the texts of the last 24 hours whose usual wording could not be built (None when there are none)."""
    with db.read() as c:
        rows = c.execute("SELECT detail FROM audit WHERE event=? AND at>=? ORDER BY id LIMIT 50",
                         (FALLBACK, iso(now - timedelta(hours=24)))).fetchall()
    if not rows:
        return None
    names = []
    for r in rows:
        try:
            d = json.loads(r["detail"])
            names.append(f"{d.get('what')} ({d.get('error')})" if isinstance(d, dict) else "unreadable record")
        except (TypeError, ValueError):
            names.append("unreadable record")
    shown = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    return (f"short texts FAILED to build (24h): {len(names)}: {shown}. A stand-in text went out each time; the fault "
            "is in the job log and needs a fix")
