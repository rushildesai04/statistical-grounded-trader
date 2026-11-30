"""Variant ``short-ssr-limit-v1`` (H1): the MECHANICS of a sell-short limit at the offer for a stock under the
short-sale price test. Registration: docs/findings/prereg_short_price_test_limit_2026-11-22.md with Amendments 1 and 2.

This module answers one question per event and nothing else: was there an order, and did it fill, under the two fill
models the registration names?

- AS WRITTEN: filled in full at the limit, at the time of the first official trade strictly above it inside the 60
  seconds the order is good for.
- AS SPECIFIED (Amendment 1, stricter): only regular-way prints of a round lot or more can fill us; we are last at our
  price; filled shares = the eligible volume traded strictly above the limit, capped at the order; the cancel is sent
  60 s after submission and takes effect 1 s later, so a qualifying print up to 61 s still fills.

Pure: the caller supplies the standing quote and the prints. It computes NO entry-to-exit result, reads no stored
outcome and touches no database. The variant's forward figures are sealed until its 30th event or 2027-02-26.

Three points where the registration is silent, fixed here before any outcome exists (2026-11-30; each is listed in the
pull request for the owner, none changes a registered criterion):
1. A print stamped at the exact submission instant cannot be ours (the order was not yet in any queue): only prints
   strictly after submission count, under both models.
2. Time of an AS SPECIFIED fill: the print at which the filled quantity is complete (a full fill: the print that brings
   the eligible volume through the limit up to the order; a partial fill: the last qualifying print of the window).
3. "Strictly above" is compared at 1/10,000 of a dollar, the tape's own resolution. How much of the volume through the
   limit was less than one tick above it is reported beside every fill (``under_tick``); it is not a criterion.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pandas as pd

from sgt.fast import print_rules as pr

VARIANT = "short-ssr-limit-v1"
PRINTS = pr.VERSION                          # which prints count is read per tape (``sgt.fast.print_rules``)
LATENCY = pd.Timedelta(seconds=1)            # decision -> order live (the baseline's figure; Amendment 1)
STRESS_LATENCY = pd.Timedelta(seconds=5)     # reported, labelled stress; never the result
GOOD_FOR = pd.Timedelta(seconds=60)          # the order's life as registered
CANCEL_LAG = pd.Timedelta(seconds=1)         # Amendment 1: the cancel takes effect this long after it is sent
UNITS = 10_000                               # prices are compared in 1/10,000 of a dollar
MAX_PRINTS = 200_000                         # one window's prints, bounded (external data)
# Owner 2026-11-30: rows that carry no correction marker are not thereby verified clean.
CORRECTIONS_UNAVAILABLE = "correction status unavailable: the source's rows carry no correction marker (not verified clean)"
CORRECTIONS_MARKED = "corrections are marked by the source on these rows"
# Owner 2026-11-30: AS SPECIFIED's round-lot rule is the registered MODELING RESTRICTION of Amendment 1 ("only
# regular-way prints of a round lot or more can fill us"). It is not a statement that odd lots cannot execute.
ROUND_LOT_NOTE = ("prints under a round lot are refused by the registered modeling restriction (Amendment 1); "
                  "that is not a statement that odd lots cannot execute")


def units(px: float) -> int:
    return int(round(float(px) * UNITS))


def tick_units(px: float) -> int:
    """The minimum price increment at ``px``: one cent from $1, a hundredth of a cent under it."""
    return 100 if units(px) >= UNITS else 1


@dataclass(frozen=True, slots=True)
class Print:
    ns: int                       # the tape's timestamp, nanoseconds UTC
    px: float
    size: float
    tape: str                     # "A", "B", "C" or "" (unknown)
    conds: tuple[str, ...]
    corrected: bool               # the vendor marks the print cancelled, corrected or incorrect


def parse_prints(rows) -> tuple[list[Print], int]:
    """Vendor trade rows -> prints in time order, and how many rows were unreadable. Strict: a row without a usable
    time, a positive price and a positive size is counted and dropped, never guessed. A row repeated with the same
    trade id on the same exchange (two overlapping pages) is one print: its volume is counted once."""
    out, bad, seen = [], 0, set()
    for r in rows if isinstance(rows, list) else []:
        key = (r.get("i"), r.get("x"), r.get("t")) if isinstance(r, dict) and r.get("i") is not None else None
        if key is not None:
            if key in seen:
                continue
            seen.add(key)
        try:
            ns, px, size = pd.Timestamp(r["t"]).value, float(r["p"]), float(r["s"])
            if isinstance(r["p"], bool) or isinstance(r["s"], bool) or not (px > 0 and size > 0):
                raise ValueError
            conds = tuple(str(c) for c in (r.get("c") or []) if isinstance(c, str))
        except (KeyError, TypeError, ValueError, AttributeError):
            bad += 1
            continue
        tape = r.get("z") if r.get("z") in ("A", "B", "C") else ""
        out.append(Print(ns, px, size, tape, conds, bool(r.get("u"))))
        if len(out) > MAX_PRINTS:
            raise ValueError("more prints than the bound in one window")
    return sorted(out, key=lambda p: p.ns), bad


def official(p: Print) -> bool:
    """AS WRITTEN's "official trade": a price-setting trade as the official record reads one, per tape."""
    return pr.official(p.tape, p.conds)


