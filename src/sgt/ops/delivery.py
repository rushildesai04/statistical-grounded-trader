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


outbound = _outbound                 # 2026-12-15: ``sgt.ops.tracked_text`` finds one text's row among the same rows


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


def later_delivered(rows, after: datetime) -> int:
    """How many outbound texts sent AFTER ``after`` the carrier confirmed (status in DONE)."""
    if not isinstance(rows, list):
        return 0
    return sum(1 for at, m in _outbound(rows, after) if at > after and m.get("status") in DONE)


# Owner 2026-12-09: "Keep the old carrier failure visible in the report until resolved, but do not repeatedly present
# it as a new failure." A failure is RESOLVED when a text sent after it was confirmed delivered: the carrier is
# delivering again. Until that is seen it is carried from night to night (``OPEN_FLAG``) and said as what it is, an
# earlier failure with the night it was first reported; the night it is seen resolved says so once, and it is gone.
OPEN_FLAG = "delivery_open"             # {"first": "Tue 12-08", "which": words} of a failure not yet seen resolved
CLOSED = "Texts sent after that were delivered"        # sgt.ops.needs reads these three (pinned by a test)
BAD_HEAD = "texts NOT delivered by the carrier"
OLD_HEAD = "carrier failure first reported"


def load_open(db) -> dict | None:
    """The carried failure, or None (also when the flag cannot be read: then nothing is carried, and a failure still
    inside tonight's window is reported from the carrier's list as usual)."""
    import json

    try:
        d = json.loads(db.flag(OPEN_FLAG) or "null")
    except ValueError:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("first"), str) and isinstance(d.get("which"), str) else None


def store_open(db, state: dict | None) -> None:
    import json

    db.set_flag(OPEN_FLAG, json.dumps(state) if state else "")


def report(statuses: Callable[[datetime], object], since: datetime, now: datetime | None = None,
           carried: dict | None = None) -> tuple[str | None, dict | None]:
    """(the report line or None, the failure to carry to the next night or None). ``carried``: ``load_open``.
    Never raises: a read that fails is itself the line, and whatever was carried stays carried."""
    now = now or datetime.now(timezone.utc)
    try:
        rows = statuses(since)
        got = undelivered(rows, since)
        wait = unconfirmed(rows, since, now)
        cut = isinstance(rows, list) and len(rows) >= ROWS_MAX
    except Exception:  # noqa: BLE001 - said on the line; a status read never stops a report
        got = None
    old = (f"{OLD_HEAD} {carried['first'][:12]} ({plain(carried['which'])[:120]})" if carried else "")
    if got is None:                 # the unreadable list leads: it is tonight's failure; the earlier one follows it
        return (f"{UNREADABLE}. Earlier: {old}: not yet shown resolved" if old else UNREADABLE), carried
    bad, seen = got
    when = f"{since.astimezone(ET):%a %H:%M} ET"
    out, keep, earlier = [], None, None
    if bad:
        which = _list(bad, lambda b: f" (carrier error {b['code']})" if b["code"] else "")
        closed = later_delivered(rows, bad[-1]["at"]) > 0
        # 2026-12-08 (first real nightly text): the count comes first and ends a sentence
        out.append(f"{BAD_HEAD}: {len(bad)} of {seen} sent since {when}. Which: {which}. "
                   + (f"{CLOSED}, so this is closed" if closed else "No later text is confirmed delivered yet")
                   + ". The trades and the latest full report are on the site")
        if not closed:
            keep = {"first": (carried or {}).get("first") or f"{now.astimezone(ET):%a %m-%d}", "which": which[:160]}
    elif carried:
        if later_delivered(rows, since) > 0 and not wait:
            earlier = f"{old}: resolved, the texts sent since {when} were delivered"
        else:
            earlier = f"{old}: not yet shown resolved, no later text is confirmed delivered"
            keep = carried
    if wait:
        out.append(f"texts with NO delivery receipt from the carrier: {len(wait)} of {seen} sent since {when}; whether "
                   "they arrived is not known. Which: " + _list(wait, lambda b: f" (status {b['status']})"))
    if cut:
        out.append(f"the text status list was cut at {ROWS_MAX} messages: older texts since {when} were not checked")
    if earlier:                     # alone it is a notice of its own; beside tonight's findings it follows them
        out.append(f"Earlier: {earlier}" if out else earlier)
    return ". ".join(out) or None, keep


def line(statuses: Callable[[datetime], object], since: datetime, now: datetime | None = None) -> str | None:
    """The report line alone (the midnight text: was tonight's report delivered?), or None when the carrier confirmed
    every text since ``since`` that is old enough to judge (or none was sent). Never raises."""
    return report(statuses, since, now)[0]
