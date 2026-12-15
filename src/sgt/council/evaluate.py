"""Scoring every arm on the SAME events, with the entry priced when the decision became available.

Owner 2026-12-15: "Use identical opportunity populations, timestamped information, execution conventions, capital
assumptions, and exposure limits. Include no-trade decisions and opportunity costs." "Price any simulated entry at the
time the decision becomes available, not at the earlier alert price. Expire recommendations when their information or
price conditions are stale." "Do not optimize for win rate or confidence alone."

Every figure here is arithmetic on recorded bars by a tested function; no model computes a price, a result or a
statistic. Results are per unit of capital at one fixed size for every arm and every trade: an arm cannot look better
by taking more risk. A simulated result is a model on minute bars, not a fill.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from sgt.council.council import DECIDED, Result
from sgt.council.schema import LONG, OPERATIONAL, SHORT, Decision

NOT_DECIDED, NOT_A_SIGNAL, STOOD_ASIDE, EXPIRED, LIMIT_MISSED, INVALIDATED, NOT_EXECUTABLE = (
    "no decision", "research assistance, not a signal", "wait / no trade", "expired before a bar traded",
    "limit not reached before expiry", "invalidated at entry", "not executable as modeled")


@dataclass(frozen=True, slots=True)
class Bar:
    ts: datetime                    # the minute's start
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True, slots=True)
class Event:
    id: str
    session: str
    symbol: str
    cutoff: datetime                # the information cutoff every arm shares (the alert's receipt)
    bars: tuple[Bar, ...]           # official minute bars from the cutoff on
    cost_rt: float                  # modeled round-trip cost, as a fraction
    false_assumptions: tuple[str, ...] = ()     # what the record later showed was not so (borrow, halt, size)


@dataclass(frozen=True, slots=True)
class Outcome:
    traded: bool
    why: str
    net: float                      # 0.0 when no trade: the event still counts
    entry_at: datetime | None = None
    entry: float | None = None
    exit_at: datetime | None = None
    exit: float | None = None


def simulate(event: Event, decision: Decision | None) -> Outcome:
    """One decision on one event's bars. Entry: the open of the first bar that STARTS at or after the decision was
    in hand and before it expires (a limit must be reachable inside that bar). Exit: the stop (checked first inside
    each bar, filled at the worse of the level and the bar's open: a gap is paid), the target, else the open of the
    first bar at or after the time exit, else the last close. A decision that assumed something the record shows was
    false is kept apart as not executable."""
    if decision is None:
        return Outcome(False, NOT_DECIDED, 0.0)
    if not decision.is_trade:
        return Outcome(False, STOOD_ASIDE, 0.0)
    if decision.kind != OPERATIONAL:
        return Outcome(False, NOT_A_SIGNAL, 0.0)
    if set(decision.assumptions) & set(event.false_assumptions):
        return Outcome(False, NOT_EXECUTABLE, 0.0)
    side = 1.0 if decision.action == LONG else -1.0
    start = next((i for i, b in enumerate(event.bars) if b.ts >= decision.decided_at), None)
    if start is None or event.bars[start].ts >= decision.expires_at:
        return Outcome(False, EXPIRED, 0.0)
    entry_bar, entry = event.bars[start], event.bars[start].open
    if decision.entry_kind == "limit":
        ok = next((b for b in event.bars[start:] if b.ts < decision.expires_at and
                   (b.low <= decision.entry_limit if side > 0 else b.high >= decision.entry_limit)), None)
        if ok is None:
            return Outcome(False, LIMIT_MISSED, 0.0)
        entry_bar, start = ok, event.bars.index(ok)
        entry = min(ok.open, decision.entry_limit) if side > 0 else max(ok.open, decision.entry_limit)
    if (decision.invalid_above and entry > decision.invalid_above) or (decision.invalid_below and entry < decision.invalid_below):
        return Outcome(False, INVALIDATED, 0.0)
    stop = entry * (1 - side * decision.stop_pct)
    target = entry * (1 + side * decision.target_pct) if decision.target_pct else None
    end = entry_bar.ts + timedelta(minutes=decision.time_exit_minutes)
    exit_px, exit_at = event.bars[-1].close, event.bars[-1].ts
    for b in event.bars[start:]:
        if b.ts >= end:
            exit_px, exit_at = b.open, b.ts
            break
        if (b.low <= stop) if side > 0 else (b.high >= stop):
            exit_px, exit_at = (min(stop, b.open) if side > 0 else max(stop, b.open)), b.ts
            break
        if target is not None and ((b.high >= target) if side > 0 else (b.low <= target)):
            exit_px, exit_at = target, b.ts
            break
    gross = side * (exit_px - entry) / entry
    return Outcome(True, "traded", gross - event.cost_rt, entry_bar.ts, entry, exit_at, exit_px)


def _drawdown(nets: list[float]) -> float:
    peak = total = worst = 0.0
    for x in nets:
        total += x
        peak = max(peak, total)
        worst = min(worst, total - peak)
    return worst


def score(events: list[Event], results: list[Result | Decision | None]) -> dict:
    """One arm over the whole population, in event order. ``results``: per event, a council / agent ``Result``, a bare
    ``Decision`` (the deterministic arm), or None. The headline is the mean net per EVENT (a no-trade is 0), so arms
    with different coverage are compared on the same denominator; per-trade figures are beside it, never instead."""
    if len(events) != len(results):
        raise ValueError("one result per event: every arm is scored on the identical population")
    outs, usd, secs, brier = [], [], [], []
    for e, r in zip(events, results):
        d = r.decision if isinstance(r, Result) and r.status == DECIDED else r if isinstance(r, Decision) else None
        o = simulate(e, d)
        outs.append(o)
        if isinstance(r, Result):
            usd.append(r.usd)
            secs.append(r.latency_s)
        if o.traded and d.probability is not None:
            brier.append((d.probability - (1.0 if o.net > 0 else 0.0)) ** 2)
    nets, traded = [o.net for o in outs], [o.net for o in outs if o.traded]
    why: dict[str, int] = {}
    for o in outs:
        why[o.why] = why.get(o.why, 0) + 1
    return {
        "events": len(events), "trades": len(traded), "coverage": len(traded) / len(events) if events else 0.0,
        "net_per_event": sum(nets) / len(nets) if nets else 0.0,
        "net_per_trade": sum(traded) / len(traded) if traded else None,
        "worst_trade": min(traded) if traded else None,
        "trades_at_or_under_minus_20pct": sum(x <= -0.20 for x in traded),
        "max_drawdown": _drawdown(nets), "outcomes": why,
        "usd_per_event": sum(usd) / len(usd) if usd else 0.0, "usd_total": sum(usd),
        "median_latency_s": sorted(secs)[len(secs) // 2] if secs else None,
        "brier": sum(brier) / len(brier) if brier else None, "brier_n": len(brier),
        "nets": nets,
    }


def opportunity(base: list[float], arm: list[float]) -> dict:
    """What an arm's abstentions and changes cost or saved against the baseline, event by event."""
    return {"baseline_winners_not_taken": sum(b for b, a in zip(base, arm) if b > 0 and a == 0.0),
            "baseline_losers_avoided": -sum(b for b, a in zip(base, arm) if b < 0 and a == 0.0),
            "events_decided_differently": sum(1 for b, a in zip(base, arm) if a != b)}


def paired(arm: list[float], base: list[float], sessions: list[str], *, resamples: int = 10_000, seed: int = 20261215,
           level: float = 0.90) -> dict:
    """Arm minus baseline, per event, with a bootstrap over whole SESSIONS (events of one day move together, so days
    are resampled, not events). Returns the mean difference and the two-sided interval at ``level``."""
    if not (len(arm) == len(base) == len(sessions)) or not arm:
        raise ValueError("the three lists must be the same events, in the same order")
    by: dict[str, list[float]] = {}
    for a, b, s in zip(arm, base, sessions):
        by.setdefault(s, []).append(a - b)
    days, rng, means = list(by.values()), random.Random(seed), []
    for _ in range(resamples):
        pick = [days[rng.randrange(len(days))] for _ in days]
        n = sum(len(d) for d in pick)
        means.append(sum(sum(d) for d in pick) / n)
    means.sort()
    lo, hi = means[int((1 - level) / 2 * resamples)], means[min(resamples - 1, int((1 + level) / 2 * resamples))]
    return {"mean_difference": sum(a - b for a, b in zip(arm, base)) / len(arm), "lower": lo, "upper": hi,
            "sessions": len(days), "events": len(arm), "level": level}
