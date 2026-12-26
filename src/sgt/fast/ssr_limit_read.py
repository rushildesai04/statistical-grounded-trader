"""Variant ``short-ssr-limit-v1`` (H1): the SINGLE READ. Pure: sealed records in, one report out.

Everything here is fixed by the registration (docs/findings/prereg_short_price_test_limit_2026-11-22.md, "What is
reported, once", Amendments 1, 2 and 3) before any outcome exists, and is written and tested on synthetic records
only. It is run once, at the 30th event or on 2027-02-26.

Per event, under one fill model, the value that enters a per-alert figure is
    fraction filled x (gross result - locate charge)            (charge on shares SOLD, Amendment 2 (a))
with an unfilled event at 0 (the GOVERNING figure) or at its bar-priced would-have. Under (b) the charge is paid on
every order PLACED, filled or not. The locate charge is an ASSUMPTION (0.5%), printed with every figure.

Unknown is never a pass: an event that is not measured, or a filled event whose exit is unresolved, makes the figures
INCOMPLETE and the threshold not established. The operational size arm is INCONCLUSIVE whenever an event is not
assessable under it (Amendment 3): it cannot pass and is not reported as failed.
"""
from __future__ import annotations

import numpy as np

VARIANT = "short-ssr-limit-v1"
SAMPLE_N, MIN_FULL_FILLS = 30, 15
LOCATE, LOCATE_THRESHOLD = 0.005, 0.01          # the assumption; and the level the threshold must also survive
LOCATE_LEVELS = (0.005, 0.01, 0.02, 0.05)
SEED, RESAMPLES, QUANTILE = 20261123, 10_000, 0.05
FIXED, OPERATIONAL = "fixed research size", "operational size"
MODELS = ("as_written", "as_specified")
LABEL = "locate assumed 0.5%"


def lower_bound(values: list[float], sessions: list[str]) -> float | None:
    """The 5th percentile of the means of 10,000 resamples of whole SESSIONS (seed 20261123). Fewer than two sessions:
    no bound. With about 15 sessions this bound is known to be too narrow (optimistic), as the registration says."""
    days = sorted(set(sessions))
    if len(days) < 2:
        return None
    by = {d: np.array([v for v, s in zip(values, sessions) if s == d], dtype=float) for d in days}
    sums, counts = np.array([by[d].sum() for d in days]), np.array([len(by[d]) for d in days])
    pick = np.random.default_rng(SEED).integers(0, len(days), size=(RESAMPLES, len(days)))
    return float(np.quantile(sums[pick].sum(axis=1) / counts[pick].sum(axis=1), QUANTILE))


def _side(rec: dict, latency: str, size: str) -> dict | None:
    """One event's mechanics under one latency and size; None when that reading does not exist for it."""
    m = ((rec.get("by_latency") or {}).get(latency) or {}).get(size)
    return m if isinstance(m, dict) and "as_written" in m else None


def _event(rec: dict, m: dict, model: str) -> dict:
    """What one event contributes under one fill model: fraction filled, gross, and what is known."""
    f = m.get(model) or {}
    kind = f.get("fill", "none")
    frac = 1.0 if kind == "full" else float(f.get("fraction") or 0.0) if kind == "partial" else 0.0
    o = f.get("outcome") or {}
    resolved = kind == "none" or o.get("status") == "ok"
    return {"symbol": rec["symbol"], "session": rec["session"], "order": bool(m.get("order")), "kind": kind,
            "fraction": frac, "gross": float(o["gross"]) if resolved and kind != "none" else None, "resolved": resolved,
            "stopped": o.get("reason") == "stop", "would_have": rec.get("bar_priced_net"),
            "spread": (m["ask"] - m["bid"]) / ((m["ask"] + m["bid"]) / 2) if m.get("order") else None}


def _value(e: dict, charge: float, per_order: bool = False, unfilled: str = "zero") -> float | None:
    """The event's per-alert value. None = unknown (an unresolved exit, or a would-have that does not exist)."""
    if e["kind"] == "none":
        # Charge (b), "on every order placed", is defined by Amendment 2 for the GOVERNING figure (unfilled at 0) only:
        # the would-have is a bar-priced result of a trade that was never an order of this variant, so it carries none.
        base = 0.0 if unfilled == "zero" else e["would_have"]
        return None if base is None else base - (charge if per_order and e["order"] and unfilled == "zero" else 0.0)
    if not e["resolved"]:
        return None
    return e["fraction"] * e["gross"] - (charge if per_order else e["fraction"] * charge)


