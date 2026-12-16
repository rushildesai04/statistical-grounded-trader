"""A text that must reach the owner once: queued under a key, sent by the every-minute job, its receipt followed.

Owner 2026-12-15 (first-25 short review): "Persist notification state to prevent duplicate messages after restarts.
Track delivery through the existing receipt mechanism and use bounded retries."
Owner 2026-12-16: ""not listed after 10 minutes" is not a confirmed failure. ... preserve an unknown state, continue
reconciliation, and report unresolved delivery without blindly resending. Retry only when evidence establishes that
the earlier attempt cannot still deliver."

Every other text is sent where it is built: when that job dies, the text is lost or (run again) sent twice. A text
queued here has its state in the ``flags`` table, one key per text, so that

- a key is queued ONCE, ever: a second ``queue`` of the same key changes nothing;
- "sending" is written, in one write transaction, BEFORE the request leaves: two jobs can never both send it, and a
  job that dies between the request and its record does not send again;
- the carrier's answer to the request holds its own id of the message it created. That id is kept and the message
  is looked up BY IT (``Sms.fetch``): one exact record, whatever a list shows and when;
- a request that got no answer (a timeout, a broken connection, a 5xx, a job that died) is UNKNOWN: a message may
  or may not exist. The carrier documents no idempotency key for creating a message (Message resource and "Requests
  to Twilio", read 2026-12-16), so the request cannot be repeated safely. It is reconciled against the carrier's
  list of messages to the owner (``Sms.listed``; found by its own words: the id is taken from that row) and is
  reported as unknown for as long as it is.

A text is sent AGAIN only on evidence that the attempt before cannot deliver any more, at most MAX_TRIES attempts:

1. the gateway refused the request (HTTP 4xx): no message was created;
2. the carrier's final verdict on the message is "failed" or "undelivered";
3. for an UNKNOWN attempt: every request carries the carrier's ``ValidityPeriod`` (VALIDITY; documented: "If a
   queued Message exceeds the validity_period, the Message is not sent"), and ABSENT_MARGIN after that limit the
   carrier's WHOLE list (no further page) of messages to the owner still holds no message with these words. A
   message that existed would by then have been sent (and be listed) or have expired unsent.

Anything else is never sent again: an accepted message with no verdict is followed for GIVE_UP and closed as "no
receipt"; an UNKNOWN attempt whose list stays unreadable or is not whole is closed as "unresolved". Both are said
in the nightly report (``sgt.ops.followups``).

The trade-off that remains (delivery against duplication), stated once:
- duplication: rule 3 rests on the carrier's list being complete ABSENT_MARGIN after the limit. The carrier does not
  document how soon a created message is listed; if one appeared later than that, the owner would get the text
  twice. Rules 1 and 2 cannot duplicate.
- delivery: a text closed as "unresolved" or "no receipt" may never have arrived, and is not sent again. A short
  VALIDITY also means a message the carrier could not send within it is dropped there (it then reads "failed", and
  rule 2 sends it again).
A second copy of one text was judged the smaller harm than a result that never arrives, but only behind evidence;
without evidence the text stays unknown and is reported.

What is kept: the text with the site's link as a mark (``LINK_MARK``; the secret link is put in at the send and is
never stored), the attempts, the times, the carrier's last status word and error number, and the carrier's id of
the message (an identifier, not a secret: it opens nothing without the account's key; it is not written to the
audit). No phone number is read or kept.
The carrier's answers are external data: only whole, well-typed rows are used (``delivery._outbound``).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Callable

from sgt.ops import delivery
from sgt.ops.sms import BODY_UNITS, MESSAGE_ID, SmsError
from sgt.ops.sms_style import units
from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)

FLAG = "tracked_text:"                   # + key: the JSON state of one text
OPEN = "tracked_text_open"               # JSON list of the keys not closed yet: the one read of an idle minute
LINK_MARK = "{report}"                   # where the site's report link goes; filled at the send, never stored
NO_LINK = "the site's report page"       # what stands there when the link is not configured
MAX_TRIES = 3
RETRY_GAP = timedelta(minutes=5)
RECHECK = timedelta(minutes=2)           # between two reads of the carrier's record while a verdict is awaited
SLOW_RECHECK = timedelta(minutes=30)     # ... once the text is delivery.SETTLE old (the record is read 2 times an hour)
VALIDITY = timedelta(minutes=15)         # every request's ValidityPeriod: the carrier does not send it after this
ABSENT_MARGIN = timedelta(minutes=30)    # an UNKNOWN attempt absent from the carrier's whole list this long after
#                                          VALIDITY ended cannot deliver any more (module text, rule 3)
GIVE_UP = timedelta(hours=24)            # no verdict / still unknown for this long: closed, never sent again
SLACK = timedelta(seconds=5)             # the list's times are whole seconds
TEXT_MAX = 1500
KEYS_MAX = 50                            # open keys at most (bounded work in the every-minute job)
STATES_MAX = 200                         # states read for the nightly report
QUEUED, SENDING, SENT, RETRY, UNKNOWN = "queued", "sending", "sent", "retry", "unknown"
DELIVERED, FAILED, NO_RECEIPT, UNRESOLVED = "delivered", "failed", "no_receipt", "unresolved"
CLOSED = (DELIVERED, FAILED, NO_RECEIPT, UNRESOLVED)
NOT_CONFIRMED = (UNKNOWN, FAILED, NO_RECEIPT, UNRESOLVED)   # what the nightly report names
# LOST_AFTER (10 minutes not in the list = "not sent", sent again) was removed 2026-12-16 on the owner's word: absence
# from a list is not a failure. Old copy of this module: .archive/tracked_text-BAK.py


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
                  next_at=iso(now + RECHECK), status=None, error_code=None, note=None, message_id=None,
                  validity_s=int(VALIDITY.total_seconds()))
        _put(c, FLAG + key, json.dumps(st))
    return st


def _t(v: object) -> datetime | None:
    try:
        at = datetime.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None
    return at if at is not None and at.tzinfo is not None else None


def _again(db: OpsStore, st: dict, now: datetime, why: str) -> str:
    """This attempt cannot deliver (``why`` is the evidence): another one after RETRY_GAP, or closed as failed at
    MAX_TRIES."""
    if int(st.get("attempts") or 0) >= MAX_TRIES:
        return _save(db, st, phase=FAILED, closed_at=iso(now), note=why, next_at=None)
    return _save(db, st, phase=RETRY, note=why, next_at=iso(now + RETRY_GAP))


def _found(rows: object, text: str, since: datetime) -> dict | None:
    """The newest outbound row since ``since`` whose body holds ``text``'s words up to the link mark (the row of
    this attempt). Review 2026-12-15: the first 60 characters used to decide, which two correction texts share."""
    if not isinstance(rows, list):
        return None
    head = text.split(LINK_MARK)[0].strip()
    if not head:                                     # review 2026-12-16: no words of its own = every row would match
        return None
    hits = [(at, m) for at, m in delivery.outbound(rows, since) if head in str(m.get("body") or "")]
    return max(hits, key=lambda h: h[0])[1] if hits else None


def _send(db: OpsStore, sms, key: str, phase: str, now: datetime, fill: Callable[[str], str]) -> str | None:
    st = _claim(db, key, phase, now)
    if st is None:
        return None
    try:
        got = sms.send_one(fill(st["text"]), st["validity_s"])
    except SmsError as exc:
        if 400 <= exc.status < 500:                  # the gateway refused the request: no message was created
            return _again(db, st, now, f"refused by the gateway (HTTP {exc.status}): no message was created")
        return _save(db, st, phase=UNKNOWN,
                     note=f"the gateway answered HTTP {exc.status}: whether a message was created is not known")
    except Exception as exc:  # noqa: BLE001 - no answer came back: a message may exist; never sent again on a guess
        log.error("tracked text %s: send raised %s; kept as unknown and reconciled", key, type(exc).__name__)
        return _save(db, st, phase=UNKNOWN,
                     note=f"no answer from the gateway ({type(exc).__name__}): whether a message was created is not known")
    got = got if isinstance(got, dict) else {}
    mid, status = got.get("id"), got.get("status")
    return _save(db, st, phase=SENT, sent_at=iso(now), message_id=mid if isinstance(mid, str) else None,
                 status=status[:20] if isinstance(status, str) else None, next_at=iso(now + RECHECK))


def _record(sms, st: dict, began: datetime) -> tuple[str, dict | None, bool]:
    """The carrier's record of this attempt: ("found", row, True); ("absent", None, whether the list read was the
    whole list); ("unread", None, False). By the carrier's id when the request was answered, else by the text's
    words in the list of messages to the owner since the attempt."""
    mid = st.get("message_id")
    if isinstance(mid, str) and mid:
        how, row = sms.fetch(mid)
        # "absent" for an id the carrier itself issued says nothing about delivery: read again later
        return ("found", row, True) if how == "found" and isinstance(row, dict) else ("unread", None, False)
    got = sms.listed(began - SLACK)
    if not (isinstance(got, tuple) and len(got) == 2 and isinstance(got[0], list)):
        return "unread", None, False
    m = _found(got[0], st["text"], began - SLACK)
    return ("found", m, True) if m is not None else ("absent", None, bool(got[1]))


def _wait(now: datetime, since: datetime) -> str:
    return iso(now + (RECHECK if now - since < delivery.SETTLE else SLOW_RECHECK))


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
        return _send(db, sms, key, st["phase"], now, fill)
    began = _t(st.get("sending_at")) or _t(st.get("queued_at")) or now
    moved = False
    if st["phase"] == SENDING:                       # the job that sent it stopped before it recorded the answer
        st.update(phase=UNKNOWN, note="the job stopped before the gateway's answer was recorded: whether a message "
                                      "was created is not known")
        moved = True
    how, m, whole = _record(sms, st, began)
    if st["phase"] == UNKNOWN:
        if how != "found":
            limit = st.get("validity_s")
            limit = timedelta(seconds=limit) if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 else None
            if how == "absent" and whole and limit is not None and now - began >= limit + ABSENT_MARGIN:
                return _again(db, st, now, (
                    f"the carrier's whole list of messages to the owner holds no such message "
                    f"{(now - began).total_seconds() / 60:.0f} min after the attempt, which the carrier would not "
                    f"send after {limit.total_seconds() / 60:.0f} min: that attempt cannot deliver any more"))
            if now - began >= GIVE_UP:
                return _save(db, st, phase=UNRESOLVED, closed_at=iso(now), next_at=None,
                             note="whether this attempt was sent could not be established: not sent again")
            new = {"next_at": _wait(now, began), "looked": how if how != "absent" or whole else "absent, list not whole"}
            if moved:
                return _save(db, st, **new)
            _quiet(db, st, **new)
            return None
        mid = m.get("sid")                           # found by its words: from here it is followed by the carrier's id
        st.update(phase=SENT, sent_at=st.get("sending_at"), note="found in the carrier's list",
                  message_id=mid if isinstance(mid, str) and MESSAGE_ID.match(mid) else None)
        moved = True
    sent = _t(st.get("sent_at")) or began
    if how != "found":                               # accepted by the gateway; its record cannot be read right now
        if now - sent >= GIVE_UP:
            return _save(db, st, phase=NO_RECEIPT, closed_at=iso(now), next_at=None,
                         note="no delivery receipt from the carrier: whether it arrived is not known")
        _quiet(db, st, next_at=_wait(now, sent))
        return None
    status = str(m.get("status"))[:20]
    code = m.get("error_code")
    code = code if isinstance(code, int) and not isinstance(code, bool) else None
    if status in delivery.DONE:
        return _save(db, st, phase=DELIVERED, status=status, error_code=None, closed_at=iso(now), next_at=None)
    if status in delivery.BAD:
        st.update(status=status, error_code=code)
        return _again(db, st, now, f"carrier verdict {status}" + (f" (error {code})" if code else ""))
    if now - sent >= GIVE_UP:
        return _save(db, st, phase=NO_RECEIPT, status=status, closed_at=iso(now), next_at=None,
                     note="no delivery receipt from the carrier: whether it arrived is not known")
    moved = moved or st.get("status") != status
    new = {"status": status, "next_at": _wait(now, sent)}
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
    if ph == UNRESOLVED:
        return (f"delivery UNRESOLVED after {GIVE_UP.total_seconds() / 3600:.0f} h ({tries}): whether it was sent is "
                "not known; it was not sent again")
    if ph in (UNKNOWN, SENDING):
        return (f"delivery NOT KNOWN yet ({tries}): the request left and no answer is on record; the carrier's list "
                "is checked again, and nothing is sent again without evidence")
    if ph == SENT:
        return f"sent, receipt awaited (carrier status {st.get('status') or 'not read yet'}; {tries})"
    if ph == RETRY:
        return f"attempt {n} of {MAX_TRIES} cannot deliver ({st.get('note')}): the next one is due"
    return "queued: sent by the every-minute job"


def states(db: OpsStore, prefix: str = "") -> list[dict]:
    """The readable states whose key starts with ``prefix`` (the nightly report): at most STATES_MAX, the highest
    keys first, so a dated key's newest text is always among them (review 2026-12-16). A closed text's state is kept
    (it is what makes a key unsendable a second time); nothing here deletes one."""
    with db.read() as c:
        rows = c.execute("SELECT key FROM flags WHERE substr(key, 1, ?)=? ORDER BY key DESC LIMIT ?",
                         (len(FLAG + prefix), FLAG + prefix, STATES_MAX)).fetchall()
        return [st for st in (_read(c, r["key"][len(FLAG):]) for r in rows) if st is not None]
