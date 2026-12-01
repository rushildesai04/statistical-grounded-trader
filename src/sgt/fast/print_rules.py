"""Which prints of the official tape may count, read PER TAPE. Version ``print-eligibility-v1 2026-11-30``.

A sale-condition letter has no meaning of its own: the two plans that publish the tape define their own tables.
"B" is an Average Price Trade on tapes A and B (CTA) and an ordinary Bunched Trade on tape C (UTP), where the
average-price code is "W"; "G" (Bunched Sold Trade), "A", "D", "S", "Y" and "1" exist on tape C only.

Sources, read 2026-11-30:
- CTA, tapes A and B: "Consolidated Tape System (CTS) Pillar Multicast Output Binary Specification", version 2.11b,
  2026-01-29, field description "Sale Condition" (its chart of what updates the consolidated last, high and low).
- UTP, tape C: "UTP Data Feed Services Specification", version 4.1, September 2026, sections 3.14.1 (Sale Condition
  Modifiers) and 3.14.2 (UTP Sale Condition Matrix).
- The data vendor's own code tables per tape (``/v2/stocks/meta/conditions/trade``): the same meanings.

This module is NEW and is used only by code that names it (variant ``short-ssr-limit-v1``). The frozen execution
model keeps its own list (``sgt.decision.intrabar.EXCLUDED_CONDITIONS``, one list for every tape) untouched: a
correction to that model would be its own versioned change, by the owner's decision. What differs is pinned in
``tests/fast/test_print_rules.py``.

Two readings are offered:
- ``refusal``: may this print fill a resting order of ours? A WHITELIST of ordinary continuous-market executions; every
  other code, a code the tape's table does not have, an unknown tape with a tape-dependent code, a corrected print and
  a print under a round lot are refused, each with its reason. Fail closed. The round-lot rule is the registered
  MODELING RESTRICTION of the variant's Amendment 1, not a statement that odd lots cannot execute; and "corrected"
  can only be seen where the source marks corrections (its historical rows do not: status unavailable, not clean).
- ``official``: is this a price-setting trade, as the official record reads one? The existing list, with the one
  per-tape correction the plans require: an average-price print is never price-setting on any tape.
"""
from __future__ import annotations

from sgt.decision.intrabar import EXCLUDED_CONDITIONS

VERSION = "print-eligibility-v1 2026-11-30"
ROUND_LOT = 100.0
CTA, UTP = "CTA", "UTP"
PLAN = {"A": CTA, "B": CTA, "C": UTP}

# Ordinary continuous-market executions. CTA shows a regular sale as a blank; the vendor passes it as " " (and "@" on
# tape C). E: automatic execution (CTA). F: intermarket sweep. K: Rule 127 / 155. B (UTP only): bunched. Y (UTP only):
# yellow flag regular trade.
FILLS = {CTA: frozenset({" ", "", "@", "E", "F", "K"}), UTP: frozenset({"@", " ", "", "F", "K", "B", "Y"})}

_COMMON = {
    "C": "not regular-way settlement", "N": "not regular-way settlement", "R": "not regular-way settlement",
    "H": "price variation", "I": "odd lot", "L": "late report", "M": "official open or close",
    "Q": "official open or close", "O": "auction print", "5": "auction print", "6": "auction print",
    "X": "cross or periodic auction", "P": "prior reference price", "T": "extended hours",
    "U": "extended hours, out of sequence", "V": "contingent", "7": "contingent", "Z": "out of sequence",
    "4": "derivatively priced", "8": "reserved code", "9": "not a trade (corrected close)",
}
REFUSED = {
    CTA: {**_COMMON, "B": "average price"},
    UTP: {**_COMMON, "W": "average price", "G": "out of sequence", "A": "special trade (acquisition)",
          "D": "special trade (distribution)", "S": "special trade (split)", "1": "special trade (stopped stock)",
          "E": "reserved code"},
}
AVERAGE = {CTA: "B", UTP: "W"}
assert all(not (FILLS[p] & set(REFUSED[p])) for p in (CTA, UTP)), "a code is both a fill and refused"


def refusal(tape: str, conds: tuple[str, ...], size: float, corrected: bool = False) -> str | None:
    """Why this print cannot fill a resting order of ours, or None when it can."""
    if corrected:
        return "corrected"
    plan = PLAN.get(tape)
    for c in conds:
        if plan is None:                                   # unknown tape: only codes that fill on BOTH plans pass
            if c in FILLS[CTA] and c in FILLS[UTP]:
                continue
            a, b = REFUSED[CTA].get(c), REFUSED[UTP].get(c)
            if a is None and b is None and c not in FILLS[CTA] | FILLS[UTP]:
                return "code not in the tape's table"
            return a if a is not None and a == b else "tape unknown: the code's meaning depends on the tape"
        if c in FILLS[plan]:
            continue
        return REFUSED[plan].get(c, "code not in the tape's table")
    return "odd lot" if size < ROUND_LOT else None


def official(tape: str, conds: tuple[str, ...]) -> bool:
    """A price-setting trade as the official record reads one (the existing list), except that an average-price print
    is not one on any tape: "B" on tapes A and B, "W" on tape C, and "B" as well when the tape is unknown."""
    s = set(conds)
    if s & EXCLUDED_CONDITIONS:
        return False
    plan = PLAN.get(tape)
    return AVERAGE[plan] not in s if plan else not (s & set(AVERAGE.values()))


# --- the official record's cleaning with ONE verified correction (average-price prints, per tape): PROPOSED ----------------
# Scope, by name (owner 2026-12-01): this corrects the reading of the average-price code and nothing else. It is NOT a
# claim that every other condition letter is read correctly. Noticed and deliberately left as the frozen list has them:
# "G" (tape C, Bunched Sold Trade; verified against the UTP specification; 0 occurrences in over 1.35 million tape C
# prints inside the windows of all 60 tape C ledger records, 2026-12-01) and "T" (extended hours; 20 occurrences there).
# docs/findings/print_eligibility_audit_2026-11-30.md. The frozen execution model (exec_model v1) reads its trades through
# ``sgt.decision.intrabar.clean_trades``, whose single list reads every letter the same way on every tape; its own
# specification says "price-setting conditions only". This function is that cleaning with the one per-tape correction
# (``official`` above). It is NOT wired into the ledger, the registered reviews or any stored result: whether, and from
# which session, an authoritative calculation may use it is the owner's decision (the adoption boundary in that document).
CLEANING = "average-price-per-tape-v1 2026-12-01"


def clean_trades_average_price_per_tape(rows: list[dict]):
    """(t_ns, price, size), time-ordered: ``intrabar.clean_trades`` row for row, except that an average-price print is
    dropped on every tape (and "B" on a row whose tape is unknown: the stricter reading). Every other letter, "G" and
    "T" included, is treated exactly as the frozen list treats it."""
    import numpy as np
    import pandas as pd

    out = []
    for r in rows:
        try:
            p, s = float(r["p"]), float(r["s"])
            t = pd.Timestamp(r["t"]).value
        except (KeyError, TypeError, ValueError):
            continue
        conds = tuple(c for c in (r.get("c") or []) if isinstance(c, str))
        tape = r.get("z") if r.get("z") in PLAN else ""
        if p <= 0 or s <= 0 or not official(tape, conds):
            continue
        out.append((t, p, s))
    out.sort()
    return np.array(out, dtype=float).reshape(-1, 3)
