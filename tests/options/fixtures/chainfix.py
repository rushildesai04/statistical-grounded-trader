"""Build a Schwab option-chain response body with invented numbers, in the shape observed on 2026-12-18. Every value
is fabricated; nothing here is real account data or a real quote."""
from __future__ import annotations

from datetime import datetime, timezone


def ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def underlying(*, bid: float = 719.95, ask: float = 720.05, bid_size: float = 10, ask_size: float = 12,
               quote_ms: int | None = None, delayed: bool = False) -> dict:
    q = quote_ms if quote_ms is not None else ms(datetime(2027, 1, 6, 20, 55, tzinfo=timezone.utc))
    mid = (bid + ask) / 2
    return {"bid": bid, "ask": ask, "bidSize": bid_size, "askSize": ask_size, "last": mid, "mark": mid,
            "delayed": delayed, "quoteTime": q, "tradeTime": q}


def option(strike: float, exp: str, *, bid: float = 12.0, ask: float = 12.4, bid_size: float = 25, ask_size: float = 30,
           quote_ms: int | None = None, multiplier: float = 100.0, non_standard: bool = False, exercise: str = "A",
           root: str = "SPY", mini: bool = False, deliverable: float = 100.0, delta: float = 0.52,
           dte: int = 28, itm: bool = False, symbol: str | None = None) -> dict:
    q = quote_ms if quote_ms is not None else ms(datetime(2027, 1, 6, 20, 55, tzinfo=timezone.utc))
    sym = symbol or f"SPY   {exp.replace('-', '')[2:]}C{int(strike * 1000):08d}"
    mid = (bid + ask) / 2
    return {"symbol": sym, "bid": bid, "ask": ask, "bidSize": bid_size, "askSize": ask_size, "last": mid, "mark": mid,
            "totalVolume": 120, "openInterest": 800, "delta": delta, "volatility": 18.5, "daysToExpiration": dte,
            "multiplier": multiplier, "nonStandard": non_standard, "expirationType": "S", "exerciseType": exercise,
            "settlementType": "P", "inTheMoney": itm, "mini": mini, "optionRoot": root,
            "optionDeliverablesList": [{"symbol": "SPY", "assetType": "EQUITY", "deliverableUnits": deliverable}],
            "quoteTimeInLong": q, "tradeTimeInLong": q, "expirationDate": exp + "T00:00:00.000+00:00",
            "lastTradingDay": q, "exchangeName": "OPR"}


def body(underlying_q: dict, exp_map: dict, *, status: str = "SUCCESS", is_delayed: bool = False) -> dict:
    """``exp_map``: {"YYYY-MM-DD" or "YYYY-MM-DD:<days>": {strike_float: option-or-[options]}}."""
    callmap: dict = {}
    for key, strikes in exp_map.items():
        k = key if ":" in key else f"{key}:28"
        callmap[k] = {f"{s:.1f}": (recs if isinstance(recs, list) else [recs]) for s, recs in strikes.items()}
    return {"status": status, "isDelayed": is_delayed, "underlying": underlying_q, "callExpDateMap": callmap}
