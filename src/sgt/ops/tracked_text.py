"""A text that must reach the owner once: queued under a key, sent by the every-minute job, its receipt followed.

Owner 2026-12-15 (first-25 short review): "Persist notification state to prevent duplicate messages after restarts.
Track delivery through the existing receipt mechanism and use bounded retries."

Every other text is sent where it is built: when that job dies, the text is lost or (run again) sent twice. A text
queued here has its state in the ``flags`` table, one key per text, so that

- a key is queued ONCE, ever: a second ``queue`` of the same key changes nothing;
- "sending" is written, in one write transaction, BEFORE the request leaves: two jobs can never both send it, and a
  job that dies between the request and its record does not send again. The next step looks the text up in the
  carrier's own message list (``Sms.statuses``, the receipt mechanism of ``sgt.ops.delivery``) and continues from what
  the list shows;
- it is sent again only when the carrier's gateway refused it, when it is not in the carrier's list LOST_AFTER after
  the attempt began, or when the carrier's final verdict is "undelivered" / "failed": at most MAX_TRIES attempts,
  RETRY_GAP apart. A text with NO verdict is never sent again (it may have arrived): it is followed for GIVE_UP and
  then closed as "no receipt", which the nightly report says.

What is kept: the text with the site's link as a mark (``LINK_MARK``; the secret link is put in at the send and is
never stored), the attempts, the times, the carrier's last status word and error number. No phone number and no
message id is read or kept: a text is found in the list by its own words (all of them up to the link) and the time
of its attempt.
The carrier's list is external data: only whole, well-typed rows are used (``delivery._outbound``).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Callable

from sgt.ops import delivery
from sgt.ops.sms import BODY_UNITS, SmsError
from sgt.ops.sms_style import units
from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)

FLAG = "tracked_text:"                   # + key: the JSON state of one text
OPEN = "tracked_text_open"               # JSON list of the keys not closed yet: the one read of an idle minute
LINK_MARK = "{report}"                   # where the site's report link goes; filled at the send, never stored
NO_LINK = "the site's report page"       # what stands there when the link is not configured
MAX_TRIES = 3
RETRY_GAP = timedelta(minutes=5)
RECHECK = timedelta(minutes=2)           # between two reads of the carrier's list while a verdict is awaited
SLOW_RECHECK = timedelta(minutes=30)     # ... once the text is delivery.SETTLE old (the list is read 2 times an hour)
LOST_AFTER = timedelta(minutes=10)       # an attempt the carrier's list does not hold this long after it began: not sent
GIVE_UP = timedelta(hours=24)            # no verdict for this long: closed as "no receipt", never sent again
SLACK = timedelta(seconds=5)             # the list's times are whole seconds
TEXT_MAX = 1500
KEYS_MAX = 50                            # open keys at most (bounded work in the every-minute job)
QUEUED, SENDING, SENT, RETRY = "queued", "sending", "sent", "retry"
DELIVERED, FAILED, NO_RECEIPT = "delivered", "failed", "no_receipt"
CLOSED = (DELIVERED, FAILED, NO_RECEIPT)


def fill(text: str) -> str:
    """``text`` as it is sent: the mark replaced by the site's report link (never stored, never logged)."""
    if LINK_MARK not in text:
        return text
    from sgt.ops import chartserver

    link = chartserver.link()
    return text.replace(LINK_MARK, f"{link}report" if link else NO_LINK)


def _read(c, key: str) -> dict | None:
    r = c.execute("SELECT value FROM flags WHERE key=?", (FLAG + key,)).fetchone()
    try:
        st = json.loads(r["value"]) if r and r["value"] else None
    except ValueError:
        return None
    return st if isinstance(st, dict) and isinstance(st.get("text"), str) and isinstance(st.get("phase"), str) else None


def _put(c, key: str, value: str) -> None:
    c.execute("INSERT INTO flags(key, value, updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE "
              "SET value=excluded.value, updated_at=excluded.updated_at", (key, value, utcnow().isoformat()))


def _keys(c) -> list[str]:
    r = c.execute("SELECT value FROM flags WHERE key=?", (OPEN,)).fetchone()
    try:
        ks = json.loads(r["value"]) if r and r["value"] else []
    except ValueError:
        ks = []
    return [k for k in ks if isinstance(k, str)][:KEYS_MAX] if isinstance(ks, list) else []


def load(db: OpsStore, key: str) -> dict | None:
    with db.read() as c:
        return _read(c, key)


