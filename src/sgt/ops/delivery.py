"""What the carrier did with the texts we sent (owner 2026-12-08: "verify actual delivery"; "never suppress a
material failure notification").

Until this date the system knew only whether Twilio ACCEPTED a text (``Sms.send`` raises otherwise). A text Twilio
accepted and the carrier then refused was lost without a trace: on 2026-12-07 part 7 of the 8-part nightly report was
never delivered (Twilio status ``undelivered``, error 30007, carrier filtering) and nothing said so.

``line`` reads Twilio's own message list once (``Sms.statuses``) and names every outbound text whose final status is
``undelivered`` or ``failed`` since a given time. It goes on the nightly report's "needs you" block and on the
midnight text. A list that cannot be read is said too, never read as "all delivered"; so is a text that is SETTLE old
and still has no final status (Twilio handed it over and no receipt came back: whether it arrived is not known), and a
list so long that it was cut.

External bytes: only whole, well-typed rows are used; the list is bounded; nothing from it is run, and a body is
quoted as a short plain excerpt with any link removed. No phone number and no message id is read or kept.
"""
from __future__ import annotations

import email.utils
import re
from datetime import datetime, timedelta, timezone
from typing import Callable

from sgt.fast.fade_rule import ET
from sgt.ops.sms_style import plain

BAD = ("undelivered", "failed")
DONE = ("delivered", "read")         # the carrier confirmed it
SETTLE = timedelta(minutes=30)       # a text this old with neither verdict is named as unconfirmed (wording only)
ROWS_MAX = 400                       # rows of the list that are looked at
SHOWN = 4                            # undelivered texts named on the line
EXCERPT = 34                         # characters of a body quoted
_LINK = re.compile(r"\S*(?://|www\.)\S*")
UNREADABLE = "text delivery status could not be read: undelivered texts, if any, are not known"


def _sent_at(m: dict) -> datetime | None:
    for key in ("date_sent", "date_created"):
        v = m.get(key)
        if isinstance(v, str) and v:
            try:
                at = email.utils.parsedate_to_datetime(v)
            except (TypeError, ValueError):
                continue
            if at.tzinfo is not None:
                return at
    return None


def _outbound(rows: list, since: datetime):
    """(sent at, row) of every whole outbound row since ``since`` among the first ROWS_MAX."""
    for m in rows[:ROWS_MAX]:
        if not isinstance(m, dict) or not str(m.get("direction", "")).startswith("outbound"):
            continue
        at = _sent_at(m)
        if at is not None and at >= since:
            yield at, m


def _named(at: datetime, m: dict) -> dict:
    code = m.get("error_code")
    body = _LINK.sub("", plain(str(m.get("body") or ""))).replace("\n", " ").strip()
    return {"at": at, "status": plain(str(m.get("status")))[:20],
            "code": code if isinstance(code, int) and not isinstance(code, bool) else None, "words": body[:EXCERPT]}


def undelivered(rows, since: datetime) -> tuple[list[dict], int] | None:
    """(outbound texts since ``since`` whose status is in BAD, how many outbound texts were looked at); None when
    ``rows`` is not a list (the read failed)."""
    if not isinstance(rows, list):
        return None
    sent = list(_outbound(rows, since))
    return sorted((_named(at, m) for at, m in sent if m.get("status") in BAD), key=lambda b: b["at"]), len(sent)


def unconfirmed(rows, since: datetime, now: datetime) -> list[dict]:
    """Outbound texts since ``since`` that are SETTLE or more old and have neither verdict (not DONE, not BAD): no
    receipt came back from the carrier, so whether they arrived is not known. A younger text is still in flight."""
    if not isinstance(rows, list):
        return []
    return sorted((_named(at, m) for at, m in _outbound(rows, since)
                   if m.get("status") not in DONE + BAD and now - at >= SETTLE), key=lambda b: b["at"])


def _list(found: list[dict], note: Callable[[dict], str]) -> str:
    bits = [f"{b['at'].astimezone(ET):%a %H:%M} \"{b['words']}…\"" + note(b) for b in found[:SHOWN]]
    return "; ".join(bits) + (f" and {len(found) - SHOWN} more" if len(found) > SHOWN else "")


def line(statuses: Callable[[datetime], object], since: datetime, now: datetime | None = None) -> str | None:
    """The report line, or None when the carrier confirmed every text since ``since`` that is old enough to judge (or
    none was sent). ``statuses``: ``Sms.statuses``. Never raises: a read that fails is itself the line."""
    now = now or datetime.now(timezone.utc)
    try:
        rows = statuses(since)
        got = undelivered(rows, since)
        wait = unconfirmed(rows, since, now)
        cut = isinstance(rows, list) and len(rows) >= ROWS_MAX
    except Exception:  # noqa: BLE001 - said on the line; a status read never stops a report
        got = None
    if got is None:
        return UNREADABLE
    bad, seen = got
    when = f"{since.astimezone(ET):%a %H:%M} ET"
    out = []
    if bad:
        # 2026-12-08 (first real nightly text): the count comes first and ends a sentence, so the short text can cut
        # the line there and still say how many and since when (it had cut it mid-quote)
        out.append(f"texts NOT delivered by the carrier: {len(bad)} of {seen} sent since {when}. Which: "
                   + _list(bad, lambda b: f" (carrier error {b['code']})" if b["code"] else "")
                   + ". The trades and the latest full report are on the site")
    if wait:
        out.append(f"texts with NO delivery receipt from the carrier: {len(wait)} of {seen} sent since {when}; whether "
                   "they arrived is not known. Which: " + _list(wait, lambda b: f" (status {b['status']})"))
    if cut:
        out.append(f"the text status list was cut at {ROWS_MAX} messages: older texts since {when} were not checked")
    return ". ".join(out) or None
