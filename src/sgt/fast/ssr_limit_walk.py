"""Variant ``short-ssr-limit-v1`` (H1): WHY an event arrived late for the nightly walk. Pure.

The walk admits events in the order they were decided and never slips one in afterwards (Amendment 3, section 4). That
rule must not hide a different thing (owner, 2026-11-30): "an event that was available before selection but missed by
the code". So every night the step keeps a small record of what it could see (which events were candidates, which
were not usable yet and why), and a late arrival is classed from that record, written at the time:

- LATE SOURCE DELIVERY: an earlier night's record shows the event was not usable then (its bars were not stored, its
  entry bar did not exist, its receipt was not recorded), or its alert row was only written after the walk had passed.
- POSSIBLE SELECTOR DEFECT: an earlier night's record shows it WAS a candidate and the walk did not write it; or no
  record explains its absence although its alert row existed before the walk passed. This is surfaced as a failure of
  the step and named at the read. The sample is not changed either way: a defect is reported, never papered over by
  replacing sample members.

The record holds symbols, sessions, times and data states only: no price, no fill, no result.
"""
from __future__ import annotations

import pandas as pd

SOURCE, DEFECT = "late source delivery", "possible selector defect"
MAX_LINES = 5_000


def key(symbol: str, session: str) -> str:
    return f"{symbol} {session}"


NO_RECEIPT = "no receipt recorded"                       # a DATA state: the alert's receipt time is not stored
RECEIVED_LATE = "received more than five minutes after posting: not an event at that timing"
UNEXPLAINED = "unexplained: usable in the forward record, yet not a candidate, and no rule accounts for it"


def snapshot(stamp: str, through: str, candidates: list[dict], not_ok: dict[str, str], excluded: dict[str, str]) -> dict:
    """What the step could see tonight. ``not_ok``: events of the cohort the forward record holds but cannot use yet,
    with its own status word ("no_bars", "no_entry"). ``excluded``: usable events that are not candidates, each with
    WHY (review 2026-11-30: the reasons are kept apart, so that only a data state can later explain a late arrival;
    an exclusion nothing accounts for is itself the sign of a selector defect)."""
    return {"at": stamp, "through_session": through,
            "candidates": sorted(key(e["symbol"], e["session"]) for e in candidates),
            "not_ok": dict(sorted(not_ok.items())), "excluded": dict(sorted(excluded.items()))}


def history(lines: list) -> dict[str, list[tuple[str, str]]]:
    """Per event, in time order: (night, what that night's record says about it). Damaged lines are skipped."""
    out: dict[str, list[tuple[str, str]]] = {}
    for r in lines[-MAX_LINES:]:
        if not isinstance(r, dict) or not isinstance(r.get("at"), str):
            continue
        for k in r.get("candidates") or []:
            out.setdefault(k, []).append((r["at"], "candidate"))
        for k, why in (r.get("not_ok") or {}).items():
            out.setdefault(k, []).append((r["at"], f"not usable: {str(why)[:40]}"))
        for k, why in (r.get("excluded") or {}).items():
            state = f"not usable: {NO_RECEIPT}" if why == NO_RECEIPT else f"excluded: {str(why)[:90]}"
            out.setdefault(k, []).append((r["at"], state))
    return {k: sorted(v) for k, v in out.items()}


def classify(e: dict, walk_passed_at, hist: dict[str, list[tuple[str, str]]]) -> dict:
    """The cause of one late arrival, with the evidence it rests on. ``walk_passed_at``: when the walk wrote the line
    that put it past this event's place (None when unknown)."""
    seen = hist.get(key(e["symbol"], e["session"]), [])
    passed = pd.to_datetime(walk_passed_at, utc=True, errors="coerce") if walk_passed_at else pd.NaT
    received = pd.to_datetime(e.get("received_at"), utc=True, errors="coerce")
    row_first = None if pd.isna(passed) or pd.isna(received) else bool(received < passed)
    evidence = {"walk_passed_at": None if pd.isna(passed) else passed.isoformat(),
                "alert_row_recorded_at": None if pd.isna(received) else received.isoformat(),
                "alert_row_existed_when_the_walk_passed": row_first, "earlier_nights": [list(x) for x in seen[-6:]]}
    was_candidate = [at for at, state in seen if state == "candidate"]
    unusable = [(at, state) for at, state in seen if state.startswith("not usable")]
    left_out = [(at, state) for at, state in seen if state.startswith("excluded")]
    if was_candidate:
        return {"cause": DEFECT, "why": f"it was among the candidates on {was_candidate[0][:10]} and the walk did not write it",
                "evidence": evidence}
    if left_out:                  # usable then, and left out by a rule (or by nothing): only a data state excuses lateness
        return {"cause": DEFECT, "why": f"usable on {left_out[0][0][:10]} and left out then ({left_out[0][1][10:60]})",
                "evidence": evidence}
    if unusable:
        return {"cause": SOURCE, "why": f"{unusable[-1][1]} (recorded {unusable[-1][0][:10]})", "evidence": evidence}
    if row_first is False:
        return {"cause": SOURCE, "why": "its alert row was recorded after the walk had passed", "evidence": evidence}
    return {"cause": DEFECT, "why": "no record shows its data was missing when the walk passed" if row_first
            else "when the walk passed is not known, so late delivery cannot be shown", "evidence": evidence}
