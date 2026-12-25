"""Short-sale restriction state of a stock, derived from official daily bars (2026-12-25, record only).

The rule (SEC Rule 201): once a stock trades 10% or more below the previous day's close, short sales may only
execute above the national best bid for the rest of that day AND the whole next day. A short seller who sells at
the bid is therefore not executable while it is in force.

DERIVED, not the listing market's own notice: the trigger is read from the consolidated daily low against the prior
close on unadjusted bars. A split or a large distribution between the two days, or a low set by a print the listing
market does not count, makes this wrong; so the answer is evidence for a record and an input to a refusal, never a
permission. Today's part is as old as the bars: the free plan serves the official tape 15 minutes late.
"""
from __future__ import annotations

import math
from typing import Any

from sgt.fast import exact_price

TRIGGER = 0.10
CARRIED, TODAY, OFF, UNKNOWN = "carried", "today", "off", "unknown"


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(v) and v > 0 else None


def _hit(low: float | None, prior_close: float | None) -> bool | None:
    if low is None or prior_close is None:
        return None
    # the repo's one exact comparison for this test (decimal levels: a float product can sit a hair off the cent)
    return bool(exact_price.decimal_price_test(prior_close, low))


def state(days: list[dict], session: str) -> dict:
    """``days``: daily bars as served ({"d": "YYYY-MM-DD", "l": low, "c": close}), any order, hostile bytes.
    ``session``: the day asked about. Returns {"ssr": carried | today | off | unknown, "ssr_note": why}.

    carried = triggered on the previous session (in force all of ``session``); today = triggered in ``session`` as
    far as its bar shows; off = neither, with both days readable; unknown = a needed bar is missing."""
    bars: dict[str, tuple[float | None, float | None]] = {}
    for b in days[:30] if isinstance(days, list) else []:
        if isinstance(b, dict) and isinstance(b.get("d"), str) and len(b["d"]) == 10:
            bars[b["d"]] = (_num(b.get("l")), _num(b.get("c")))
    before = sorted(d for d in bars if d < session)
    if len(before) < 1:
        return {"ssr": UNKNOWN, "ssr_note": "no earlier daily bar"}
    prev = before[-1]
    carried = _hit(bars[prev][0], bars[before[-2]][1]) if len(before) >= 2 else None
    if carried:
        return {"ssr": CARRIED, "ssr_note": f"low of {prev} was 10% or more under the close before it"}
    today = _hit(bars[session][0], bars[prev][1]) if session in bars else None
    if today:
        return {"ssr": TODAY, "ssr_note": "today's low is 10% or more under the previous close"}
    if carried is None:
        return {"ssr": UNKNOWN, "ssr_note": "the previous session's trigger cannot be read"}
    if today is None:
        return {"ssr": UNKNOWN, "ssr_note": "not carried over; today's official low is not served yet"}
    return {"ssr": OFF, "ssr_note": "no trigger in the daily bars (today's bar is at least 15 minutes old)"}
