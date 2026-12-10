"""Entry coverage of the two alert books, counted without outcomes (owner 2026-12-04).

After the trade count fell (one alert trade on 12-03, none by noon on 12-04) the funnel was reconciled by hand: the
alerts and the code were unchanged, and the count was small numbers at the entry step plus approved restrictions.
The owner: "Keep a compact rolling count of entry-step opportunities, entries, and skips by reason and unique
stock-day. Separate missing-feed skips from genuinely absent trading, unavailable borrow, and other gates. Reuse
existing records; do not build another dashboard."

This module reads the rows the books already write and returns one line for the nightly report. It reads no result
and takes no price out of the database: only statuses, reasons, whether the nightly replay found an entry bar
(``wh_entry IS NOT NULL``, ``wh_note``, ``entry_official``; sgt.fast.would_have, sgt.fast.exec_check), and whether
that bar's price was inside the rule's own $1-50 band (a yes / no computed in the query, 2026-12-10). It decides
nothing and changes no gate.

Correction of 2026-12-10: the would-have replay prices every alert as if no gate had stopped it, the price band
included. Until this date a print-skip with such an entry was counted as missed eligibility whatever its price:
FAMI 2026-12-09 (official entry bar $0.65) and DCX 2026-11-27 ($0.89) were counted as missed entries, and the
registered rule enters neither. They are the price gate now. Five of the 18 print-skips with an official entry bar
recorded up to 2026-12-09 were outside the band.

The unit is the stock-day, and a stock-day is put in ONE class: the furthest any of its alerts got that session
(entered, else stopped at the entry step, else a gate, else alerted only outside the entry hours). A stock alerted
ten times and refused ten times is one stock-day (GOVX 2026-12-04), not ten lost trades.

At the entry step a skip is one of:
- "our feed silent, tape traded": the registered replay on the official tape DID enter (in the registered minute, or
  at the tape's first trade within five minutes) and the live book could not, because the one-exchange feed had no
  print it may use. This is the cost of the feed, under the owner's rule of 2026-11-25 (decided inside the
  registered minute or not at all). The line prints the two forms as one number: the nightly records whether the
  tape traded IN the registered minute only for one of the two skip reasons (DDC 2026-11-30 traded 1.5 million
  shares in its minute and is not marked so), so a split would undercount.
- "no trade on the tape": the official tape had no regular-hours trade within five minutes either. Not an event.
- "not replayed yet": the nightly replay has not looked (the latest session, before its night run).
- "unknown, no official bars": the replay looked and had no official bars to read. Not a missed entry and not an
  absent one: unknown, and counted as that.

What the first class is, and is not (owner 2026-12-04): it measures missed ELIGIBILITY, an alert the registered rule
would have entered and the live book could not decide. It is not a missed profitable trade: this module reads no
result, and the registered record's own average is what says whether such entries make or lose money.
- anything else (a restart, a late delivery, disarmed, the bell), by its own words.
"""
from __future__ import annotations

from collections import Counter
from datetime import date

from sgt.fast import fade, first_event, would_have
from sgt.ops.store import OpsStore

SESSIONS = 10
ENTERED, WAITING = "entered", "waiting"
FEED_MINUTE = "our feed silent, tape traded in the registered minute"
FEED_LATER = "our feed silent, tape's first trade within 5 min"
ABSENT = "no trade on the tape within 5 min"
PENDING = "not replayed yet"
UNKNOWN = "unknown, no official bars"
OUTSIDE = "outside the entry hours"
FEED = (FEED_MINUTE, FEED_LATER)
GATES = {fade.REPEAT_REASON: "repeat", fade.NEWS_REASON: "news", fade.BETA_REASON: "beta",
         first_event.LATER_REASON: "after the day's news event",          # first-event rule 2026-12-07
         first_event.LATER_BORROW: "after the day's event (refused for borrow)",   # first-event-v2 2026-12-09
         first_event.LATER_BETA: "after the day's event (refused for unknown beta)",   # first-event-v3 2026-12-09
         first_event.LATER_OFF: "after the day's event (refused, book off)",
         fade.BETA_UNKNOWN: "beta unknown", fade.BORROW_NONE: "no shares", fade.BORROW_FEW: "too few shares",
         fade.BORROW_UNKNOWN: "borrow unknown", fade.OFF_REASON: "book off"}
PRINT_SKIPS = (fade.NO_PRINT_REASON, "no quote within 5 min", fade.SUBSTITUTE_REASON)


