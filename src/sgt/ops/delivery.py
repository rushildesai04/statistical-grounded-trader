"""What the carrier did with the texts we sent (owner 2026-12-08: "verify actual delivery"; "never suppress a
material failure notification").

Until this date the system knew only whether Twilio ACCEPTED a text (``Sms.send`` raises otherwise). A text Twilio
accepted and the carrier then refused was lost without a trace: on 2026-12-07 part 7 of the 8-part nightly report was
never delivered (Twilio status ``undelivered``, error 30007, carrier filtering) and nothing said so.

``line`` reads Twilio's own message list once (``Sms.statuses``) and names every outbound text whose final status is
``undelivered`` or ``failed`` since a given time. It goes on the nightly report's "needs you" block and on the
midnight text. A list that cannot be read is said too, never read as "all delivered".

External bytes: only whole, well-typed rows are used; the list is bounded; nothing from it is run, and a body is
quoted as a short plain excerpt with any link removed. No phone number and no message id is read or kept.
"""
from __future__ import annotations

import email.utils
import re
from datetime import datetime
from typing import Callable

from sgt.fast.fade_rule import ET
from sgt.ops.sms_style import plain

BAD = ("undelivered", "failed")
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


def undelivered(rows, since: datetime) -> tuple[list[dict], int] | None:
    """(outbound texts since ``since`` whose status is in BAD, how many outbound texts were looked at); None when
    ``rows`` is not a list (the read failed)."""
    if not isinstance(rows, list):
        return None
    bad, seen = [], 0
    for m in rows[:ROWS_MAX]:
        if not isinstance(m, dict) or not str(m.get("direction", "")).startswith("outbound"):
            continue
        at = _sent_at(m)
        if at is None or at < since:
            continue
        seen += 1
        if m.get("status") in BAD:
            code = m.get("error_code")
            body = _LINK.sub("", plain(str(m.get("body") or ""))).replace("\n", " ").strip()
            bad.append({"at": at, "status": str(m["status"]),
                        "code": code if isinstance(code, int) and not isinstance(code, bool) else None,
                        "words": body[:EXCERPT]})
    return sorted(bad, key=lambda b: b["at"]), seen


def line(statuses: Callable[[datetime], object], since: datetime) -> str | None:
    """The report line, or None when every text since ``since`` was delivered (or none was sent). ``statuses``:
    ``Sms.statuses``. Never raises: a read that fails is itself the line."""
    try:
        got = undelivered(statuses(since), since)
    except Exception:  # noqa: BLE001 - said on the line; a status read never stops a report
        got = None
    if got is None:
        return UNREADABLE
    bad, seen = got
    if not bad:
        return None
    bits = [f"{b['at'].astimezone(ET):%a %H:%M} \"{b['words']}…\"" + (f" (carrier error {b['code']})" if b["code"] else "")
            for b in bad[:SHOWN]]
    more = f" and {len(bad) - SHOWN} more" if len(bad) > SHOWN else ""
    return (f"texts NOT delivered by the carrier since {since.astimezone(ET):%a %H:%M} ET: {len(bad)} of {seen} sent: "
            + "; ".join(bits) + more + ". Their content is on the site's report page")
