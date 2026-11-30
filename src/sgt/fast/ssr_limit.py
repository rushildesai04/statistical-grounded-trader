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

import pandas as pd

from sgt.decision.intrabar import EXCLUDED_CONDITIONS

VARIANT = "short-ssr-limit-v1"
LATENCY = pd.Timedelta(seconds=1)            # decision -> order live (the baseline's figure; Amendment 1)
STRESS_LATENCY = pd.Timedelta(seconds=5)     # reported, labelled stress; never the result
GOOD_FOR = pd.Timedelta(seconds=60)          # the order's life as registered
CANCEL_LAG = pd.Timedelta(seconds=1)         # Amendment 1: the cancel takes effect this long after it is sent
ROUND_LOT = 100.0
UNITS = 10_000                               # prices are compared in 1/10,000 of a dollar
MAX_PRINTS = 200_000                         # one window's prints, bounded (external data)

# Trade condition codes, from the vendor's own tables per tape (read 2026-11-30, /v2/stocks/meta/conditions/trade).
# The SAME letter means different things on different tapes: "B" is an average-price trade on tapes A and B and a
# bunched (ordinary) trade on tape C, where the average-price code is "W". The reasons follow Amendment 1's list.
_REASONS = {
    "I": "odd lot", "4": "derivatively priced", "W": "average price",
    "Z": "out of sequence", "U": "extended hours, out of sequence", "L": "late report", "T": "extended hours",
    "C": "not regular-way settlement", "N": "not regular-way settlement", "R": "not regular-way settlement",
    "7": "contingent", "V": "contingent", "P": "prior reference price", "H": "price variation",
    "Q": "official open or close", "M": "official open or close",
    "O": "auction print", "5": "auction print", "6": "auction print",
}
_AVERAGE_ON_AB = "B"                          # tapes A and B (and an unknown tape: refused, the stricter reading)
assert EXCLUDED_CONDITIONS <= set(_REASONS), "AS SPECIFIED must refuse every print the official record refuses"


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
    time, a positive price and a positive size is counted and dropped, never guessed."""
    out, bad = [], 0
    for r in rows if isinstance(rows, list) else []:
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
    """A price-setting trade as the official record already reads it (``intrabar.clean_trades``): AS WRITTEN's
    "official trade"."""
    return not (set(p.conds) & EXCLUDED_CONDITIONS)


def ineligible(p: Print) -> str | None:
    """Why this print cannot fill us under AS SPECIFIED, or None when it can."""
    if p.corrected:
        return "corrected"
    for c in p.conds:
        if c in _REASONS:
            return _REASONS[c]
        if c == _AVERAGE_ON_AB and p.tape != "C":
            return "average price"
    return "odd lot" if p.size < ROUND_LOT else None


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
    out = {"variant": VARIANT, "latency_s": latency.total_seconds(), **order}
    if not order["order"]:
        return {**out, "as_written": {"fill": "none"}, "as_specified": {"fill": "none", "fraction": 0.0}}
    prints, bad = parse_prints(rows)
    return {**out, **fills(order, prints, float(shares) if shares is not None else float(usd) / order["limit"]),
            "unreadable_rows": bad}
