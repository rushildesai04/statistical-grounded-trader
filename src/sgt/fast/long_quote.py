"""What one exchange was offering when a long was booked (owner 2026-11-25).

"Preserve the registered candle-close entry reference, but add a separately labeled live executable-price estimate
using current bid/ask quotes, quote age, displayed liquidity and slippage. Do not substitute last trade for a
guaranteed execution price."

What the live book CAN read in time is the free feed's standing quote: the best bid and offer of ONE exchange (IEX).
The national best bid and offer is on the official feed, which refuses data younger than about 15 minutes. So the
live figure is a BOUND, and is labelled as one:
- the exchange's offer is at or above the national best offer (the national best is the lowest offer of all
  exchanges, this one included), so a market buy of the shares shown there costs AT MOST that price;
- it is not an estimate of the fill. In thin stocks one exchange's quote can be far wider than the national quote
  (2026-11-25 14:09 ET: FCUV 4.40 x 5.67 on IEX with the last trade at 5.17).
The official quote standing at the booking instant is read later, by the nightly execution ledger
(``entry_quote`` on a long's row, ``scripts/exec_ledger.py``), and reported beside the reference.

``venue`` decides nothing: the booking, its registered reference price, the stop and the target are untouched.
The quote is external data: read strictly, bounded, and anything unexpected becomes a note, never a number.
Pure apart from the ``read`` callable it is handed.

Owner 2026-12-09 (``PRICE_RULE``, ``offer``): "Price new live-paper long entries from the contemporaneous offer.
Preserve the signal/reference price separately. Record quote source, timestamp, age, and displayed size. ... Do not
assume the full order fills at the best offer when size is insufficient. Missing, stale, or unusable quotes need an
explicit unpriceable status. Do not substitute the old candle close." So since this version the same quote also
PRICES the live paper long (``sgt.fast.long_book.price_entry``): ``offer`` says whether the quote is usable, by
criteria named here, and hands back the offer with its source, time, age and displayed size. It is still one
exchange's offer and still not a fill: the price a market buy of the shares SHOWN would cost at most. Shares beyond
the displayed size are not priced. The registered replay and the execution model never read any of this.
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Callable

import pandas as pd

from sgt.fast import live_feed
from sgt.fast.fade_rule import ET

VENUE = live_feed.label("venue")         # "IEX (one exchange)" on the free feed (the one setting, 2026-12-10)
NOTE_MAX = 120
Reader = Callable[[str], dict]      # symbol -> {"bid", "ask", "bid_size", "ask_size", "at"} or {"why": "..."}


def _price(x) -> float | None:
    ok = isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0
    return float(x) if ok else None


def _size(x) -> float | None:
    ok = isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x >= 0
    return float(x) if ok else None


# ---- the offer that prices a live paper long (owner 2026-12-09) --------------------------------------------------
PRICE_RULE = "long-offer-entry-v1 2026-12-09"
# A quote is usable for pricing when ALL of these hold; each failure is a stated reason, never a fallback price:
#   it was read (a reader exists, the request answered, the answer is a quote);
#   it shows an offer above zero, and no bid above that offer (a crossed quote is not a market);
#   it carries a time with a zone, not later than the booking by more than CLOCK_SLACK_S;
#   it is at most MAX_AGE_S old when it is read (see the note on MAX_AGE_S below);
#   it shows at least one share on offer.
# MAX_AGE_S is an INTERIM LIMIT decided by the owner on 2026-12-09 ("interim 60-second quote limit"; decision D1 of
# docs/findings/long_offer_entry_corrections_2026-12-09.md, section 2.4, alternative A: one candle, the unit the signal
# is built from). Until that decision it was 90 s, a number inherited from the live reader's bound for a last TRADE
# (fade_live STALE_QUOTE) and never decided for a quote; rows priced before the deploy of this change were admitted
# under 90 s, and every pricing record written since carries ``age_limit_s``. What it measures: the time between the
# quote's own stamp and our read of it. The quote is fetched at the booking and never cached, so that is how long the
# exchange's top of book had stood unchanged (plus any difference between its clock and ours), not how long ago we
# fetched it. What it cannot show: whether the wider market has moved away from a quote one thin exchange has left
# standing. It is never tuned from what the longs it admits go on to return; its review is by quote counts only
# (the same section: after 30 offer-check decisions, the age distribution and what 60 s, 90 s and "stamped after the
# candle's close" would each have refused).
MAX_AGE_S, CLOCK_SLACK_S = 60.0, 5.0
SOURCE = live_feed.label("quote")        # "IEX standing quote (one exchange, free feed)" on the free feed


def once(read: Reader | None) -> Reader | None:
    """``read`` asked at most ONCE per symbol: the quote that prices a long is the quote its record shows. Never
    raises (a failed read is a "why")."""
    if read is None:
        return None
    got: dict[str, dict] = {}

    def book(symbol: str) -> dict:
        if symbol not in got:
            try:
                got[symbol] = read(symbol)
            except Exception as exc:  # noqa: BLE001 - external read: its failure is a reason, never a price
                got[symbol] = {"why": f"quote read failed ({type(exc).__name__})"}
        return got[symbol]
    return book


def offer(read: Reader | None, symbol: str, now: datetime) -> dict:
    """The offer a live paper long is priced from: ``{"px", "size", "at", "age_s", "bid", "bid_size", "source"}``
    when the quote is usable (criteria above), else ``{"why": ...}`` with whatever of the quote could be read beside
    it (for the record). Never raises, never returns a price together with a "why"."""
    if read is None:
        return {"why": "no quote reader"}
    try:
        q = read(symbol)
    except Exception as exc:  # noqa: BLE001 - external read
        return {"why": f"quote read failed ({type(exc).__name__})"}
    if not isinstance(q, dict):
        return {"why": "no quote to read"}
    if q.get("why"):
        return {"why": str(q["why"])[:NOTE_MAX]}
    ask, bid, size = _price(q.get("ask")), _price(q.get("bid")), _size(q.get("ask_size"))
    seen = {"source": SOURCE, "ask": ask, "ask_size": size, "bid": bid, "bid_size": _size(q.get("bid_size"))}
    # 2026-12-10 (feed provenance): the exchange code the vendor put on each side of this quote, when it gave one.
    # It is what the answer itself says about its source; a label, never a criterion.
    seen.update({k: str(q[k])[:4] for k in ("ask_exchange", "bid_exchange") if isinstance(q.get(k), str) and q[k]})
    try:
        at = pd.Timestamp(str(q.get("at")))
        if at.tzinfo is None or pd.isna(at):
            return {"why": "the quote carries no time", **seen}
        age = (pd.Timestamp(now) - at).total_seconds()
    except (ValueError, TypeError):
        return {"why": "the quote carries no time", **seen}
    seen.update(at=at.isoformat(), age_s=round(max(0.0, age), 1))
    if ask is None:
        return {"why": "the exchange shows no offer", **seen}
    if bid is not None and bid > ask:
        return {"why": "crossed quote (bid above the offer)", **seen}
    if age < -CLOCK_SLACK_S:
        return {"why": f"the quote's time is {-age:.0f} s after the booking (clock disagreement)", **seen}
    if age > MAX_AGE_S:
        return {"why": f"the quote was {age:.0f} s old (interim limit {MAX_AGE_S:.0f} s)", **seen}
    if size is None or size < 1:
        return {"why": "the offer shows no shares", **seen}
    return {"px": ask, "size": size, "at": seen["at"], "age_s": seen["age_s"], "bid": bid, "bid_size": seen["bid_size"],
            "source": SOURCE, **{k: seen[k] for k in ("ask_exchange", "bid_exchange") if k in seen}}


def venue(read: Reader | None, symbol: str, booked: float, now: datetime, shares: float | None = None) -> dict:
    """The exchange's quote at the booking, as fields for the long's ``entry_ref``; ``venue_note`` alone when there is
    no usable offer. Never raises."""
    if read is None:
        return {}
    try:
        q = read(symbol)
    except Exception as exc:  # noqa: BLE001 - evidence only; the long is already booked
        return {"venue_note": f"quote read failed ({type(exc).__name__})"}
    if not isinstance(q, dict):
        return {"venue_note": "no quote to read"}
    if q.get("why"):
        return {"venue_note": str(q["why"])[:NOTE_MAX]}
    ask, bid = _price(q.get("ask")), _price(q.get("bid"))
    if ask is None:
        return {"venue_note": "the exchange shows no offer"}
    if bid is not None and bid > ask:
        return {"venue_note": "crossed quote (bid above the offer): not used"}
    try:
        at = pd.Timestamp(str(q.get("at")))
        if at.tzinfo is None or pd.isna(at):
            return {"venue_note": "the quote carries no time"}
        age = (pd.Timestamp(now) - at).total_seconds()
    except (ValueError, TypeError):
        return {"venue_note": "the quote carries no time"}
    if not _price(booked):
        return {"venue_note": "no booked price to compare with"}
    ask_size = _size(q.get("ask_size"))
    out = {"venue": VENUE, "venue_ask": ask, "venue_ask_size": ask_size, "venue_bid": bid,
           "venue_bid_size": _size(q.get("bid_size")), "venue_at": at.isoformat(),
           "venue_age_s": round(max(0.0, age), 1), "venue_ask_vs_booked": round(ask / float(booked) - 1, 5)}
    if bid is not None:
        out["venue_width"] = round((ask - bid) / ((ask + bid) / 2), 5)
    if shares is not None and _price(shares) and ask_size is not None:
        out.update(order_shares=round(float(shares), 1), venue_covers_order=bool(ask_size >= float(shares)))
    return out


def venue_line(ref: dict) -> str:
    """The part of the LONG IN card's reference line about the exchange's offer ("" when there is none to show)."""
    if not ref.get("venue_ask"):
        return ""
    size = ref.get("venue_ask_size")
    shown = f" x {size:,.0f}" if size is not None else ""
    at = pd.Timestamp(ref["venue_at"]).tz_convert(ET)
    line = (f" IEX offer ${ref['venue_ask']:.2f}{shown} at {at:%H:%M:%S} ({ref['venue_age_s']:.0f} s old, "
            f"{ref['venue_ask_vs_booked']:+.1%} vs booked): one exchange's offer, the most a market buy of those shares "
            f"would cost, not a fill")
    if ref.get("venue_covers_order") is False:
        line += f"; it shows fewer shares than the order ({ref['order_shares']:,.0f})"
    return line + "."
