"""The full market's quote at a long's booking, read after the session (2026-12-10).

Owner 2026-12-09: live paper longs are priced from the contemporaneous offer. The only quote the book can read while
it decides is ONE exchange's (IEX, the free feed; ``sgt.fast.long_quote``). BNAI 2026-12-09, 10:51:03 ET: that
exchange showed 14.24 x 19.04 (100 x 100 shares) and the setup was recorded, not opened, "the offer at the booking
($19.04) was at or above the target ($18.17)". The consolidated quote at the same instant was 16.60 x 16.66
(300 x 200): inside the setup. The one exchange's offer was not the market's
(docs/findings/long_offer_entry_corrections_2026-12-09.md, section 2.5).

The consolidated quote is free once about 15 minutes old. Nightly, for each long row that carries a pricing record
and has no official quote yet, ``run`` reads the consolidated quote that stood at the booking instant and writes it
beside the pricing record (``long_trades.priced_official``; once, never over an earlier one), with where its offer
lay against the setup's own stop and target.

A MEASUREMENT of the feed, known only afterwards. It opens nothing and prices nothing; it changes no row's status,
entry, class or result; it joins no sample and no total; it reads no result. It does not say a real order would have
filled: a displayed quote supports a simulation assumption, not a fill. ``fetch`` is external data: anything that is
not a sane quote is ignored, and a failure for one row never stops the others.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Callable

from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)
RULE = "offer-official-v1 2026-12-10"
SOURCE = "consolidated quote (official; read after the session)"
# A measurement choice, not a trading rule: the consolidated quote "standing at the booking" is the last one stamped
# in the 60 s before it. An older one is reported as no standing quote, never used as if it were current.
STANDING = timedelta(seconds=60)
AVAILABLE = timedelta(minutes=16)      # the official quotes are free once about 15 minutes old
LOOKBACK_DAYS, STALE_DAYS, MAX_ROWS = 14, 3, 40
BUDGET_S = 120.0                       # seconds for one pass: a slow vendor never holds the night's other steps;
#                                        rows not reached are read on the next pass (nothing is written for them)
INSIDE, AT_STOP, AT_TARGET = "inside the stop and the target", "at or under the stop", "at or above the target"
NO_QUOTE = "no consolidated quote in the 60 s before the booking"
NO_TIME = "no booking time on the pricing record"
WHY_MAX = 160
Fetch = Callable[[str, datetime, datetime], object]     # (symbol, start, end) -> quotes, or an object with ``.quotes``


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _at(x) -> datetime | None:
    try:
        t = x if isinstance(x, datetime) else datetime.fromisoformat(str(x))
    except (TypeError, ValueError):
        return None
    return t.astimezone(timezone.utc) if t.tzinfo is not None else None


def standing(quotes, at: datetime) -> dict | None:
    """The last sane quote stamped in ``(at - STANDING, at]``: {"at", "bid", "ask", "bid_size", "ask_size"}. A row
    without a zoned time, with no positive offer, or with a bid above its offer is not a quote and is skipped."""
    best = None
    for q in list(quotes or [])[:200000]:
        ts, ask, bid = _at(getattr(q, "ts", None)), _num(getattr(q, "ask", None)), _num(getattr(q, "bid", None))
        if ts is None or ask is None or not ask > 0 or not at - STANDING < ts <= at:
            continue
        if bid is not None and bid > ask:
            continue
        if best is None or ts >= best["at"]:
            best = {"at": ts, "bid": bid, "ask": ask, "bid_size": _num(getattr(q, "bid_size", None)),
                    "ask_size": _num(getattr(q, "ask_size", None))}
    return best


def where(ask: float, stop: float | None, target: float | None) -> str | None:
    """Where an offer lies against the setup's own limits, with the offer check's own comparisons
    (``long_book.price_entry``: at or under the stop, at or above the target). None when a limit is missing."""
    if stop is None or target is None:
        return None
    return AT_STOP if ask <= stop else AT_TARGET if ask >= target else INSIDE


def _due(db: OpsStore, since: str) -> list[dict]:
    with db.read() as c:
        return [dict(r) for r in c.execute(
            "SELECT id, symbol, session, stop, target, priced FROM long_trades WHERE priced IS NOT NULL AND "
            "priced_official IS NULL AND session>=? ORDER BY id LIMIT ?", (since, MAX_ROWS))]


def _put(db: OpsStore, rid: int, rec: dict) -> bool:
    with db.tx() as c:                                    # written once: a later run never replaces a record
        return c.execute("UPDATE long_trades SET priced_official=? WHERE id=? AND priced_official IS NULL",
                         (json.dumps({"rule": RULE, **rec}), rid)).rowcount == 1


def run(db: OpsStore, fetch: Fetch, now: datetime | None = None, clock=monotonic) -> list[str]:
    """One nightly pass; returns a short word per row written. A row whose quotes cannot be read is left for the
    next night; after STALE_DAYS it is written as not measured, with the reason. The pass stops asking once
    BUDGET_S has gone by: what it did not reach stays unread, for the next pass."""
    now = now or utcnow()
    out, began = [], clock()
    for r in _due(db, (now.date() - timedelta(days=LOOKBACK_DAYS)).isoformat()):
        if clock() - began > BUDGET_S:
            log.warning("official quotes at long bookings: time budget used; the rest is left for the next pass")
            break
        try:
            p = json.loads(r["priced"])
            booked = _at(p.get("booked_at")) if isinstance(p, dict) else None
        except ValueError:
            p, booked = {}, None
        if booked is None:
            if _put(db, r["id"], {"why": NO_TIME}):
                out.append(f"{r['symbol']} not measured")
            continue
        if now - booked < AVAILABLE:
            continue                                      # not readable yet: the next pass
        try:
            got = fetch(r["symbol"], booked - STANDING, booked + timedelta(microseconds=1))
        except Exception as exc:  # noqa: BLE001 - external data: one row's failure never stops the others
            log.warning("official quote of long %s (%s) could not be read: %s", r["id"], r["symbol"], type(exc).__name__)
            if now - booked > timedelta(days=STALE_DAYS) and _put(
                    db, r["id"], {"why": f"official quotes could not be read ({type(exc).__name__})"[:WHY_MAX]}):
                out.append(f"{r['symbol']} not measured")
            continue
        left_out = {k: int(v) for k in ("crossed", "locked") if (v := _num(getattr(got, k, None))) and v > 0}
        q = standing(getattr(got, "quotes", got), booked)
        if q is None:
            rec = {"why": NO_QUOTE}
        else:
            seen = _num(p.get("px"))
            rec = {"source": SOURCE, "at": iso(q["at"]), "age_s": round((booked - q["at"]).total_seconds(), 1),
                   "bid": q["bid"], "ask": q["ask"], "bid_size": q["bid_size"], "ask_size": q["ask_size"],
                   "where": where(q["ask"], _num(r["stop"]), _num(r["target"])),
                   "seen_ask": seen, "ask_vs_seen": round(q["ask"] / seen - 1.0, 5) if seen and seen > 0 else None}
        if left_out:
            rec["left_out"] = left_out                    # locked / crossed rows the reader excluded from that minute
        if _put(db, r["id"], rec):
            out.append(f"{r['symbol']} {rec.get('where') or 'not measured'}")
    return out


def read(v) -> dict:
    """``long_trades.priced_official`` read back ({} when absent, unreadable or of another rule)."""
    try:
        d = json.loads(v) if isinstance(v, str) and v else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) and str(d.get("rule") or "").startswith(RULE.split()[0]) else {}


def _missing(d: dict, raw) -> str:
    if raw is None:
        return "not read yet"
    why = str(d.get("why") or "")
    return ("no standing quote" if why == NO_QUOTE else "no booking time" if why == NO_TIME else
            "quotes could not be read" if why.startswith("official quotes could not be read") else "unreadable record")


def clause(decisions: list[dict], outside: int = 0) -> str:
    """The sentences the nightly long entry check adds about the offer check's bookings and the consolidated quote.

    ``decisions``: one dict per long row that carries a pricing record, ``{"opened": bool, "official": the row's
    priced_official value or None}``. ``outside``: setups found since the offer rule began that never reached the
    offer check (no booking quote exists for them). Counts only, and the population is said first (owner
    2026-12-10: "so '1 of 1 measured' cannot be mistaken for a complete opportunity count"): how many decisions
    there were, how many have a consolidated quote, how many are missing and why. A setup the one exchange's offer
    kept out while the consolidated offer was inside its stop and target is a QUOTE-SOURCE REJECTION: the quote we
    read differed from the market. It is not a demonstrated protection and not proof the trade would have made money."""
    if not decisions:
        return ""
    got = [(bool(d.get("opened")), read(d.get("official")), d.get("official")) for d in decisions]
    measured = [(o, r) for o, r, _ in got if r.get("where")]
    missing: dict[str, int] = {}
    for _, r, raw in got:
        if not r.get("where"):
            k = _missing(r, raw)
            missing[k] = missing.get(k, 0) + 1
    opened, recorded = sum(o for o, _, _ in got), sum(not o for o, _, _ in got)
    rec_m = [r for o, r in measured if not o]
    open_m = [r for o, r in measured if o]
    miss = ("; missing " + str(len(got) - len(measured)) + " (" + ", ".join(f"{k} {v}" for k, v in sorted(missing.items()))
            + ")") if missing else "; missing 0"
    return (f" Consolidated quote at the offer check's bookings (official, readable only after the session; "
            f"{RULE.split()[0]}): {len(got)} offer-check decisions ({opened} opened, {recorded} recorded only); "
            f"consolidated quote read for {len(measured)} of {len(got)}{miss}. Recorded only and measured "
            f"{len(rec_m)}: {sum(r['where'] == INSIDE for r in rec_m)} had a consolidated offer inside their stop "
            "and target (quote-source rejections: the one exchange we read differed from the market; not a "
            "demonstrated protection, and not proof the trade would have made money). Opened and measured "
            f"{len(open_m)}: {sum(r['where'] == INSIDE for r in open_m)} with the consolidated offer inside the "
            f"setup. Outside this count: {outside} setups that never reached the offer check (no booking quote "
            "exists for them). A measurement of the feed, not a fill")
