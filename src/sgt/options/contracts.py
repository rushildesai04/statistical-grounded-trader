"""Prospective contract selection for the "call substitute" candidate: pure functions, no I/O.

Every number here is OURS (docs/findings/options_arm_plan_2026-12-02.md, Stage 1), fixed before any outcome exists.
The owner's guide supplies no selection rule. The rule uses only what is known at the capture second: the listed
contracts and the underlying's quote. Nothing is chosen afterwards.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

MIN_DAYS, MAX_DAYS = 7, 21          # expiration window in calendar days after the capture day
MONEYNESS = 0.97                    # highest listed strike at or below this share of the underlying mid
QUOTE_MAX_AGE_S = 5.0               # a quote older than this at capture is not used
UNDERLYING_MAX_WIDTH = 0.01         # (ask - bid) / mid above this: the quote cannot place the 97% line
STANDARD_SIZE = 100

# why no contract was selected (each name-session has exactly one outcome)
SELECTED, NO_QUOTE, NO_LIST, NO_EXPIRATION, NO_STRIKE, AMBIGUOUS = (
    "selected", "underlying quote not usable", "contract list incomplete", "no expiration", "no strike", "ambiguous")


@dataclass(frozen=True)
class Contract:
    symbol: str
    underlying: str
    root: str
    kind: str                       # "call" / "put"
    style: str
    strike: float
    expiration: date
    size: int
    status: str
    tradable: bool
    open_interest: int | None = None
    open_interest_date: str | None = None

    @property
    def standard(self) -> bool:
        """A plain 100-share call on its own root: an adjusted contract (other size, other root) is refused."""
        return (self.kind == "call" and self.style == "american" and self.size == STANDARD_SIZE
                and self.root == self.underlying and self.status == "active" and self.tradable)


def parse(rec: object) -> Contract | None:
    """One contract record from the broker's list, strictly: a record with a missing or malformed field is None
    (external bytes: never guessed)."""
    if not isinstance(rec, dict):
        return None
    try:
        oi = rec.get("open_interest")
        c = Contract(symbol=str(rec["symbol"]), underlying=str(rec["underlying_symbol"]), root=str(rec["root_symbol"]),
                     kind=str(rec["type"]), style=str(rec["style"]), strike=float(rec["strike_price"]),
                     expiration=date.fromisoformat(str(rec["expiration_date"])), size=int(str(rec["size"])),
                     status=str(rec["status"]), tradable=rec["tradable"] is True,
                     open_interest=int(str(oi)) if oi not in (None, "") else None,
                     open_interest_date=str(rec["open_interest_date"]) if rec.get("open_interest_date") else None)
    except (KeyError, TypeError, ValueError):
        return None
    if not c.symbol or not (0 < c.strike < 1e7) or len(c.symbol) > 32:
        return None
    return c


def usable_mid(bid: object, ask: object, quoted_at: datetime | None, now: datetime) -> tuple[float | None, str | None]:
    """(mid, None) for a quote the selection may use, else (None, why): two-sided, ask at or above the bid, no wider
    than UNDERLYING_MAX_WIDTH of the mid, and at most QUOTE_MAX_AGE_S old."""
    try:
        b, a = float(bid), float(ask)                                    # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None, "missing"
    if not (b > 0 and a > 0):
        return None, "one-sided"
    if a < b:
        return None, "crossed"
    mid = (a + b) / 2
    if (a - b) / mid > UNDERLYING_MAX_WIDTH:
        return None, "wide"
    if quoted_at is None:
        return None, "no time"
    age = (now - quoted_at).total_seconds()
    if age > QUOTE_MAX_AGE_S or age < -QUOTE_MAX_AGE_S:
        return None, "stale"
    return mid, None


def select(contracts: list[Contract], day: date, mid: float) -> tuple[Contract | None, str]:
    """The one contract for ``day``: among standard calls, the nearest listed expiration 7 to 21 calendar days out,
    then the highest listed strike at or below 97% of ``mid``. (None, reason) when the rule selects nothing. The
    caller passes the WHOLE list (every page); it decides "contract list incomplete" before calling."""
    ok = [c for c in contracts if c.standard and MIN_DAYS <= (c.expiration - day).days <= MAX_DAYS]
    if not ok:
        return None, NO_EXPIRATION
    exp = min(c.expiration for c in ok)
    at = [c for c in ok if c.expiration == exp and c.strike <= MONEYNESS * mid]
    if not at:
        return None, NO_STRIKE
    k = max(c.strike for c in at)
    hit = [c for c in at if c.strike == k]
    return (hit[0], SELECTED) if len(hit) == 1 else (None, AMBIGUOUS)
