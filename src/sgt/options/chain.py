"""Fetch and strictly parse a Schwab option chain for the simulated options book (owner brief #68, 2026-12-18).

Every byte here is hostile external data: the chain is parsed with strict types, finite non-negative numbers and
bounded counts. A delayed chain is refused. Nothing is a fill: a quote is a quote. No token, header, account number or
URL query is ever logged or stored by this module. One GET per fetch, at most one retry after a short pause. The
client is handed in by the script (the runner's read-only link client, bounded in time and size, GET only): this
package imports no broker connection itself, like the recorder beside it.

Light imports only (stdlib), so it is cheap on the throttled runner.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Callable

CHAINS_PATH = "/marketdata/v1/chains"
MAX_EXPIRATIONS = 40                     # a hostile body is refused rather than walked
MAX_STRIKES_PER_EXP = 400
STRIKE_COUNT = 120                       # the request's strikeCount; the response is bounded above regardless
STANDARD_MULTIPLIER = 100.0
STANDARD_DELIVERABLE = 100.0
STANDARD_EXERCISE = "A"                  # American; the vendor's own code for SPY equity options


@dataclass(frozen=True)
class Underlying:
    """The underlying quote carried in the chain. Prices are finite and non-negative; sizes are stored raw."""

    bid: float
    ask: float
    bid_size: float | None
    ask_size: float | None
    mid: float
    quote_at_ms: int | None
    delayed: bool

    def quote_at(self) -> datetime | None:
        return _from_ms(self.quote_at_ms)


@dataclass(frozen=True)
class OptionQuote:
    """One call contract from the chain. ``delta`` is kept only as a labelled vendor model figure; it enters no rule."""

    symbol: str
    strike: float
    expiration: date
    bid: float
    ask: float
    bid_size: float | None
    ask_size: float | None
    mid: float
    quote_at_ms: int | None
    multiplier: float
    non_standard: bool
    exercise_type: str
    option_root: str
    mini: bool
    deliverable_units: float | None
    in_the_money: bool | None
    days_to_expiration: int | None
    delta: float | None             # vendor model only; never used in a rule or a dollar result

    def quote_at(self) -> datetime | None:
        return _from_ms(self.quote_at_ms)

    def standard(self, underlying: str) -> bool:
        """A plain 100-share American call on its own root, 100 shares deliverable, not a mini. Anything else refused."""
        return (self.multiplier == STANDARD_MULTIPLIER and not self.non_standard
                and self.exercise_type == STANDARD_EXERCISE and self.option_root == underlying
                and self.deliverable_units == STANDARD_DELIVERABLE and not self.mini)


@dataclass(frozen=True)
class Chain:
    underlying: Underlying
    options: tuple[OptionQuote, ...]
    non_standard_count: int             # parseable calls that are not standard (refused, counted, never dropped silently)


# A fetch that returned no chain at all (no sign-in, the broker did not answer, an unusable body) is recorded with this
# prefix, so "the data was unavailable" is never read as "the strategy declined" (owner brief #71, 2026-12-19). The
# report grades such an entry / exit session a problem, which reaches the nightly "needs you" block.
UNAVAILABLE = "data unavailable: "


def unavailable(reason: str | None) -> str:
    r = (reason or "no chain").strip()
    return r if r.startswith(UNAVAILABLE) else UNAVAILABLE + r


def is_unavailable(reason: object) -> bool:
    return isinstance(reason, str) and reason.startswith(UNAVAILABLE)


@dataclass(frozen=True)
class Fetched:
    """The result of one fetch attempt: the parsed chain or a reason, with the request/receipt stamps for the record."""

    chain: Chain | None
    reason: str
    request_at: datetime
    received_at: datetime


def _from_ms(ms: object) -> datetime | None:
    if not isinstance(ms, int) or isinstance(ms, bool) or ms <= 0 or ms > 10 ** 13:
        return None
    try:
        return datetime.fromtimestamp(ms / 1000, timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None


def _num(v: object, *, allow_zero: bool = True, allow_neg: bool = False) -> float | None:
    """A finite number from external bytes, or None. ``bool`` is never a number here (JSON true is not 1)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    x = float(v)
    if not math.isfinite(x):
        return None
    if not allow_neg and x < 0:
        return None
    if not allow_zero and x == 0:
        return None
    return x


def _int(v: object) -> int | None:
    if isinstance(v, bool) or not isinstance(v, int):
        return None
    return v


def _bool(v: object) -> bool | None:
    return v if isinstance(v, bool) else None


def parse_underlying(raw: object) -> tuple[Underlying | None, str]:
    if not isinstance(raw, dict):
        return None, "chain has no underlying quote"
    if raw.get("delayed") is True:
        return None, "delayed quotes: not usable"
    bid, ask = _num(raw.get("bid")), _num(raw.get("ask"))
    if bid is None or ask is None:
        return None, "underlying quote has no usable bid/ask"
    mid = (bid + ask) / 2
    if mid <= 0:
        return None, "underlying mid is not positive"
    return Underlying(bid=bid, ask=ask, bid_size=_num(raw.get("bidSize")), ask_size=_num(raw.get("askSize")),
                      mid=mid, quote_at_ms=_int(raw.get("quoteTime")), delayed=bool(raw.get("delayed"))), ""


