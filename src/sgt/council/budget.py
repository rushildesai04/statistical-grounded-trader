"""Ceilings on calls, tokens and dollars, per event and per day, checked BEFORE a call is made.

Owner 2026-12-15: "We just stopped expensive commentary. Do not recreate that problem with a larger council."
"Budget all specialist calls, committee calls, reasoning tokens, tool requests, retries, and context duplication.
Propose explicit per-event and daily ceilings."

A call is reserved at its worst case (the estimated prompt plus the whole output allowance, reasoning included) and
settled to what the provider billed. A reservation that would pass any ceiling is refused and nothing is sent. The
prices are inputs with their own date and source; this module holds no vendor's price.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sgt.council.provider import Request, Response, estimate


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Price:
    """Dollars per million tokens for one model, as read from the vendor's price page on ``as_of``."""
    input_per_m: float
    output_per_m: float
    as_of: str
    source: str

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.input_per_m + output_tokens * self.output_per_m) / 1e6


@dataclass(frozen=True, slots=True)
class Ceilings:
    event_calls: int
    event_tokens: int
    event_usd: float
    day_usd: float
    day_calls: int


@dataclass
class Budget:
    prices: dict[str, Price]
    ceilings: Ceilings
    ledger: list[dict] = field(default_factory=list)

    def _sum(self, key: str, value: str, what: str) -> float:
        return sum(row[what] for row in self.ledger if row[key] == value)

    def reserve(self, event: str, day: str, request: Request) -> dict:
        price = self.prices.get(request.model)
        if price is None:
            raise BudgetExceeded(f"no price on record for model {request.model!r}: a call that cannot be costed is not made")
        tokens = estimate(request.system + request.user) + request.max_output_tokens
        usd = price.cost(estimate(request.system + request.user), request.max_output_tokens)
        c = self.ceilings
        over = [name for name, now, add, cap in (
            ("calls per event", self._sum("event", event, "calls"), 1, c.event_calls),
            ("tokens per event", self._sum("event", event, "tokens"), tokens, c.event_tokens),
            ("dollars per event", self._sum("event", event, "usd"), usd, c.event_usd),
            ("calls per day", self._sum("day", day, "calls"), 1, c.day_calls),
            ("dollars per day", self._sum("day", day, "usd"), usd, c.day_usd)) if now + add > cap]
        if over:
            raise BudgetExceeded(f"{request.role}: over the ceiling on {', '.join(over)}; the call is not made")
        row = {"event": event, "day": day, "role": request.role, "model": request.model, "calls": 1, "tokens": tokens,
               "usd": usd, "settled": False, "latency_s": None, "reasoning_tokens": 0}
        self.ledger.append(row)
        return row

    def settle(self, row: dict, response: Response) -> None:
        """Replace the reservation with what was billed (never more than was reserved is assumed: the bill is used)."""
        price = self.prices[row["model"]]
        row.update(tokens=response.input_tokens + response.output_tokens,
                   usd=price.cost(response.input_tokens, response.output_tokens), settled=True,
                   latency_s=response.latency_s, reasoning_tokens=response.reasoning_tokens, answered_by=response.model)

    def release(self, row: dict) -> None:
        """A call that was never billed (refused, timed out before sending): the reservation is given back and the
        attempt stays on the ledger as a call, so retries are counted."""
        row.update(tokens=0, usd=0.0, settled=True)

    def spent(self, *, event: str | None = None, day: str | None = None) -> dict:
        rows = [r for r in self.ledger if (event is None or r["event"] == event) and (day is None or r["day"] == day)]
        return {"calls": len(rows), "tokens": sum(r["tokens"] for r in rows), "usd": round(sum(r["usd"] for r in rows), 6)}