def open_keys(db: OpsStore) -> list[str]:
    with db.read() as c:
        return _keys(c)


def queue(db: OpsStore, key: str, text: str, now: datetime | None = None) -> bool:
    """Queue ``text`` under ``key`` unless that key was ever queued. True when it was queued now. The text must fit
    one message (a tracked text has one receipt); ValueError otherwise, and when too many are open."""
    now = now or utcnow()
    if not text.strip() or len(text) > TEXT_MAX or units(fill(text)) > BODY_UNITS:
        raise ValueError("a tracked text must be one message")
    with db.tx() as c:
        if c.execute("SELECT 1 FROM flags WHERE key=?", (FLAG + key,)).fetchone() is not None:
            return False                             # queued before, whatever became of it: never a second time
        ks = _keys(c)
        if len(ks) >= KEYS_MAX:
            raise ValueError("too many tracked texts are open")
        _put(c, FLAG + key, json.dumps({"key": key, "text": text, "phase": QUEUED, "attempts": 0, "queued_at": iso(now)}))
        _put(c, OPEN, json.dumps(ks + [key]))
    db.audit("tracked_text", key=key, phase=QUEUED)
    return True


def _save(db: OpsStore, st: dict, **new) -> str:
    """Store ``st`` with ``new``; a closed text leaves the open list. Returns the phase."""
    st.update(new)
    with db.tx() as c:
        _put(c, FLAG + st["key"], json.dumps(st, default=str))
        if st["phase"] in CLOSED:
            _put(c, OPEN, json.dumps([k for k in _keys(c) if k != st["key"]]))
    db.audit("tracked_text", key=st["key"], phase=st["phase"], attempts=st.get("attempts"), status=st.get("status"),
             error_code=st.get("error_code"), note=st.get("note"))
    return st["phase"]


def _quiet(db: OpsStore, st: dict, **new) -> None:
    """Store a wait that changed nothing worth a line of the audit (the next time the carrier's list is read)."""
    st.update(new)
    with db.tx() as c:
        _put(c, FLAG + st["key"], json.dumps(st, default=str))


def _claim(db: OpsStore, key: str, phase: str, now: datetime) -> dict | None:
    """Move ``key`` from ``phase`` to "sending" in one write transaction. None when another job got there first."""
    with db.tx() as c:
        st = _read(c, key)
        if st is None or st["phase"] != phase:
            return None
        st.update(phase=SENDING, attempts=int(st.get("attempts") or 0) + 1, sending_at=iso(now),
                  next_at=iso(now + RECHECK), status=None, error_code=None, note=None)
        _put(c, FLAG + key, json.dumps(st))
    return st


def _t(v: object) -> datetime | None:
    try:
        at = datetime.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None
    return at if at is not None and at.tzinfo is not None else None


def _again(db: OpsStore, st: dict, now: datetime, why: str) -> str:
    """This attempt did not reach the owner: another one after RETRY_GAP, or closed as failed at MAX_TRIES."""
    if int(st.get("attempts") or 0) >= MAX_TRIES:
        return _save(db, st, phase=FAILED, closed_at=iso(now), note=why, next_at=None)
    return _save(db, st, phase=RETRY, note=why, next_at=iso(now + RETRY_GAP))


def _found(rows: object, text: str, since: datetime) -> dict | None:
    """The newest outbound row since ``since`` whose body holds ``text``'s words up to the link mark (the row of
    this attempt). Review 2026-12-15: the first 60 characters used to decide, which two correction texts share."""
    if not isinstance(rows, list):
        return None
    head = text.split(LINK_MARK)[0].strip()
    hits = [(at, m) for at, m in delivery.outbound(rows, since) if head in str(m.get("body") or "")]
    return max(hits, key=lambda h: h[0])[1] if hits else None


