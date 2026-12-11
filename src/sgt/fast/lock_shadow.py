"""Prospective diagnostic shadow of LOCK-10 beside the fade's 60-minute rule (lock10-shadow-v1).

Owner approval 2026-12-10 20:08:39 ET (decision D9-A); registration
``docs/findings/prereg_lock10_shadow_2026-12-10.md``, frozen before any outcome was recorded.

What this module is: pure functions. It scores the SAME forward-record events with the existing exit code
(``sgt.fast.exits.simulate`` with ``exits.lock(0.10)`` and ``exits.CHAMPION``, both unchanged and pinned below by a
source hash) and describes each result. It reads no order, position, limit, size, cohort or sealed file and nothing
imports it: no book can act on it.

Two readings are kept apart on every row:
- ``official``: the consolidated 1-minute candles, read after the close. Research view. Under the current data plan
  the consolidated tape is 15 minutes late, so a signal found here could not have been acted on live.
- ``free``: the same rule on the free feed's 1-minute candles (one exchange), the only tape the live book sees in
  time. It says whether the live data could have shown the signal; it is still a candle replay, not an order.
"""
from __future__ import annotations

import hashlib
import inspect
from dataclasses import asdict

import numpy as np
import pandas as pd

from sgt.fast import exits

RULE = "lock10-shadow-v1 2026-12-10"
START = pd.Timestamp("2026-12-11T01:08:39.590Z")     # the approval: 2026-12-10 20:08:39 ET. Events must be later.
EXIT = exits.lock(0.10)
BASE = exits.CHAMPION
LOCATE = 0.005                                       # the forward record's flat locate charge (alert_fade_test.LOCATE)
FROZEN = {"id": "LOCK-10", "signal": "trail", "cap_min": 60, "stop": 0.20, "arm": 1 - 1 / 1.10, "give": 0.10,
          "cut_min": 30, "cut_loss": 0.0}
# sha256 of the source of exits.simulate + exits.lock + exits.Exit + STOP at registration. A change to any of them
# stops the record (check_frozen) until the registration is amended: the shadow never silently follows new code.
IMPL = "02a2cfd4721393f2d128a9ed30ab5e70220fa0fb28684907360459efc85d7027"
REVIEW_N = 300                                       # the forward record's existing decision point (alert_fade_forward.DECIDE_N)
MIN_SESSIONS = 10                                    # floor for a session bootstrap; under it: insufficient evidence
N_BOOT, SEED, TAIL_PP = 10_000, 20261210, 0.05
OFFICIAL_NOTE = "consolidated candles read after the close: research view, 15 minutes late under the current data plan"
FREE_NOTE = "free-feed candles (one exchange): what the live data could have shown; a candle replay, not an order"
AHEAD, BEHIND, INSUFFICIENT = "LOCK-10 ahead", "LOCK-10 behind", "insufficient evidence"
SAME, LATER, EARLIER, NOT_SEEN, FREE_ONLY, NEITHER, NO_CANDLES = (
    "same minute", "later", "earlier", "not seen", "free feed only", "no signal on either", "no free-feed candles")


class Frozen(RuntimeError):
    """The pinned exit code or its parameters changed: nothing is recorded."""


def impl_sha() -> str:
    src = inspect.getsource(exits.simulate) + inspect.getsource(exits.lock) + inspect.getsource(exits.Exit)
    return hashlib.sha256((src + repr(exits.STOP)).encode()).hexdigest()


def check_frozen() -> None:
    got = asdict(EXIT)
    if any(abs(got[k] - v) > 1e-12 if isinstance(v, float) else got[k] != v for k, v in FROZEN.items()) \
            or set(got) != set(FROZEN):
        raise Frozen(f"LOCK-10 parameters differ from the registration: {got}")
    if asdict(BASE) != asdict(exits.Exit("champion")):
        raise Frozen("the baseline exit differs from the registration")
    if impl_sha() != IMPL:
        raise Frozen("sgt.fast.exits changed since the registration (simulate / lock / Exit); amend it first")


def eligible(ev: pd.DataFrame) -> pd.DataFrame:
    """Forward-record events posted strictly after the approval. Nothing earlier is ever scored here."""
    at = pd.to_datetime(ev.posted_at, utc=True, format="ISO8601")
    return ev[at > START]