def ineligible(p: Print) -> str | None:
    """Why this print cannot fill us under AS SPECIFIED, or None when it can (per tape; fail closed)."""
    return pr.refusal(p.tape, p.conds, p.size, p.corrected)


def submit(quote: dict | None, at: pd.Timestamp) -> dict:
    """The order at ``at`` from the standing best bid and offer (the last quote at or before ``at``): a sell-short
    limit at the offer, or no order. The tick check is per order: the limit is at least one tick above the best bid."""
    bid, ask = (float(quote.get("bid") or 0), float(quote.get("ask") or 0)) if quote else (0.0, 0.0)
    qt = pd.to_datetime(quote.get("t"), utc=True, errors="coerce") if quote else pd.NaT
    out = {"submitted_at": at, "bid": bid or None, "ask": ask or None,
           "ask_size": float(quote.get("ask_size") or 0) if quote else None,
           "quote_at": None if pd.isna(qt) else qt,
           "quote_age_s": None if pd.isna(qt) else round((at - qt).total_seconds(), 3)}
    if quote is None:
        return {**out, "order": False, "why": "no quote"}
    if not (bid > 0 and ask > 0):
        return {**out, "order": False, "why": "no quote (a side is zero)"}
    if units(ask) <= units(bid):
        return {**out, "order": False, "why": "no quote (offer at or under the bid)"}
    if units(ask) - units(bid) < tick_units(ask):
        return {**out, "order": False, "why": "tick check (the offer is less than one tick above the bid)"}
    return {**out, "order": True, "limit": ask, "tick": tick_units(ask) / UNITS}


def fills(order: dict, prints: list[Print], shares: float) -> dict:
    """Both fill models for one order. ``prints``: every print from the submission to the end of the cancel lag."""
    assert order.get("order") and units(order["limit"]) - units(order["bid"]) >= tick_units(order["limit"]), "tick check"
    lim, t0 = units(order["limit"]), order["submitted_at"].value
    written_end, spec_end = t0 + GOOD_FOR.value, t0 + (GOOD_FOR + CANCEL_LAG).value
    live = [p for p in prints if t0 < p.ns <= spec_end]
    written = next((p for p in live if p.ns <= written_end and official(p) and units(p.px) > lim), None)
    touch = next((p for p in live if p.ns <= written_end and official(p) and units(p.px) >= lim), None)
    dropped: dict[str, int] = {}
    vol = under = 0.0
    done_ns = last_ns = None
    for p in live:
        why = ineligible(p)
        if why is not None:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        if units(p.px) <= lim:
            continue
        vol += p.size
        under += p.size if units(p.px) - lim < tick_units(order["limit"]) else 0.0
        last_ns = p.ns
        if done_ns is None and shares > 0 and vol >= shares:
            done_ns = p.ns
    filled = min(vol, shares) if shares > 0 else 0.0
    kind = "none" if filled <= 0 else "full" if done_ns is not None else "partial"
    at = done_ns if kind == "full" else last_ns if kind == "partial" else None
    return {"shares": shares, "prints": len(live), "dropped": dict(sorted(dropped.items())),
            "as_written": {"fill": "full" if written else "none",
                           "at": pd.Timestamp(written.ns, tz="UTC") if written else None,
                           "by": {"px": written.px, "size": written.size, "conds": "".join(written.conds)} if written else None},
            # the registration's one labelled sensitivity, never the result: a fill at a trade AT or above the limit
            "sensitivity_at_or_above": {"fill": "full" if touch else "none",
                                        "at": pd.Timestamp(touch.ns, tz="UTC") if touch else None},
            "as_specified": {"fill": kind, "fraction": round(filled / shares, 6) if shares > 0 else 0.0,
                             "at": pd.Timestamp(at, tz="UTC") if at is not None else None,
                             "volume_through": vol, "under_tick": under}}


def mechanics(quote: dict | None, rows, decided: pd.Timestamp, shares: float | None = None,
              latency: pd.Timedelta = LATENCY, *, usd: float | None = None) -> dict:
    """One event's mechanics at one latency: the order (or why there is none) and both fill models. ``quote``: the
    standing quote at ``decided + latency``; ``rows``: the vendor's trade rows from then to the end of the cancel lag.
    The order's size is ``shares``, or ``usd`` dollars at the limit (the paper book sizes a trade in dollars)."""
    if (shares is None) == (usd is None):
        raise ValueError("give the order's size once: shares or usd")
    order = submit(quote, decided + latency)
    out = {"variant": VARIANT, "prints_version": PRINTS, "latency_s": latency.total_seconds(), **order}
    if not order["order"]:
        return {**out, "as_written": {"fill": "none"}, "sensitivity_at_or_above": {"fill": "none"},
                "as_specified": {"fill": "none", "fraction": 0.0}}
    prints, bad = parse_prints(rows)
    marked = any(isinstance(r, dict) and "u" in r for r in rows) if isinstance(rows, list) else False
    return {**out, **fills(order, prints, float(shares) if shares is not None else float(usd) / order["limit"]),
            "unreadable_rows": bad, "corrections": CORRECTIONS_MARKED if marked else CORRECTIONS_UNAVAILABLE}


