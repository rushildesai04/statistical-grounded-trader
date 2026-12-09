"""Estimated costs of a LIVE alert trade (2026-11-16), so a live estimate is quoted after costs like its official result.

Until the 20:40 ET settle a trade is known only by the listener's prices. Every text and page showed that estimate
BEFORE costs, so a day read better live than it settled (review 2026-11-14: Friday read -$100 live and settled lower).
The official result charges the gapper round-trip spread at the entry (``GAPPER_COST_MODEL`` with its time-of-day
multipliers) plus a locate fee on shorts; the same model is applied here to the live entry time and price. Pure: no
network, no database. The official number still replaces the estimate at the settle (official prices, same model).

The components (``parts``). The model is a spread model and nothing else: half the modeled spread paid at the entry,
half at the exit (each the price bucket's half-spread x the time-of-day multiplier, as a fraction of the entry
price), plus the locate fee on a short. It holds no commission and no other fee.

Owner 2026-12-09 (``OFFER_RULE``): "Offer-based entry already incorporates buying at the ask; do not deduct the same
modeled entry spread again. Preserve legitimate exit costs and fees." A live paper long priced from the offer
(``long_book.price_entry``, long-offer-entry-v1) has paid its entry spread in its entry price, so its estimate is
charged the EXIT half only. Which rule a trade's estimate follows is written on its row when it is booked
(``long_trades.cost_rule``) and never inferred later: a row without it is charged the round trip, exactly as it was
when its texts went out (every short, every long booked at its signal price, and the longs priced from the offer on
2026-12-09 before this correction ran). The registered replay and the execution model never read this module's
offer rule: the settle charges its own cost on official prices, unchanged.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sgt.brokers.costs import GAPPER_COST_MODEL, GAPPER_OPEN_HOUR_MULT, GAPPER_REST_MULT
from sgt.decision.features import CostModelAdapter

LOCATE = 0.005                                     # shorts: the locate fee the official fade result charges
OFFER_RULE = "long-offer-cost-v1 2026-12-09"       # long_trades.cost_rule: entry priced at the offer, exit half only
_MODEL = CostModelAdapter(GAPPER_COST_MODEL, tag="gapper", open_hour_mult=GAPPER_OPEN_HOUR_MULT,
                          rest_mult=GAPPER_REST_MULT)


def _when(at) -> datetime | None:
    if isinstance(at, datetime):
        ts = at
    elif isinstance(at, str) and at:
        try:
            ts = datetime.fromisoformat(at)
        except ValueError:
            return None
    else:
        return None
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)


def entry_paid(rule) -> bool:
    """Does this row's cost rule say the entry spread is already in its entry price (``OFFER_RULE``)? Any other
    value, and none, is the round trip."""
    return str(rule or "").split(" ")[0] == OFFER_RULE.split(" ")[0]


def parts(side: str, symbol: str | None, at, price) -> dict | None:
    """The modeled cost by component, each a fraction of the entry price: ``{"entry": half the modeled spread, paid
    going in; "exit": the other half, paid going out; "locate": the short's locate fee, else 0.0}``. None when there
    is no positive entry price (no estimate can be quoted)."""
    try:
        px = float(price)
    except (TypeError, ValueError):
        return None
    if not px > 0:
        return None
    ts = _when(at)
    rt = _MODEL.round_trip(symbol or "", ts, px)[0]
    if ts is None:                                 # no usable entry time: the widest spread of the day, never the cheapest
        rt *= max(GAPPER_OPEN_HOUR_MULT, GAPPER_REST_MULT)
    return {"entry": rt / 2, "exit": rt / 2, "locate": LOCATE if side == "short" else 0.0}


def cost(side: str, symbol: str | None, at, price, rule=None) -> float | None:
    """Estimated cost of the whole trade as a fraction of the entry: round-trip spread at (entry time, entry price),
    plus the locate fee for a short. ``rule``: the row's ``cost_rule``; under ``OFFER_RULE`` the entry half is left
    out (it is in the entry price). None when there is no positive entry price (no estimate can be quoted)."""
    p = parts(side, symbol, at, price)
    if p is None:
        return None
    return (0.0 if entry_paid(rule) else p["entry"]) + p["exit"] + p["locate"]


def net(side: str, symbol: str | None, at, entry, exit_px, rule=None) -> float | None:
    """Live estimate of a trade's return AFTER estimated costs; None without both prices. ``rule``: as ``cost``."""
    c = cost(side, symbol, at, entry, rule)
    try:
        a, b = float(entry), float(exit_px)
    except (TypeError, ValueError):
        return None
    if c is None or not b > 0:
        return None
    return ((a - b) / a if side == "short" else b / a - 1) - c