def frame(bars) -> pd.DataFrame:
    """Regular-session 1-minute candles (``sgt.core.types.Bar``) as the exit code's input."""
    cols = ["ts", "open", "high", "low", "close", "volume"]
    f = pd.DataFrame([{k: getattr(b, k) for k in cols} for b in bars
                      if getattr(b.segment, "value", b.segment) == "rth"], columns=cols)
    if f.empty:
        return f
    f["ts"] = pd.to_datetime(f.ts, utc=True)
    f = f.sort_values("ts").drop_duplicates("ts").reset_index(drop=True)
    return exits.indicators(f)


def leg(ind: pd.DataFrame, entry_ts: pd.Timestamp, entry: float, x: exits.Exit) -> dict | None:
    """One exit on one event, by the existing code, with what the path showed up to the decision.

    ``causal``: the same call on the candles cut off at the exit candle returns the same result, so no candle after
    the exit was used. ``decision_at`` is the close of the candle whose close made the decision (the exit candle
    itself for a stop or the hour); the cover of a signal is the next candle's open."""
    if ind is None or ind.empty:
        return None
    ind = ind.reset_index(drop=True)
    s = exits.simulate(ind, entry_ts, entry, x)
    if s is None:
        return None
    i0 = int(np.flatnonzero((ind.ts >= entry_ts).to_numpy())[0])
    e = i0 + int(s["minutes"]) - 1
    causal = exits.simulate(ind.iloc[: e + 1], entry_ts, entry, x) == s
    d = e
    if s["how"] == "signal" and e > i0:
        before = exits.simulate(ind.iloc[:e], entry_ts, entry, x)
        if before is not None and before["how"] == "signal":
            d = e - 1                                    # decided at the previous close, covered at this open
    low = float(ind.low.iloc[i0: d + 1].min())
    mfe = (entry - low) / entry
    px = entry * (1 - s["gross"])
    out = {"gross": float(s["gross"]), "how": s["how"], "minutes": int(s["minutes"]), "px": round(px, 6),
           "exit_ts": ind.ts.iloc[e].isoformat(),
           "decision_at": (ind.ts.iloc[d] + pd.Timedelta(minutes=1)).isoformat(),
           "run_low": low, "mfe": float(mfe), "given_back": float(max(mfe, 0.0) - s["gross"]), "causal": bool(causal)}
    if s["how"] == "signal":
        close = float(ind.close.iloc[d])
        out.update(signal_close=close, slip=float((px - close) / entry),
                   gap_min=float((ind.ts.iloc[e] - ind.ts.iloc[d]).total_seconds() / 60))
    return out


def seen(official: dict | None, free: dict | None) -> str:
    """Whether the free feed's candles showed the official tape's LOCK-10 signal, and when."""
    if free is None:
        return NO_CANDLES
    o_sig = official is not None and official["how"] == "signal"
    f_sig = free["how"] == "signal"
    if not o_sig:
        return FREE_ONLY if f_sig else NEITHER
    if not f_sig:
        return NOT_SEEN
    a, b = pd.Timestamp(official["decision_at"]), pd.Timestamp(free["decision_at"])
    return SAME if a == b else LATER if b > a else EARLIER


def row(ev, official: pd.DataFrame, free: pd.DataFrame | None, free_status: str, now: pd.Timestamp,
        net_record: float | None = None) -> dict | None:
    """The record of one event (None: the official tape has no candle to hold, so the forward record has no trade)."""
    ts, entry = pd.Timestamp(ev.entry_ts), float(ev.entry)
    base, lock = leg(official, ts, entry, BASE), leg(official, ts, entry, EXIT)
    if base is None or lock is None:
        return None
    cost = float(ev.cost_rt) + LOCATE
    f_base = leg(free, ts, entry, BASE) if free is not None else None
    f_lock = leg(free, ts, entry, EXIT) if free is not None else None
    n_free = 0
    if free is not None and not free.empty:
        n_free = int(((free.ts >= ts) & (free.ts < ts + pd.Timedelta(minutes=EXIT.cap_min))).sum())
    return {"rule": RULE, "impl": IMPL, "symbol": str(ev.symbol), "session": str(ev.session),
            "alert_type": str(ev.alert_type), "posted_at": pd.Timestamp(ev.posted_at).isoformat(),
            "entry_ts": ts.isoformat(), "entry": entry, "cost_rt": float(ev.cost_rt), "locate": LOCATE,
            "official": {"note": OFFICIAL_NOTE, "base": base, "lock": lock},
            "free": {"note": FREE_NOTE, "status": free_status, "candles": n_free, "base": f_base, "lock": f_lock,
                     "seen": seen(lock, f_lock) if free_status == "ok" else free_status},
            "net_base": base["gross"] - cost, "net_lock": lock["gross"] - cost,
            "net_record": None if net_record is None or not np.isfinite(net_record) else float(net_record),
            "recorded_at": pd.Timestamp(now).isoformat()}


