"""The first event of a stock and day, for the live short book (owner 2026-12-07, option A; ``RULE`` below).

The tested population takes ONE event per stock and day: the first channel alert of a tested kind whose entry bar
is inside the hours, exists within five minutes, and opens at $1 to $50 (``telegram_alert_test.attach_trades``,
``primary_events``, then ``drop_duplicates(symbol, session)``). A NEWS alert carrying the channel's headline flag is a
tested kind. The no-news test (amendment F6) then leaves news events out, and no later alert of that stock-day is a
tested event at all.

The live book filed a headline NEWS alert as "filtered" the moment it arrived, and a filtered row does not block a
later alert, so it shorted later alerts of such stock-days: 4 of the 35 shorts taken from 2026-11-10 to 2026-12-07
(AMIX 11-10, GMM 11-18, JZ 11-24, CHGA 12-07; docs/PLAYBOOK.md, section 5, 2026-12-07). Those trades were never in
the tested population.

Two questions are kept apart here, on the owner's word:

- EVENT QUALIFICATION (this module): is the headline NEWS alert an event under the registered rules? It is decided
  by the SAME evidence and the same code the short book uses for every other alert at its entry (``fade._entry_print``:
  the registered entry minute, the free feed's print at or after it, five minutes, the listener's restart floor; then
  the $1-50 band). Nothing here authorizes a trade.
- TRADE ELIGIBILITY (``fade``, unchanged): a news-type alert is never shorted (F6). Its row stays "filtered" with
  ``fade.NEWS_REASON`` exactly as before; only ``event_q`` and its companions are new.

A qualified NEWS event holds the stock's slot for the day. An alert posted after it is recorded with the event's row
id and the reason, and is not shorted. Unknown is never read as yes or as no: while an earlier NEWS alert's
qualification is undecided or unknown, a later alert is not shorted and its record says exactly that.

Owner 2026-12-09 (``RULE_BORROW``, first-event-v2): "A first qualifying event refused for borrow holds the daily
slot. Use the registered event-builder definition to determine qualification. Separate event qualification from
permission to trade. Later alerts must not substitute for the first event merely because borrow becomes available."
The borrow check (owner 2026-11-16) is a PERMISSION: it runs at the short's own entry, after the entry bar's print
has been read inside the five minutes and found inside $1-50, which is the registered builder's definition of an
event. So an alert refused there is the stock's event of the day by the same evidence as any short the book takes,
and ``refused`` writes that on its row in the same update that refuses it. "Too few shares", "none" and "borrow
unknown" (no fresh list) are the same refusal: the missing permission never makes the alert less of an event. A
later alert of that stock-day is recorded with the event's row id and is not shorted, whatever the list shows by
then (JZ 2026-12-08: no shares at 10:53 ET, 2,000 listed at 14:23, short taken on the 14:41 alert, which the tested
population never held). Rows refused for borrow before this version carry no qualification and hold nothing.

Owner 2026-12-09, later (decision D3; ``RULE_PERMISSION``, first-event-v3): "qualifying first events hold the slot
across unknown-beta/book-off refusal". Both refusals are written at the same point as the borrow refusal, after the
entry print was read inside $1-50, so the same record is written and the same hold applies
(``fade.PERMISSION_REASONS``). Rows refused for either before this version carry no qualification and hold nothing.
Unchanged, by the owner's decision D4 of the same day: a session-closed or no-print skip keeps the slot although it
is not an event by the builder (fewer trades than the tested population, never one outside it), and the checks that
refuse BEFORE the entry print is read (company news on other alert kinds, high beta, repeat) hold nothing, because no
price was read and qualification was never established.

Never retroactive: a decision is made with what the book had on record at that moment. A NEWS alert that reaches the
book after another alert of the stock was already decided is recorded as "not evaluated" and changes nothing.
What the official bars show is written afterwards, beside the live record (``exec_check``, ``event_official``).
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from sgt.intraday.calendar import default_calendar
from sgt.fast import fade
from sgt.ops.store import OpsStore, iso

log = logging.getLogger(__name__)
ET = fade.ET
RULE = ("first-event-v1 2026-12-07: a headline NEWS alert that qualifies as an event (entry bar inside the hours, a "
        "print within 5 min, $1-50; the short book's own entry evidence) is the stock's event of the day; an alert "
        "posted after it is recorded with its row id, not shorted; unknown qualification = not shorted, said so")
RULE_BORROW = ("first-event-v2 2026-12-09: an alert that reached its entry with a print inside $1-50 (the short book's "
               "own entry evidence) and was refused for borrow is the stock's event of the day as well; an alert posted "
               "after it is recorded with its row id, not shorted. Qualification is not permission to trade")
RULE_PERMISSION = ("first-event-v3 2026-12-09: an alert that reached its entry with a print inside $1-50 and was "
                   "refused because its beta was unknown or because the book was off is the stock's event of the day "
                   "as well; an alert posted after it is recorded with its row id, not shorted. Qualification is not "
                   "permission to trade")
# fade_trades.event_q of a headline NEWS row, or of a row refused for a permission (v2 borrow, v3 unknown beta / book
# off). Every value starts with exactly one of these.
PENDING, QUALIFIED = "pending", "qualified"
NOT_QUALIFIED, UNKNOWN, NOT_EVALUATED = "not qualified: ", "unknown: ", "not evaluated: "
# Reasons of a LATER alert (constant texts, so they can be counted; the event's row id is in ``event_ref``).
LATER_REASON = "not the stock's event today: an earlier NEWS alert is (first-event rule; recorded, not shorted)"
LATER_UNKNOWN = ("an earlier NEWS alert may be the stock's event today: its qualification is unknown "
                 "(first-event rule; recorded, not shorted)")
LATER_BORROW = ("not the stock's event today: an earlier alert, refused for borrow, is (first-event rule; recorded, "
                "not shorted)")
LATER_BETA = ("not the stock's event today: an earlier alert, refused for unknown beta, is (first-event rule; "
              "recorded, not shorted)")
LATER_OFF = ("not the stock's event today: an earlier alert, refused while the book was off, is (first-event rule; "
             "recorded, not shorted)")
# What each refused event row is called, and what a later alert's reason is (constant texts, so they can be counted).
_REFUSED = {fade.BETA_UNKNOWN: ("alert refused for unknown beta", LATER_BETA),
            fade.OFF_REASON: ("alert refused while the book was off", LATER_OFF),
            **{b: ("alert refused for borrow", LATER_BORROW) for b in fade.BORROW_REASONS}}
# A row in one of these states has been DECIDED by the book (a later-arriving alert cannot have been known to it).
_UNDECIDED = ("filtered", "pending", "ask")


def _is_news_event_row(r) -> bool:
    return r["alert_type"] == "news" and r["status"] == "filtered" and r["reason"] == fade.NEWS_REASON


def mark(c, rid: int, symbol: str, session: str, posted_at: datetime, now: datetime) -> str:
    """Open the qualification record of a headline NEWS row just inserted (inside the caller's transaction).

    ``pending`` unless the book has already DECIDED another alert of this stock today: then the slot question is
    closed for the live book and this alert is "not evaluated", with the row that closed it and whether this alert
    was posted before it (an alert that arrived out of order: that decision did not know it, and is not changed)."""
    held = c.execute("SELECT id, posted_at, status FROM fade_trades WHERE symbol=? AND session=? AND id!=? AND "
                     f"status NOT IN ({','.join('?' * len(_UNDECIDED))}) ORDER BY posted_at, id LIMIT 1",
                     (symbol, session, rid, *_UNDECIDED)).fetchone()
    if held is None:
        q = PENDING
    elif held["posted_at"] > iso(posted_at):
        q = (f"{NOT_EVALUATED}posted before alert #{held['id']} of this stock but received after that alert was "
             f"decided ({held['status']}): that decision did not know this alert and is not changed")
    else:
        q = f"{NOT_EVALUATED}the book had already decided an earlier alert of this stock today (#{held['id']}, {held['status']})"
    c.execute("UPDATE fade_trades SET event_q=?, event_q_at=?, event_rule=? WHERE id=?",
              (q[:300], None if q == PENDING else iso(now), RULE, rid))
    return q


def by_borrow(n) -> bool:
    """Is this event row one the short book refused for borrow (v2), as against a headline NEWS alert (v1)?"""
    return dict(n).get("reason") in fade.BORROW_REASONS


def later_reason(n) -> str:
    """The constant reason of an alert posted after event row ``n``."""
    return _REFUSED.get(dict(n).get("reason"), (None, LATER_REASON))[1]


def _rule(reason) -> str:
    return RULE_BORROW if reason in fade.BORROW_REASONS else RULE_PERMISSION if reason in _REFUSED else RULE


def rule_of(n) -> str:
    return _rule(dict(n).get("reason"))


def refused_cols(r, px: float, print_at: str | None, now: datetime, reason: str | None = None) -> dict:
    """The qualification columns of an alert that is being refused at its entry for a missing permission (``reason``:
    one of ``fade.PERMISSION_REASONS``; None = borrow, the caller of first-event-v2), for the SAME row update that
    refuses it (one write: the refusal and the event record can never disagree). ``px``: the entry print the short
    book read, already inside $1-50 (every such check runs after the price band). An alert the channel edited is left
    out by the registered builder, so it is recorded as not qualified and holds nothing."""
    q = (f"{NOT_QUALIFIED}the channel edited the message before its entry bar was read (edited alerts are excluded)"
         if dict(r).get("edited") else QUALIFIED)
    return {"event_q": q, "event_q_at": iso(now), "event_q_px": float(px), "event_q_print_at": print_at,
            "event_rule": _rule(reason if reason is not None else fade.BORROW_NONE)}


def holder(c, symbol: str, session: str, posted_at: str, rid: int | None = None) -> tuple[str, dict] | None:
    """The earlier event row that decides whether an alert posted at ``posted_at`` can be the stock's event (a
    headline NEWS alert, or an alert refused at its entry for a permission: borrow since first-event-v2, unknown
    beta or book off since first-event-v3): ``(QUALIFIED, row)`` for
    the earliest qualified one; else ``(PENDING, row)`` / ``(UNKNOWN, row)`` while one posted earlier is undecided /
    unknown (pending wins: it can still become qualified); else None. Rows are compared by the channel's own posting
    time, then by row id: never by the order of arrival."""
    marks = ",".join("?" * len(fade.PERMISSION_REASONS))
    rows = [dict(r) for r in c.execute(
        "SELECT id, posted_at, alert_type, reason, event_q, event_q_at, event_q_px FROM fade_trades WHERE symbol=? AND "
        "session=? AND status='filtered' AND event_q IS NOT NULL AND ((alert_type='news' AND reason=?) OR "
        f"reason IN ({marks})) AND id!=? AND (posted_at<? OR (posted_at=? AND id<?)) ORDER BY posted_at, id",  # noqa: S608
        (symbol, session, fade.NEWS_REASON, *fade.PERMISSION_REASONS, rid or -1, posted_at, posted_at,
         rid if rid is not None else 1 << 62))]
    for state in (QUALIFIED, PENDING):
        hit = next((r for r in rows if r["event_q"] == state), None)
        if hit is not None:
            return state, hit
    hit = next((r for r in rows if str(r["event_q"]).startswith(UNKNOWN)), None)
    return (UNKNOWN, hit) if hit is not None else None


def said(n: dict) -> str:
    """The earlier event in words, for a later alert's record."""
    at = datetime.fromisoformat(n["posted_at"]).astimezone(ET)
    kind = _REFUSED.get(dict(n).get("reason"), ("NEWS alert", None))[0]
    return f"{kind} of {at:%H:%M:%S} ET, row #{n['id']} ({n['event_q']})"[:200]