def figures(events: list[dict], charge: float = LOCATE, per_order: bool = False) -> dict:
    """The registered figures over one list of events under one fill model."""
    filled = [e for e in events if e["kind"] != "none"]
    nets = [e["gross"] - charge for e in filled if e["resolved"]]
    ses = [e["session"] for e in events]

    def per_alert(unfilled: str) -> dict:
        vals = [_value(e, charge, per_order, unfilled) for e in events]
        if any(v is None for v in vals) or not vals:
            return {"mean": None, "lower_bound": None, "unknown": sum(v is None for v in vals)}
        return {"mean": float(np.mean(vals)), "lower_bound": lower_bound(vals, ses), "unknown": 0}
    total = sum(nets)
    return {"events": len(events), "fills": len(filled), "full_fills": sum(e["kind"] == "full" for e in filled),
            "partial_fills": sum(e["kind"] == "partial" for e in filled),
            "fill_rate": len(filled) / len(events) if events else None,
            "unresolved_exits": sum(not e["resolved"] for e in filled),
            "net_per_filled_trade": float(np.mean(nets)) if nets else None,
            "per_alert_unfilled_at_0": per_alert("zero"),                       # THE GOVERNING FIGURE
            "per_alert_unfilled_at_would_have": per_alert("would_have"),
            "share_stopped": sum(e["stopped"] for e in filled) / len(filled) if filled else None,
            "worst_trade": min(nets) if nets else None,
            "best_three_share_of_total": sum(sorted(nets, reverse=True)[:3]) / total if nets and total > 0 else None,
            "median_spread_at_the_order": float(np.median([e["spread"] for e in events if e["spread"] is not None]))
            if any(e["spread"] is not None for e in events) else None}


def break_even(events: list[dict]) -> dict:
    """Amendment 2: the charge at which the governing figure averages exactly 0, and the charge at which its lower
    bound is exactly 0 (charge on shares sold). None where unknown or where no charge in [0, 100%] does it."""
    if any(_value(e, 0.0) is None for e in events) or not events:
        return {"mean_zero_at": None, "lower_bound_zero_at": None}
    f = float(np.mean([e["fraction"] for e in events]))
    g = float(np.mean([e["fraction"] * (e["gross"] or 0.0) for e in events]))
    ses = [e["session"] for e in events]

    def lb(c: float) -> float | None:
        return lower_bound([_value(e, c) for e in events], ses)
    lo, hi = 0.0, 1.0
    if lb(lo) is None or lb(lo) <= 0 or f <= 0:
        at = None
    else:
        for _ in range(40):                                   # the bound falls as the charge rises
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if lb(mid) > 0 else (lo, mid)
        at = (lo + hi) / 2
    return {"mean_zero_at": g / f if f > 0 and g > 0 else None, "lower_bound_zero_at": at}


def _arm(recs: list[dict], size: str, latency: str = "baseline 1 s") -> dict:
    out = {}
    for model in (*MODELS, "sensitivity_at_or_above"):
        ev = [_event(r, m, model) for r in recs if (m := _side(r, latency, size)) is not None]
        out[model] = {"figures": figures(ev), "break_even": break_even(ev),
                      "by_locate_charge": {f"{c:.1%}": {"on_shares_sold": figures(ev, c)["per_alert_unfilled_at_0"],
                                                       "on_every_order": figures(ev, c, True)["per_alert_unfilled_at_0"]}
                                           for c in LOCATE_LEVELS},
                      "_events": ev}
    return out


def _holds(arm: dict, n_events: int) -> dict:
    """Does the registered threshold hold in this arm? Each condition, and the whole. Unknown is never a pass."""
    conds = {}
    for model in MODELS:
        ev = arm[model]["_events"]
        full = sum(e["kind"] == "full" for e in ev)
        for name, c in (("at the assumed 0.5%", LOCATE), ("at 1% (Amendment 2)", LOCATE_THRESHOLD)):
            lb = figures(ev, c)["per_alert_unfilled_at_0"]["lower_bound"]
            conds[f"{model}: lower bound above 0 {name}"] = None if lb is None else lb > 0
        conds[f"{model}: at least {MIN_FULL_FILLS} full fills"] = len(ev) == n_events and full >= MIN_FULL_FILLS
    known = all(v is not None for v in conds.values())
    return {"conditions": conds, "holds": all(conds.values()) if known else False, "all_known": known}


