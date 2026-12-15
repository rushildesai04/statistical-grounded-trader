"""The decision an agent or a council must return to count as a trading signal.

Owner 2026-12-15: "The council must output more than a persuasive essay. Specify: long, short, wait, or no trade;
decision timestamp and information cutoff; proposed horizon and conditions invalidating the thesis; entry and exit
policy, with explicit execution assumptions; evidence references, missing inputs, and uncertainty; recommendation
expiry. If it cannot produce an operationally defined decision, classify it as research assistance, not a trading
signal." "Separate fundamental trade selection from risk appetite."

What the model supplies is parsed strictly: an unknown key is an error, so a size, a leverage or a weight can never
ride in. The three times (cutoff, decided, expiry) are set by the harness from its own clock, never by the model.
Numbers here are bounds and labels; pricing, sizing, accounting and statistics stay in tested tools.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

LONG, SHORT, WAIT, NO_TRADE = "long", "short", "wait", "no_trade"
ACTIONS, TRADES = (LONG, SHORT, WAIT, NO_TRADE), (LONG, SHORT)
ENTRY_KINDS = ("at_available_quote", "limit")
# what a simulated entry takes for granted; the record can later show an assumption was false ("not executable as modeled")
ASSUMPTIONS = ("borrow_available", "displayed_size_covers_order", "not_halted", "quote_is_consolidated")
OPERATIONAL, RESEARCH_ONLY = "operational decision", "research assistance (not a trading signal)"
MAX_LIST, MAX_TEXT = 8, 400
MAX_HORIZON_MIN, MAX_VALID_MIN = 5 * 390, 390
_KEYS = {"action", "horizon_minutes", "valid_minutes", "invalidation", "invalid_above", "invalid_below", "entry",
         "exit", "assumptions", "evidence", "missing", "probability", "rationale"}
_SIZING = {"size", "weight", "leverage", "notional", "shares", "quantity", "exposure", "allocation", "risk"}


class DecisionError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Decision:
    action: str
    symbol: str
    info_cutoff: datetime               # nothing observed after this was in the evidence
    decided_at: datetime                # when the answer was in hand: the earliest moment anything can act on it
    expires_at: datetime                # after this the recommendation is void, whatever the price does
    horizon_minutes: int | None
    invalidation: tuple[str, ...]
    invalid_above: float | None
    invalid_below: float | None
    entry_kind: str | None
    entry_limit: float | None
    stop_pct: float | None
    time_exit_minutes: int | None
    target_pct: float | None
    assumptions: tuple[str, ...]
    evidence: tuple[str, ...]
    missing: tuple[str, ...]
    probability: float | None           # P(net result > 0) of a trade as specified; scored for calibration only
    rationale: str

    @property
    def is_trade(self) -> bool:
        return self.action in TRADES

    @property
    def kind(self) -> str:
        """A trade is a signal only when every operational field is present; anything less is research assistance."""
        if not self.is_trade:
            return OPERATIONAL                       # "wait" and "no trade" are complete as they are
        whole = (self.horizon_minutes and self.entry_kind and self.stop_pct and self.time_exit_minutes
                 and self.evidence and (self.entry_kind != "limit" or self.entry_limit))
        return OPERATIONAL if whole else RESEARCH_ONLY


def _num(raw: dict, key: str, lo: float, hi: float, whole: bool = False):
    v = raw.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
        raise DecisionError(f"{key}: {v!r} is not a number from {lo} to {hi}")
    if whole and int(v) != v:
        raise DecisionError(f"{key}: {v!r} is not a whole number")
    return int(v) if whole else float(v)


def _texts(raw: dict, key: str) -> tuple[str, ...]:
    v = raw.get(key) or []
    if not isinstance(v, list) or len(v) > MAX_LIST or not all(isinstance(x, str) for x in v):
        raise DecisionError(f"{key}: a list of at most {MAX_LIST} strings")
    return tuple(x[:MAX_TEXT] for x in v)


def _block(raw: dict, key: str, allowed: set[str]) -> dict:
    v = raw.get(key) or {}
    if not isinstance(v, dict) or set(v) - allowed:
        raise DecisionError(f"{key}: an object with only {sorted(allowed)}")
    return v


def parse(raw: object, *, symbol: str, info_cutoff: datetime, decided_at: datetime, known_evidence: frozenset[str]) -> Decision:
    """Validate what a model returned and stamp the harness's own times on it. ``known_evidence``: the ids of the
    pack the model was given; a reference to anything else is an error (an invented or a future source)."""
    if not isinstance(raw, dict):
        raise DecisionError("the answer is not an object")
    if info_cutoff.tzinfo is None or decided_at.tzinfo is None or decided_at < info_cutoff:
        raise DecisionError("the cutoff and the decision time need time zones, the decision at or after the cutoff")
    extra = set(raw) - _KEYS
    if extra & _SIZING:
        raise DecisionError(f"{sorted(extra & _SIZING)}: sizing is not the council's to give; it is set by fixed rules")
    if extra:
        raise DecisionError(f"unknown field(s) {sorted(extra)}")
    action = raw.get("action")
    if action not in ACTIONS:
        raise DecisionError(f"action {action!r} is not one of {ACTIONS}")
    entry, exit_ = _block(raw, "entry", {"kind", "limit"}), _block(raw, "exit", {"stop_pct", "time_exit_minutes", "target_pct"})
    ek = entry.get("kind")
    if ek is not None and ek not in ENTRY_KINDS:
        raise DecisionError(f"entry.kind {ek!r} is not one of {ENTRY_KINDS}")
    assumptions = _texts(raw, "assumptions")
    if set(assumptions) - set(ASSUMPTIONS):
        raise DecisionError(f"assumptions: only {ASSUMPTIONS}")
    evidence = _texts(raw, "evidence")
    if set(evidence) - known_evidence:
        raise DecisionError(f"evidence {sorted(set(evidence) - known_evidence)} is not in the pack that was given")
    valid = _num(raw, "valid_minutes", 1, MAX_VALID_MIN, whole=True) or 1
    rationale = raw.get("rationale") or ""
    if not isinstance(rationale, str):
        raise DecisionError("rationale: a string")
    return Decision(
        action=action, symbol=symbol, info_cutoff=info_cutoff, decided_at=decided_at,
        expires_at=decided_at + timedelta(minutes=valid),
        horizon_minutes=_num(raw, "horizon_minutes", 1, MAX_HORIZON_MIN, whole=True),
        invalidation=_texts(raw, "invalidation"),
        invalid_above=_num(raw, "invalid_above", 0.0001, 1e6), invalid_below=_num(raw, "invalid_below", 0.0001, 1e6),
        entry_kind=ek, entry_limit=_num(entry, "limit", 0.0001, 1e6),
        stop_pct=_num(exit_, "stop_pct", 0.001, 0.5), time_exit_minutes=_num(exit_, "time_exit_minutes", 1, MAX_HORIZON_MIN, whole=True),
        target_pct=_num(exit_, "target_pct", 0.001, 5.0),
        assumptions=assumptions, evidence=evidence, missing=_texts(raw, "missing"),
        probability=_num(raw, "probability", 0.0, 1.0), rationale=rationale[:MAX_TEXT])


def fixed(action: str, *, symbol: str, at: datetime, stop_pct: float, minutes: int, valid_minutes: int = 1,
          evidence: tuple[str, ...] = ()) -> Decision:
    """A deterministic rule's decision in the same shape (the baseline arm): available at ``at``, no model involved."""
    return Decision(action, symbol, at, at, at + timedelta(minutes=valid_minutes), minutes, (), None, None,
                    "at_available_quote" if action in TRADES else None, None, stop_pct if action in TRADES else None,
                    minutes if action in TRADES else None, None, (), evidence or (("rule",) if action in TRADES else ()),
                    (), None, "fixed rule")