def _write(db: OpsStore, r, now: datetime, q: str, px: float | None = None, print_at: str | None = None) -> bool:
    """One qualification, written once (only over ``pending``) and put on the decision record."""
    with db.tx() as c:
        done = c.execute("UPDATE fade_trades SET event_q=?, event_q_at=?, event_q_px=?, event_q_print_at=?, event_rule=? "
                         "WHERE id=? AND event_q=?", (q[:300], iso(now), px, print_at, RULE, r["id"], PENDING)).rowcount == 1
    if done:
        db.decide("short", r["id"], r["symbol"], r["status"], r["status"], r["reason"], fade.RULE_VERSION,
                  event_q=q[:300], event_q_px=px, event_q_print_at=print_at, event_rule=RULE,
                  note="event qualification only: a news-type alert is never shorted (F6)")
    return done


def qualify(db: OpsStore, quote: fade.Quote, r, now: datetime, up_since: datetime | None = None) -> str | None:
    """Decide one pending headline NEWS row, or leave it pending (None). The steps and their evidence are those of
    ``fade._enter`` for any alert: nothing before the registered entry bar; no bar after the bell; the free feed's
    print at or after the bar (never one from before the listener was back); five minutes; then the price band. A
    print that comes after the registered minute is used for the band exactly as the short book uses it."""
    posted = datetime.fromisoformat(r["posted_at"])
    start = fade.entry_start(posted)
    if now < start:
        return None
    if r["edited"]:               # the registered builder leaves out an alert the channel edited (known at this moment)
        q = f"{NOT_QUALIFIED}the channel edited the message before its entry bar was read (edited alerts are excluded)"
        return q if _write(db, r, now, q) else None
    close = default_calendar().bounds(date.fromisoformat(r["session"])).rth_close
    if start >= close:
        q = f"{NOT_QUALIFIED}session closed before entry"
        return q if _write(db, r, now, q) else None
    if now >= close:              # still undecided after the bell: the book was not looking while its bar could trade
        q = f"{UNKNOWN}not decided while the session was open (the listener was not reading this alert's entry bar)"
        return q if _write(db, r, now, q) else None
    px, saw, late, over, aware = fade._entry_print(quote, r, start, now, up_since)
    if px is None or not px > 0:
        if not over:
            return None                                  # as the short book: wait for a print, up to five minutes
        traded = late and (not aware or (quote(r["symbol"], since=start) or 0) > 0)
        q = (f"{UNKNOWN}the stock traded in the entry window while the listener was away or before the alert was "
             "recovered: its entry-bar price was not read" if traded else f"{NOT_QUALIFIED}{fade.NO_PRINT_REASON}")
        return q if _write(db, r, now, q) else None
    at = saw.get("at") if isinstance(saw.get("at"), str) and saw.get("px") == px else None
    if not fade.PRICE_MIN <= px <= fade.PRICE_MAX:
        q = f"{NOT_QUALIFIED}price {fade._fmt(px)} outside $1-50"
    else:
        q = QUALIFIED
    return q if _write(db, r, now, q, float(px), at) else None


def qualify_pending(db: OpsStore, quote: fade.Quote, now: datetime, up_since: datetime | None = None,
                    between=None) -> int:
    """Decide every pending NEWS row, oldest posting first. One failing row never stops the others or the book.
    ``between()`` is called before each row (the monitor re-checks its open positions there when it is time)."""
    with db.read() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM fade_trades WHERE event_q=? ORDER BY posted_at, id", (PENDING,))]
    n = 0
    for r in rows:
        if between is not None:
            between()
        try:
            n += qualify(db, quote, r, now, up_since) is not None
        except Exception:  # noqa: BLE001 - one row failing must not stall the others; it stays pending (unknown to a later alert)
            log.exception("event qualification of news row %s failed", r["id"])
    return n
