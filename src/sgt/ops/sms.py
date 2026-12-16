"""Twilio SMS for the runner: send to the owner, and poll the owner's replies (no public webhook).

Only messages whose sender is exactly the configured ``owner_phone`` are returned; replies are only
ever sent to ``owner_phone``. Secrets: twilio_account_sid, twilio_auth_token, twilio_from_number,
owner_phone (keychain or SGT_SECRET_*). Bodies are untrusted: truncated here, parsed strictly by
``sgt.ops.approvals.parse``.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from sgt.core.secrets import get_secret
from sgt.ops.sms_style import parts, units

log = logging.getLogger(__name__)
TWILIO_UNITS = 1600                                # Twilio refuses a longer body (error 21617), counted in UTF-16 units
BODY_UNITS = 1580                                  # what one message may hold before its (i/n) mark: close under the
#                                                    limit, so a text that went as one message before still does; a
#                                                    digest part with its mark (1,496 at most) is never split again
MAX_PARTS = 4                                      # one text is never more than this many messages (bounded)
CUT_NOTE = "\n… cut here: the rest is on the site"
BODY_MAX = 200
TIMEOUT_S = 10.0
LIST_PAGE = 400                                    # rows asked for in one read of the carrier's list
MESSAGE_ID = re.compile(r"^(?:SM|MM)[0-9a-f]{32}$")   # the carrier's own id of one message (not a secret: it opens
#                                                       nothing without the account's key)


@dataclass(frozen=True, slots=True)
class Inbound:
    sid: str
    body: str
    sent_at: datetime


class SmsError(RuntimeError):
    """Twilio refused a message. ``status``: its HTTP status; ``sent``: parts of this text already delivered."""

    def __init__(self, status: int, sent: int = 0) -> None:
        super().__init__(f"twilio send HTTP {status}")
        self.status, self.sent = int(status), int(sent)


class Sms:
    def __init__(self, client: httpx.Client | None = None) -> None:
        sid = get_secret("twilio_account_sid")
        self.from_number = get_secret("twilio_from_number")
        self.owner = get_secret("owner_phone")
        self._c = client or httpx.Client(base_url=f"https://api.twilio.com/2010-04-01/Accounts/{sid}",
                                         auth=(sid, get_secret("twilio_auth_token")), timeout=TIMEOUT_S)

    def send(self, text: str) -> None:
        """Send one text, in as many messages as its length needs (at most ``MAX_PARTS``).

        2026-12-01: the body used to be cut at 1,500 CHARACTERS. Twilio counts UTF-16 units (a styled letter or an
        emoji is two), so a long styled trade text was still over its 1,600 limit and was refused whole: four FADE
        IN texts never arrived (three on 2026-11-27, BIAF on 2026-12-01; every delivered one was shorter). The
        text is now split at line breaks by units, as the digest has been since 2026-11-09; nothing is dropped
        below ``MAX_PARTS`` messages. Raises ``SmsError`` with the status and how many parts had gone out."""
        chunks = parts(text, BODY_UNITS) or [text]       # an empty text is still posted (and refused), as before
        if len(chunks) > MAX_PARTS:
            log.warning("sms text of %d parts cut to %d", len(chunks), MAX_PARTS)
            chunks = chunks[:MAX_PARTS]
            last = chunks[-1]
            while units(last + CUT_NOTE) > TWILIO_UNITS:
                last = last[:-1]
            chunks[-1] = last + CUT_NOTE
        for k, body in enumerate(chunks):
            try:
                r = self._c.post("/Messages.json", data={"From": self.from_number, "To": self.owner, "Body": body})
            except httpx.HTTPError as exc:
                if k == 0:                         # nothing is out: the caller may try the whole text again
                    raise
                raise SmsError(0, sent=k) from exc  # review 2026-12-01: a network error after a delivered part must
                #                                     say so too, or the retry texts that part twice (status 0 = none)
            if r.status_code >= 400:
                raise SmsError(r.status_code, sent=k)

    def send_one(self, body: str, validity_s: int | None = None) -> dict:
        """Send ONE message and return what the carrier answered: ``{"id", "status"}`` (2026-12-16, owner: "Check
        the carrier's documented behavior and the actual lookup method"). ``id`` is the carrier's id of the message
        it created (None when its answer held none): the message is looked up by it afterwards (``fetch``), which
        does not depend on when a list starts to show it.

        ``validity_s``: the carrier's ``ValidityPeriod``. Its documentation (Message resource, create parameters,
        read 2026-12-16): "The maximum length in seconds that the Message can remain in Twilio's outgoing message
        queue. If a queued Message exceeds the validity_period, the Message is not sent." Default 36,000 s. The
        same pages document NO idempotency key for creating a message, so a request that got no answer cannot be
        repeated safely: the caller keeps it as unknown.

        Raises ``SmsError`` when the gateway refused (no message was created) and ``httpx.HTTPError`` when no answer
        came back: whether a message was created is then NOT known."""
        data = {"From": self.from_number, "To": self.owner, "Body": body}
        if validity_s is not None:
            data["ValidityPeriod"] = str(int(validity_s))
        r = self._c.post("/Messages.json", data=data)
        if r.status_code >= 400:
            raise SmsError(r.status_code)
        try:
            j = r.json()
        except ValueError:
            j = None
        j = j if isinstance(j, dict) else {}
        mid, status = j.get("sid"), j.get("status")
        return {"id": mid if isinstance(mid, str) and MESSAGE_ID.match(mid) else None,
                "status": status[:20] if isinstance(status, str) else None}

    def fetch(self, message_id: str) -> tuple[str, dict | None]:
        """The carrier's own record of one message: ("found", row), ("absent", None) when the carrier has no such
        message, ("unread", None) when it could not be read. One bounded read-only request; the row is external
        data, returned as it came."""
        if not isinstance(message_id, str) or not MESSAGE_ID.match(message_id):
            return "unread", None
        try:
            r = self._c.get(f"/Messages/{message_id}.json")
            if r.status_code == 404:
                return "absent", None
            row = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return "unread", None
        return ("found", row) if isinstance(row, dict) and row.get("sid") == message_id else ("unread", None)

    def listed(self, since) -> tuple[list, bool] | None:
        """(the carrier's messages TO THE OWNER sent on or after ``since``'s UTC date, newest first; whether that
        is the whole list). None when it could not be read. The list is whole when the carrier names no further
        page: only then does a message's absence from it say anything. One bounded read-only request."""
        try:
            day = since.astimezone(timezone.utc).date().isoformat()
            r = self._c.get("/Messages.json", params={"To": self.owner, "DateSent>": day, "PageSize": LIST_PAGE})
            j = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        rows = j.get("messages") if isinstance(j, dict) else None
        if not isinstance(rows, list):
            return None
        return rows, not j.get("next_page_uri") and len(rows) < LIST_PAGE

    def inbound(self, since: datetime) -> list[Inbound]:
        """Owner -> runner messages dated on/after ``since``'s UTC day, oldest first."""
        r = self._c.get("/Messages.json", params={"To": self.from_number, "From": self.owner,
                                                  "DateSent>": since.strftime("%Y-%m-%d"), "PageSize": 50})
        if r.status_code >= 400:
            raise RuntimeError(f"twilio list HTTP {r.status_code}")
        out = []
        for m in r.json().get("messages", []) or []:
            if not isinstance(m, dict) or m.get("direction") != "inbound" or m.get("from") != self.owner:
                continue
            sent = m.get("date_sent") or m.get("date_created")
            sid = str(m.get("sid") or "")
            if not sent or not sid.startswith(("SM", "MM")):
                continue
            try:
                ts = parsedate_to_datetime(sent)
            except (TypeError, ValueError):
                log.warning("unparseable twilio date on %s", sid[:64])
                continue
            ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)      # RFC 2822 "-0000" -> naive
            out.append(Inbound(sid[:64], str(m.get("body") or "")[:BODY_MAX], ts))
        return sorted(out, key=lambda m: m.sent_at)

    def statuses(self, since) -> list | None:
        """Twilio's own list of this account's messages sent on or after ``since``'s UTC date, newest first (2026-12-08,
        ``sgt.ops.delivery``): one bounded request, read-only. None when the list could not be read. The rows are
        external data and are returned as they came; the caller validates them."""
        try:
            day = since.astimezone(timezone.utc).date().isoformat()
            r = self._c.get("/Messages.json", params={"DateSent>": day, "PageSize": 400})
            rows = r.json().get("messages") if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        return rows if isinstance(rows, list) else None

    def close(self) -> None:
        self._c.close()


def notify(text: str, sms: Sms | None = None) -> bool:
    """Best-effort owner SMS for informational messages; failures are logged, never raised."""
    own = sms is None
    try:
        sms = sms or Sms()
        sms.send(text)
        return True
    except Exception as exc:  # noqa: BLE001 - informational path; caller's job must not fail on SMS
        log.error("sms notify failed: %s", type(exc).__name__)
        return False
    finally:
        if own and sms is not None:
            sms.close()