# --- from a fill: the frozen fade (sealed; never run by the mechanics validation) ---------------------------------------
# Registration, "The order, exactly": buy stop 20% above the fill, triggered by the first trade at or above it, filled
# at the ask one second later and never better than the level; otherwise a market buy 60 minutes after the fill (or
# 60 s before the close) at the ask. Amendment 3, section 5: the triggering trade is an OFFICIAL print read per tape,
# so an average-price print cannot trigger the stop. The result is a gross figure; the locate charge is an ASSUMPTION
# applied at the read (Amendment 2), never folded in here.

QUIET = pd.Timedelta(seconds=60)             # nothing official prints this long after a cover order: next print instead
BEFORE_CLOSE = pd.Timedelta(seconds=60)
MINUTE = pd.Timedelta(minutes=1)


class NoData(Exception):
    """A quote or print request failed: the event is "not measured (data)" and is tried again another night."""


@dataclass(frozen=True, slots=True)
class Market:
    quote: "Callable[[pd.Timestamp], dict | None]"                      # the standing quote at or before T
    prints: "Callable[[pd.Timestamp, pd.Timestamp], list[Print]]"       # every print with start <= t < end; raises NoData
    bars: pd.DataFrame            # the session's official regular-hours 1-minute bars: ts (UTC), high, close
    close: pd.Timestamp           # the session's regular close


def _official(mkt: Market, start: pd.Timestamp, end: pd.Timestamp) -> list[Print]:
    return [p for p in mkt.prints(start, end) if start.value <= p.ns < end.value and official(p)]


def cover(mkt: Market, at: pd.Timestamp) -> dict:
    """A marketable buy live at ``at``: the standing offer when the stock is trading and quoted; else the next official
    print (a halt); else nothing traded again that session: unresolved."""
    q = mkt.quote(at)
    bid, ask = (float(q.get("bid") or 0), float(q.get("ask") or 0)) if q else (0.0, 0.0)
    nxt = _official(mkt, at, at + QUIET)
    if nxt and bid > 0 and ask >= bid:
        return {"px": ask, "at": at, "how": "quote"}
    if nxt:
        return {"px": nxt[0].px, "at": pd.Timestamp(nxt[0].ns, tz="UTC"), "how": "next print (no usable quote)"}
    for m in mkt.bars.ts[mkt.bars.ts >= at.floor("min")].iloc[:5]:
        later = _official(mkt, max(at, m), m + MINUTE)
        if later:
            return {"px": later[0].px, "at": pd.Timestamp(later[0].ns, tz="UTC"), "how": "next print (halt)"}
    return {"px": None, "at": None, "how": "unresolved"}


def outcome(mkt: Market, fill_px: float, fill_at: pd.Timestamp, latency: pd.Timedelta = LATENCY) -> dict:
    """The frozen fade from a fill at ``fill_px`` at ``fill_at``: gross result per share sold, before the locate."""
    from sgt.fast.fade_rule import HOLD, STOP

    end = min(fill_at + HOLD, mkt.close - BEFORE_CLOSE)
    if not fill_px > 0 or fill_at >= end:
        return {"status": "unresolved", "why": "filled at or after the last exit time"}
    level, hit = fill_px * (1 + STOP), None
    b = mkt.bars[(mkt.bars.ts >= fill_at.floor("min")) & (mkt.bars.ts < end)]
    for r in b.itertuples(index=False):
        if r.high < level:
            continue
        hit = next((p for p in _official(mkt, max(fill_at, r.ts), min(end, r.ts + MINUTE))
                    if p.ns > fill_at.value and p.px >= level), None)
        if hit is not None:
            break
    x = cover(mkt, (pd.Timestamp(hit.ns, tz="UTC") if hit is not None else end) + latency)
    if x["px"] is None:
        return {"status": "unresolved", "why": "nothing traded after the cover order", "stop_level": level}
    px = max(x["px"], level) if hit is not None else x["px"]
    reason = "stop" if hit is not None else "60 min" if end == fill_at + HOLD else "close"
    return {"status": "ok", "stop_level": level, "exit": px, "exit_at": x["at"], "exit_how": x["how"], "reason": reason,
            "triggered_by": {"px": hit.px, "at": pd.Timestamp(hit.ns, tz="UTC"), "tape": hit.tape,
                             "conds": "".join(hit.conds)} if hit is not None else None,
            "gross": (fill_px - px) / fill_px}