def classify(r: dict) -> tuple[int, str]:
    """(how far the alert got: 0 entered, 1 waiting, 2 entry step, 3 a gate, 4 outside the hours; its class)."""
    status, reason = r["status"], r["reason"] or ""
    if status in ("open", "est_closed", "settled"):
        return 0, ENTERED
    if status in ("ask", "pending"):
        return 1, WAITING
    if status == "skipped":
        if reason in PRINT_SKIPS:
            if r.get("off_band"):
                # 2026-12-10 (FAMI 12-09, DCX 11-27): the nightly would-have replay prices every alert "as if no gate
                # had stopped it", the price band included. A print-skip whose official entry bar was outside $1-50 is
                # an alert the registered rule does not enter on any tape: the price gate, not a missed entry.
                return 3, "price"
            if (r.get("entry_official") or "").startswith("official tape traded in the registered entry minute"):
                return 2, FEED_MINUTE
            if r.get("replayed"):
                return 2, FEED_LATER
            note = r.get("wh_note")
            return 2, (ABSENT if note == would_have.NO_TRADE else UNKNOWN if note else PENDING)
        if reason == first_event.LATER_UNKNOWN:
            return 2, "news event unknown"
        return 2, reason[:60] or "skipped"
    if status == "filtered":
        if reason.startswith("outside "):
            return 4, OUTSIDE
        if reason.startswith("price "):
            return 3, "price"
        return 3, GATES.get(reason, reason[:40] or "filtered")
    return 3, f"{status}: {reason[:40]}"


_ORDER = {ENTERED: 0, WAITING: 1, FEED_MINUTE: 2, FEED_LATER: 3, PENDING: 4}     # among equals: the opportunity first


def counts(db: OpsStore, day: date, n: int = SESSIONS) -> dict | None:
    """Stock-day classes of the short book and the long book's watch outcomes over the last ``n`` sessions that
    have alert rows, up to ``day``. None when there is no session."""
    with db.read() as c:
        sessions = [r[0] for r in c.execute("SELECT DISTINCT session FROM fade_trades WHERE session<=? "
                                            "ORDER BY session DESC LIMIT ?", (day.isoformat(), n))]
        if not sessions:
            return None
        marks = ",".join("?" * len(sessions))
        rows = [dict(r) for r in c.execute(
            "SELECT session, symbol, status, reason, entry_official, wh_note, wh_entry IS NOT NULL AS replayed, "
            "(wh_entry IS NOT NULL AND (wh_entry < ? OR wh_entry > ?)) AS off_band "       # the band, never the price
            f"FROM fade_trades WHERE session IN ({marks})",                          # noqa: S608 - placeholders only
            (fade.PRICE_MIN, fade.PRICE_MAX, *sessions))]
        longs = Counter(r[0] for r in c.execute(
            f"SELECT status FROM long_trades WHERE session IN ({marks})", sessions))   # noqa: S608
    best: dict[tuple[str, str], tuple[int, int, str]] = {}
    for r in rows:
        rank, what = classify(r)
        key, new = (r["session"], r["symbol"]), (rank, _ORDER.get(what, 9), what)
        if key not in best or new[:2] < best[key][:2]:
            best[key] = new
    by = Counter(v[2] for v in best.values())
    stage = Counter(v[0] for v in best.values())
    return {"sessions": len(sessions), "from": min(sessions), "to": max(sessions), "stock_days": len(best), "by": by,
            "in_hours": len(best) - stage[4], "gated": stage[3], "entry_step": stage[0] + stage[1] + stage[2],
            "gates": Counter(v[2] for v in best.values() if v[0] == 3),
            "skips": Counter(v[2] for v in best.values() if v[0] == 2), "longs": longs}


def _parts(c: Counter) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])))


def line(db: OpsStore, day: date, n: int = SESSIONS) -> str | None:
    """One line for the nightly report: counts only, every number a stock-day (shorts) or a watch (longs)."""
    k = counts(db, day, n)
    if k is None:
        return None
    by, skips = k["by"], k["skips"]
    feed = skips[FEED_MINUTE] + skips[FEED_LATER]
    other = Counter({a: b for a, b in skips.items() if a not in (*FEED, ABSENT, PENDING, UNKNOWN)})
    short = (f"shorts: {k['in_hours']} stock-days alerted in the entry hours; a gate stopped {k['gated']}"
             + (f" ({_parts(k['gates'])})" if k["gated"] else "")
             + f"; reached the entry step {k['entry_step']}: entered {by[ENTERED]}"
             + (f", waiting {by[WAITING]}" if by[WAITING] else "")
             + f", eligibility missed (the registered replay entered, our feed had no print) {feed}"
             + f", no trade on the tape {skips[ABSENT]}"
             + (f", unknown (no official bars) {skips[UNKNOWN]}" if skips[UNKNOWN] else "")
             + (f", not replayed yet {skips[PENDING]}" if skips[PENDING] else "")
             + (f", other {_parts(other)}" if other else ""))
    lg = k["longs"]
    watches = sum(lg.values())
    opened = lg["open"] + lg["est_closed"] + lg["settled"]
    rest = Counter({a: b for a, b in lg.items() if a not in ("none", "open", "est_closed", "settled", "costly")})
    long_ = (f"longs: {watches} watches, {watches - lg['none']} with a setup: opened {opened}, over the cost cap "
             f"{lg['costly']}" + (f", {_parts(rest)}" if rest else ""))
    return (f"entry coverage, last {k['sessions']} sessions ({k['from'][5:]} to {k['to'][5:]}; counts of "
            f"eligibility, not of results): {short}. {long_}")