def _advance(db: OpsStore, sms, key: str, now: datetime, fill: Callable[[str], str]) -> str | None:
    st = load(db, key)
    if st is None or st["phase"] in CLOSED:          # an unreadable or closed state must not stay in the open list
        if st is None:
            log.error("tracked text %s has no readable state: taken off the open list, not sent", key)
        with db.tx() as c:
            _put(c, OPEN, json.dumps([k for k in _keys(c) if k != key]))
        return None
    due = _t(st.get("next_at"))
    if due is not None and now < due:
        return None
    if st["phase"] in (QUEUED, RETRY):
        st = _claim(db, key, st["phase"], now)
        if st is None:
            return None
        try:
            sms.send(fill(st["text"]))
        except SmsError as exc:
            if 400 <= exc.status < 500:              # the gateway refused the request: nothing went out
                return _again(db, st, now, f"refused by the gateway (HTTP {exc.status})")
            return _save(db, st, note=f"gateway answered HTTP {exc.status}: looked up in its list")
        except Exception as exc:  # noqa: BLE001 - whether it went out is not known: the carrier's list decides
            log.error("tracked text %s: send raised %s; its list is read next", key, type(exc).__name__)
            return _save(db, st, note=f"{type(exc).__name__} at the send: looked up in the carrier's list")
        return _save(db, st, phase=SENT, sent_at=iso(now), next_at=iso(now + RECHECK))
    began = _t(st.get("sending_at")) or now
    rows = sms.statuses(began - SLACK)
    m = _found(rows, st["text"], began - SLACK)
    moved = False
    if st["phase"] == SENDING:                       # a send whose outcome was never recorded
        if m is None:
            if isinstance(rows, list) and now - began >= LOST_AFTER:
                return _again(db, st, now, "not in the carrier's list: this attempt was not sent")
            if now - began >= GIVE_UP:
                return _save(db, st, phase=NO_RECEIPT, closed_at=iso(now), next_at=None,
                             note="the carrier's list could not be read: whether it was sent is not known")
            _quiet(db, st, next_at=iso(now + RECHECK))
            return None
        st.update(phase=SENT, sent_at=st.get("sending_at"))
        moved = True
    status = str(m.get("status"))[:20] if m is not None else None
    code = m.get("error_code") if m is not None else None
    code = code if isinstance(code, int) and not isinstance(code, bool) else None
    sent = _t(st.get("sent_at")) or began
    if status in delivery.DONE:
        return _save(db, st, phase=DELIVERED, status=status, error_code=None, closed_at=iso(now), next_at=None)
    if status in delivery.BAD:
        st.update(status=status, error_code=code)
        return _again(db, st, now, f"carrier verdict {status}" + (f" (error {code})" if code else ""))
    if now - sent >= GIVE_UP:
        return _save(db, st, phase=NO_RECEIPT, status=status, closed_at=iso(now), next_at=None,
                     note="no delivery receipt from the carrier: whether it arrived is not known")
    moved = moved or st.get("status") != status
    new = {"status": status, "next_at": iso(now + (RECHECK if now - sent < delivery.SETTLE else SLOW_RECHECK))}
    if moved:
        return _save(db, st, **new)
    _quiet(db, st, **new)                            # the same wait as a minute ago: stored, not audited again
    return None


def step(db: OpsStore, sms, now: datetime | None = None, fill: Callable[[str], str] = fill) -> list[tuple[str, str]]:
    """One step for every open text (the every-minute job): send what is due, read receipts that are due. Never
    raises: a text that cannot be advanced is logged and tried at the next step. Returns (key, new phase) of each
    change. With nothing open this is one read of one flag."""
    try:
        keys = open_keys(db)
    except Exception:  # noqa: BLE001 - the job this runs in has its own work
        log.exception("tracked texts: the open list could not be read")
        return []
    now, out = now or utcnow(), []
    for key in keys:
        try:
            phase = _advance(db, sms, key, now, fill)
        except Exception:  # noqa: BLE001 - one text never stops the others or the job
            log.exception("tracked text %s could not be advanced", key)
            continue
        if phase:
            out.append((key, phase))
    return out


def said(st: dict | None) -> str:
    """Where one text stands, in plain words (the nightly report and the report page)."""
    if st is None:
        return "not queued"
    n, ph = int(st.get("attempts") or 0), st.get("phase")
    tries = f"{n} attempt{'' if n == 1 else 's'}"
    if ph == DELIVERED:
        return f"delivered (carrier receipt; {tries})"
    if ph == FAILED:
        return f"NOT delivered after {tries}: {st.get('note') or 'no reason on record'}"
    if ph == NO_RECEIPT:
        return f"sent, no delivery receipt after {GIVE_UP.total_seconds() / 3600:.0f} h ({tries}): whether it arrived is not known"
    if ph == SENT:
        return f"sent, receipt awaited (carrier status {st.get('status') or 'not read yet'}; {tries})"
    if ph == RETRY:
        return f"attempt {n} of {MAX_TRIES} did not arrive ({st.get('note')}): the next one is due"
    return "queued: sent by the every-minute job" if ph == QUEUED else f"being sent ({tries})"