def report(lines: list[dict], today: str) -> dict:
    """The single read. ``lines``: every line of the sealed file, in file order (the last line of an event wins)."""
    last: dict[tuple[str, str], dict] = {}
    for r in lines:
        if isinstance(r, dict) and r.get("variant") == VARIANT and "symbol" in r and "session" in r:
            last[(r["symbol"], r["session"])] = r
    sample = sorted((r for r in last.values() if r.get("sample_index")), key=lambda r: r["sample_index"])[:SAMPLE_N]
    measured = [r for r in sample if r.get("status") == "measured"]
    missing = [f"{r['symbol']} {r['session']}: {r.get('why', r.get('status'))}" for r in sample if r.get("status") != "measured"]
    arrived = [r for r in last.values() if str(r.get("status", "")).startswith("arrived late")]
    late = sorted(f"{r['symbol']} {r['session']}" + (f": {r['cause']}: {r.get('why', '')}" if r.get("cause") else "") for r in arrived)
    defects = sorted(f"{r['symbol']} {r['session']}: {r.get('why', '')}" for r in arrived if r.get("cause") == "possible selector defect")
    due = len(sample) >= SAMPLE_N or today >= "2027-02-26"
    fixed = _arm(measured, FIXED)
    na = [f"{r['symbol']} {r['session']}: {(r.get('operational') or {}).get('why', 'no record')}" for r in measured
          if not (r.get("operational") or {}).get("assessable")]
    complete = not missing and all(v["figures"]["unresolved_exits"] == 0 for k, v in fixed.items() if k in MODELS)
    hold = _holds(fixed, len(sample))
    # Defence in depth (review 2026-11-30): the command refuses before the read point, and so does the arithmetic.
    fixed_state = ("NOT ESTABLISHED (not the read point)" if not due else
                   "MET" if complete and hold["holds"] else "NOT MET" if complete and hold["all_known"] else
                   "NOT ESTABLISHED (incomplete)")
    oper_state = "INCONCLUSIVE (not assessable: a missing record, not a result)" if na or not measured else "assessable"
    # No event of this registration can be assessable (Amendment 3, section 2). Should one ever be, this version has no
    # evaluation of that arm: it says so and cannot pass, rather than leaving the answer open.
    overall = ("NOT ESTABLISHED: not the read point" if not due else
               "NOT MET: the fixed research size arm does not meet the registered threshold" if fixed_state == "NOT MET" else
               "NOT ESTABLISHED: the figures are incomplete" if fixed_state != "MET" else
               "NOT ESTABLISHED: the operational size arm is inconclusive; this describes the records, not the strategy"
               if oper_state != "assessable" else
               "NOT ESTABLISHED: the operational size arm is assessable but this version does not evaluate it; no pass is possible")

    def strip(arm: dict) -> dict:
        return {k: {kk: vv for kk, vv in v.items() if kk != "_events"} for k, v in arm.items()}
    on_list = [r for r in measured if r.get("on_list") is True]
    return {"variant": VARIANT, "read_on": today, "due": due, "label": LABEL,
            "sample": {"events": len(sample), "of": SAMPLE_N, "measured": len(measured), "not_measured": missing,
                       "sessions": len({r["session"] for r in sample}), "complete": complete,
                       # events the nightly walk never met in order (their data was stored after it had passed): by rule
                       # not in the sample; named so the reader can see how many and which
                       "arrived_late_not_in_the_sample": late,
                       # an event that nothing shows was delivered late: it may have been missed by the code. The sample
                       # is not changed; the reader is told
                       "possible_selector_defects": defects},
            "governing_figure": "per alert, an unfilled alert at 0, under BOTH fill models",
            "fixed_research_size": {"all_events": strip(fixed), "threshold": {k: v for k, v in hold.items()}, "state": fixed_state,
                                    "events_on_the_lendable_list": {"n": len(on_list), **strip(_arm(on_list, FIXED))},
                                    "stress_5s_latency_labelled": strip(_arm(measured, FIXED, "stress 5 s"))},
            "operational_size": {"state": oper_state, "not_assessable": na,
                                 "note": "cannot pass; not reported as failed; no economic conclusion is drawn from it"},
            "may_a_follow_up_be_proposed": overall,
            "what_passing_would_mean": "permission to PROPOSE one independent follow-up, by the owner's decision. "
                                       "Not evidence of an edge; authorizes no trade and no change to any book."}


def label(rep: dict) -> str | None:
    """The registered permanent label of the price-test class ("What the result is used for": "not sellable as the
    baseline assumes; at a limit at the offer: filled N of 30, X% per filled trade, Y% per alert"), built from the
    single read's stored output and from nothing else. A figure the read could not establish is said as not
    established, never filled in. None when ``rep`` is not that read's output. Added 2026-12-26 (owner: "Complete the
    registered reporting obligation for the SSR class without changing its outcome")."""
    try:
        if rep.get("variant") != VARIANT:
            return None
        arms = rep["fixed_research_size"]["all_events"]
        w, sp = arms["as_written"]["figures"], arms["as_specified"]["figures"]
        n = int(rep["sample"]["events"])

        def pct(v) -> str:
            return "not established" if v is None else f"{float(v):+.1%}"
        per_alert = sorted({pct(f["per_alert_unfilled_at_0"]["mean"]) for f in (w, sp)})
        return (f"not sellable as the baseline assumes; at a limit at the offer ({rep.get('label', LABEL)}): filled "
                f"{int(w['fills'])} of {n} as written and {int(sp['fills'])} as specified ({int(sp['full_fills'])} in full), "
                f"{pct(w['net_per_filled_trade'])} / {pct(sp['net_per_filled_trade'])} per filled trade with a known exit, "
                f"per alert {' / '.join(per_alert)}; the registered follow-up condition was not established "
                f"(single read {rep.get('read_on')})")
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
