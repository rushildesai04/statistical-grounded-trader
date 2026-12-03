"""Which market-data entitlements the keys in use actually have (2026-12-02, owner: "prepare the configuration and
acceptance checks so an approved entitlement can be tested promptly").

Read-only: GET requests through the options recorder's bounded client, nothing bought, signed or switched. Stock tape
(SIP), option feed (OPRA) and short locates are SEPARATE entitlements and are checked separately. A check answers
"yes" (the vendor served it), "no" (the vendor refused: 401/403/404), or "unknown" (no answer, or an answer that
cannot show it, such as an empty reply outside the session). "unknown" is never a pass. No option price is printed.

The acceptance criteria an approved entitlement is judged by are fixed BEFORE it is bought, in
docs/findings/locate_feasibility_2026-12-02.md (section "Paid feeds"); this module only measures.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol

from sgt.options.contracts import usable_mid

YES, NO, UNKNOWN = "yes", "no", "unknown"
REFUSED = (401, 403, 404)
PROBE = ("AAPL", "MSFT", "JPM")


class Api(Protocol):
    def get(self, base: str, path: str, **params: object) -> tuple[int, dict | None]: ...


def _when(raw: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def _verdict(status: int, body: dict | None, key: str) -> tuple[str, str]:
    if status in REFUSED:
        return NO, f"HTTP {status}"
    if status != 200 or body is None:
        return UNKNOWN, f"HTTP {status or 'no answer'}"
    return (YES, "") if body.get(key) else (UNKNOWN, "served, empty")


def stock_tape(api: Api, names: list[str], now: datetime) -> list[tuple[str, str, str]]:
    """Full-tape stock data: latest quote, latest trade, bars of the last ten minutes, and how many of ``names`` have
    a quote the option selection could use (two-sided, at most 1% wide, at most 5 s old). (check, answer, detail)."""
    out = []
    s, b = api.get("data", "/v2/stocks/quotes/latest", symbols=",".join(PROBE), feed="sip")
    v, d = _verdict(s, b, "quotes")
    if v == YES:
        ages = [(now - t).total_seconds() for q in b["quotes"].values() if (t := _when(q.get("t")))]
        d = f"newest quote {min(ages):.1f} s old" if ages else "no time stamps"
    out.append(("stock full tape: latest quote", v, d))
    s, b = api.get("data", "/v2/stocks/trades/latest", symbols=",".join(PROBE), feed="sip")
    out.append(("stock full tape: latest trade", *_verdict(s, b, "trades")))
    s, b = api.get("data", "/v2/stocks/bars", symbols=PROBE[0], timeframe="1Min", feed="sip", limit=20,
                   start=(now - timedelta(minutes=10)).astimezone(timezone.utc).isoformat(timespec="seconds"))
    out.append(("stock full tape: bars under 15 minutes old", *_verdict(s, b, "bars")))
    s, b = api.get("data", "/v2/stocks/quotes/latest", symbols=",".join(names), feed="sip")
    v, d = _verdict(s, b, "quotes")
    if v == YES:
        ok = sum(1 for n in names if usable_mid((q := b["quotes"].get(n) or {}).get("bp"), q.get("ap"),
                                                _when(q.get("t")), now)[0] is not None)
        v, d = UNKNOWN if ok == 0 else YES, f"{ok} of {len(names)} names with a usable quote (in session only)"
    out.append(("stock full tape: usable quotes across the model names", v, d))
    return out


def option_feed(api: Api, now: datetime, underlying: str = PROBE[0]) -> list[tuple[str, str, str]]:
    """The exchange option feed (OPRA): latest quote and latest trade of one listed contract. Status and age only."""
    s, b = api.get("trading", "/v2/options/contracts", underlying_symbols=underlying, status="active", limit=1)
    rows = (b or {}).get("option_contracts") or []
    symbol = rows[0].get("symbol") if s == 200 and rows and isinstance(rows[0], dict) else None
    if not symbol:
        return [("option exchange feed", UNKNOWN, f"no contract to ask about (contract list HTTP {s or 'no answer'})")]
    out = []
    for what, path, key in (("latest quote", "/v1beta1/options/quotes/latest", "quotes"),
                            ("latest trade", "/v1beta1/options/trades/latest", "trades")):
        s, b = api.get("data", path, symbols=symbol, feed="opra")
        v, d = _verdict(s, b, key)
        if v == YES:
            t = _when((b[key].get(symbol) or {}).get("t"))
            d = f"{(now - t).total_seconds():.0f} s old" if t else "no time stamp"
        out.append((f"option exchange feed: {what}", v, d))
    return out


def locates(api: Api) -> list[tuple[str, str, str]]:
    """The short-locate QUOTE endpoint (advisory; the vendor's reference says a quote reserves nothing). The locate
    REQUEST endpoint creates a fee and is never called here."""
    s, b = api.get("trading", "/v1/locates/quotes", symbols=PROBE[0])
    if s == 200 and b is not None:
        return [("short locate quotes", YES, "served")]
    return [("short locate quotes", NO if s in REFUSED else UNKNOWN,
             f"HTTP {s or 'no answer'}" + (" (the vendor's reference: not available in paper trading)" if s == 404 else ""))]


def report(api: Api, names: list[str], now: datetime) -> list[str]:
    rows = stock_tape(api, names, now) + option_feed(api, now) + locates(api)
    return [f"{answer.upper():8s}{check}" + (f": {detail}" if detail else "") for check, answer, detail in rows]