# ---------------------------------------------------------------------------------------------------------------
# The reading at the 300-alert point. Never a win-rate judgement; never the four trades of 2026-12-10.

def _drawdown(x: np.ndarray) -> float:
    """Largest fall of the running total of ``x`` from an earlier high (0 when it never falls)."""
    if not len(x):
        return 0.0
    total = np.cumsum(x)
    return float((np.maximum.accumulate(np.maximum(total, 0.0)) - total).max())


def _tail(x: np.ndarray) -> dict:
    k = max(1, int(np.ceil(len(x) * 0.05)))
    return {"worst": float(x.min()), "p01": float(np.quantile(x, 0.01)), "p05": float(np.quantile(x, 0.05)),
            "mean_worst_5pct": float(np.sort(x)[:k].mean()), "max_drawdown": _drawdown(x)}


def evaluate(rows: list[dict]) -> dict:
    """LOCK-10 against the baseline on the recorded events, paired event by event (both exits share the event, the
    entry and the cost). Figures are per-trade fractions of the entry price, net of the same modeled cost."""
    rows = sorted((r for r in rows if r.get("rule") == RULE and pd.Timestamp(r["posted_at"]) > START),
                  key=lambda r: (r["entry_ts"], r["symbol"]))
    n = len(rows)
    sessions = sorted({r["session"] for r in rows})
    out: dict = {"rule": RULE, "impl": IMPL, "start": START.isoformat(), "n": n, "sessions": len(sessions),
                 "first": sessions[0] if sessions else None, "last": sessions[-1] if sessions else None,
                 "not_causal": sum(1 for r in rows for k in ("base", "lock") if not r["official"][k]["causal"]),
                 "record_mismatch": sum(1 for r in rows if r["net_record"] is not None
                                        and abs(r["net_record"] - r["net_base"]) > 1e-9)}
    if not n:
        return {**out, "verdict": INSUFFICIENT, "why": "no event recorded"}
    b = np.array([r["net_base"] for r in rows])
    k = np.array([r["net_lock"] for r in rows])
    d = k - b
    daily = pd.Series(d).groupby([r["session"] for r in rows]).sum().to_numpy(float)
    rng = np.random.default_rng(SEED)
    means = daily[rng.integers(0, len(daily), size=(N_BOOT, len(daily)))].mean(axis=1)
    lo, hi = float(np.quantile(means, 0.05)), float(np.quantile(means, 0.95))
    tb, tk = _tail(b), _tail(k)
    ob, ol = [r["official"]["base"] for r in rows], [r["official"]["lock"] for r in rows]
    won = b > 0
    cut = np.array([w and x["how"] == "signal" and kk < bb for w, x, kk, bb in zip(won, ol, k, b)])
    avoided = np.array([x["how"] == "stop" and y["how"] != "stop" for x, y in zip(ob, ol)])
    sig = [x for x in ol if x["how"] == "signal"]
    slips = np.array([x["slip"] for x in sig]) if sig else np.array([])
    seen_n: dict[str, int] = {}
    for r in rows:
        seen_n[r["free"]["seen"]] = seen_n.get(r["free"]["seen"], 0) + 1
    both = [(r["free"]["lock"]["gross"], r["official"]["lock"]["gross"]) for r in rows if r["free"]["lock"]]
    sym = pd.Series([r["symbol"] for r in rows]).value_counts()
    out.update({
        "net": {"base": float(b.mean()), "lock": float(k.mean()), "base_total": float(b.sum()),
                "lock_total": float(k.sum()), "cost_per_trade": float(np.mean([r["cost_rt"] + r["locate"] for r in rows]))},
        "paired": {"mean": float(d.mean()), "median": float(np.median(d)), "per_session": float(daily.mean()),
                   "interval90": [lo, hi], "better": int((d > 1e-12).sum()), "worse": int((d < -1e-12).sum()),
                   "same": int((np.abs(d) <= 1e-12).sum()),
                   "largest_session_share": float(np.abs(daily).max() / np.abs(daily).sum()) if np.abs(daily).sum() else 0.0},
        "tail": {"base": tb, "lock": tk},
        "given_back": {"base": float(np.mean([x["given_back"] for x in ob])),
                       "lock": float(np.mean([x["given_back"] for x in ol]))},
        "winners_cut": {"n": int(cut.sum()), "of": int(won.sum()), "points": float(d[cut].sum())},
        "stops": {"base": int(sum(x["how"] == "stop" for x in ob)), "lock": int(sum(x["how"] == "stop" for x in ol)),
                  "avoided": int(avoided.sum()), "points": float(d[avoided].sum())},
        "flips": {"loss_to_gain": int(((b <= 0) & (k > 0)).sum()), "gain_to_loss": int(((b > 0) & (k <= 0)).sum())},
        "fills": {"signals": len(sig), "adverse": int((slips > 0).sum()),
                  "mean_slip": float(slips.mean()) if len(slips) else None,
                  "worst_slip": float(slips.max()) if len(slips) else None,
                  "covered_at_last_close": int(sum(x["gap_min"] == 0 for x in sig))},
        "live_data": {"seen": seen_n, "free_candles_rows": len(both),
                      "lock_gross_free": float(np.mean([a for a, _ in both])) if both else None,
                      "lock_gross_official_same_rows": float(np.mean([o for _, o in both])) if both else None},
        "clustering": {"symbols": int(sym.size), "most_events_one_symbol": int(sym.iloc[0])},
        "not_a_criterion": {"win_base": float((b > 0).mean()), "win_lock": float((k > 0).mean())}})
    # Tripwires first (review 2026-12-10, F1): a row that failed the look-ahead check, or a baseline that is not the
    # forward record's own figure, means the comparison is not the registered one. Nothing is concluded from it.
    if out["not_causal"] or out["record_mismatch"]:
        return {**out, "verdict": INSUFFICIENT,
                "why": f"{out['not_causal']} result(s) failed the look-ahead check and {out['record_mismatch']} "
                       "row(s) differ from the forward record: the comparison is not the registered one"}
    if len(sessions) < MIN_SESSIONS:
        return {**out, "verdict": INSUFFICIENT, "why": f"{len(sessions)} sessions, under the floor of {MIN_SESSIONS}"}
    if lo > 0 and tk["p01"] >= tb["p01"] - TAIL_PP:
        return {**out, "verdict": AHEAD, "why": "the paired interval is above zero and the tail is no worse"}
    if hi < 0:
        return {**out, "verdict": BEHIND, "why": "the paired interval is below zero"}
    return {**out, "verdict": INSUFFICIENT, "why": "the paired interval includes zero, or the tail is worse"}


def count_line(n: int, waiting: int, forward_n: int) -> str:
    """The nightly line before the review: counts only, no outcome."""
    wait = f", {waiting} waiting for candles" if waiting else ""
    return (f"LOCK-10 shadow (record only): {n} events since the 12-10 approval{wait}; "
            f"read once at the 300-alert point (forward record {forward_n}/{REVIEW_N}).")


def verdict_line(e: dict) -> str:
    if not e.get("n") or "net" not in e:
        return f"LOCK-10 shadow read at the 300-alert point: {INSUFFICIENT} ({e.get('why', '')}). No rule changes."
    lo, hi = e["paired"]["interval90"]
    return (f"LOCK-10 shadow read at the 300-alert point: {e['verdict']} (n {e['n']} after 12-10: LOCK-10 "
            f"{e['net']['lock']:+.2%} vs hold {e['net']['base']:+.2%} a trade, paired per session "
            f"{e['paired']['per_session']:+.2%} [{lo:+.2%}, {hi:+.2%}]). Candle replay, not fills. No rule changes.")[:300]