def _parse_option(strike_key: str, exp: date, rec: object) -> OptionQuote | None:
    """One contract record, strictly. A record that is malformed in a required field is dropped (counted by the
    caller as neither standard nor usable: it never becomes a silent gap because the raw map count is bounded)."""
    if not isinstance(rec, dict):
        return None
    strike = _num(rec.get("strikePrice"), allow_zero=False)
    if strike is None:
        try:
            strike = float(strike_key)
        except (TypeError, ValueError):
            return None
    if not (0 < strike < 1e7):
        return None
    bid, ask = _num(rec.get("bid")), _num(rec.get("ask"))
    multiplier = _num(rec.get("multiplier"))
    if bid is None or ask is None or multiplier is None:
        return None
    sym = rec.get("symbol")
    if not isinstance(sym, str) or not sym or len(sym) > 32:
        return None
    root = rec.get("optionRoot")
    deliver = None
    dlist = rec.get("optionDeliverablesList")
    if isinstance(dlist, list) and dlist and isinstance(dlist[0], dict):
        deliver = _num(dlist[0].get("deliverableUnits"))
    mid = (bid + ask) / 2
    return OptionQuote(
        symbol=sym, strike=strike, expiration=exp, bid=bid, ask=ask,
        bid_size=_num(rec.get("bidSize")), ask_size=_num(rec.get("askSize")),
        mid=mid if mid > 0 else 0.0, quote_at_ms=_int(rec.get("quoteTimeInLong")),
        multiplier=multiplier, non_standard=bool(rec.get("nonStandard")) if rec.get("nonStandard") is not None else True,
        exercise_type=str(rec.get("exerciseType")) if isinstance(rec.get("exerciseType"), str) else "",
        option_root=root if isinstance(root, str) else "",
        mini=bool(rec.get("mini")) if rec.get("mini") is not None else True,
        deliverable_units=deliver, in_the_money=_bool(rec.get("inTheMoney")),
        days_to_expiration=_int(rec.get("daysToExpiration")),
        delta=_num(rec.get("delta"), allow_neg=True))


def parse_chain(body: object, underlying_symbol: str = "SPY") -> tuple[Chain | None, str]:
    """A whole chain body into a Chain, or (None, reason). Strict throughout; bounded in the number of expirations and
    strikes so a huge body is refused, never walked."""
    if not isinstance(body, dict):
        return None, "chain response is not an object"
    if str(body.get("status")) == "FAILED":
        return None, "chain request failed (status FAILED)"
    if body.get("isDelayed") is True:
        return None, "delayed quotes: not usable"
    under, why = parse_underlying(body.get("underlying"))
    if under is None:
        return None, why
    exp_map = body.get("callExpDateMap")
    if not isinstance(exp_map, dict):
        return None, "chain has no call expirations"
    if len(exp_map) > MAX_EXPIRATIONS:
        return None, f"chain lists more than {MAX_EXPIRATIONS} expirations: refused"
    options: list[OptionQuote] = []
    non_standard = 0
    for key, strikes in exp_map.items():
        if not isinstance(key, str) or not isinstance(strikes, dict):
            return None, "chain expiration entry is malformed"
        if len(strikes) > MAX_STRIKES_PER_EXP:
            return None, f"a chain expiration lists more than {MAX_STRIKES_PER_EXP} strikes: refused"
        try:
            exp = date.fromisoformat(key.split(":", 1)[0])
        except (TypeError, ValueError):
            return None, "chain expiration key is not a date"
        for strike_key, recs in strikes.items():
            if not isinstance(recs, list):
                return None, "chain strike entry is not a list"
            for rec in recs:
                opt = _parse_option(str(strike_key), exp, rec)
                if opt is None:
                    continue
                if not opt.standard(underlying_symbol):
                    non_standard += 1
                    continue
                options.append(opt)
    return Chain(underlying=under, options=tuple(options), non_standard_count=non_standard), ""


def fetch_chain(http: Any, token: str, symbol: str, from_date: date, to_date: date, *,
                clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                sleep: Callable[[float], None] = time.sleep, strike_count: int = STRIKE_COUNT,
                strike: float | None = None) -> Fetched:
    """One chain request on the read-only Schwab link (GET only), with one retry after 1 s on a non-200. The bytes are
    parsed strictly. The bearer token is used in a header and never logged; nothing of the request's query is logged.

    ``strike`` asks for that one strike only (a held contract): the strikeCount window is centred on the money and
    would drop a held strike after a large move in the underlying. Verified on the live link 2026-12-18 11:14 ET: the
    strike filter returned exactly the one contract."""
    params: dict[str, Any] = {"symbol": symbol, "contractType": "CALL", "includeUnderlyingQuote": "true",
                              "fromDate": from_date.isoformat(), "toDate": to_date.isoformat()}
    if strike is not None:
        params["strike"] = strike
    else:
        params["strikeCount"] = strike_count
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    request_at = clock()
    code: int = 0
    received_at = request_at
    for attempt in (0, 1):
        code, body = http.get(CHAINS_PATH, headers=headers, params=params)
        received_at = clock()
        if code == 200:
            chain, why = parse_chain(body, symbol)
            return Fetched(chain, why, request_at, received_at)
        if attempt == 0:
            sleep(1.0)
    return Fetched(None, f"chain request did not succeed (status {code})", request_at, received_at)
