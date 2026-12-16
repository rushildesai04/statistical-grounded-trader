"""Does the fade's volatility effect exist outside stocks under the short-sale price test?
(prereg_fade_vol_executable_2026-12-16, identifier fade-vol-exec-v1)

    python scripts/fade_vol_exec_study.py          # ONCE; refuses to run again once its result exists

A diagnosis: it adopts nothing. Training events only: the no-news fades and the price-test flag stored on 2026-11-21
(`reports/fade_price_test/events.csv`); the held-out file and every forward outcome stay closed. sigma and the
vol-up weight are the ones registered on 2026-11-08 (`fade_volsize_study`), not re-estimated. No network.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fade_volsize_study import CALM, HI, LO, M, sigma  # noqa: E402

SRC = Path("reports/fade_price_test/events.csv")            # symbol, session, posted_at, net, flag (2026-11-21)
ENTRIES = Path("reports/telegram/trades_pooled_first.csv")  # the entry time the 2026-11-08 study used
OUT = Path("reports/fade_vol_exec")
HOLDOUT_START = "2026-07-01"
SEED, N_BOOT, MIN_KNOWN = 20261216, 10_000, 300
STOPPED = -0.20                                             # "at -20% or worse": the stop's own loss before costs
GROUPS = ("under CALM", "CALM to under M", "M and above", "unknown")


def weights(sg: np.ndarray) -> np.ndarray:
    """The registered vol-up weight: clip(sigma / M, 0.5, 2.0); an unknown sigma is the live rule (1.0)."""
    known = np.isfinite(sg) & (sg > 0)
    return np.where(known, np.clip(np.where(known, sg, M) / M, LO, HI), 1.0)


def group(sg: np.ndarray) -> np.ndarray:
    known = np.isfinite(sg) & (sg > 0)
    return np.where(~known, GROUPS[3], np.where(sg < CALM, GROUPS[0], np.where(sg < M, GROUPS[1], GROUPS[2])))


def d_stat(net: np.ndarray, w: np.ndarray) -> float | None:
    """Return per dollar of the weighted book minus the equal-size return, on the same events."""
    if not len(net) or w.sum() <= 0:
        return None
    return float((w * net).sum() / w.sum() - net.mean())


def calm_skip(net: np.ndarray, sg: np.ndarray) -> float | None:
    """Mean of the events the calm skip keeps (sigma at or above CALM, or unknown) minus the mean of all."""
    keep = ~(np.isfinite(sg) & (sg > 0) & (sg < CALM))
    return float(net[keep].mean() - net.mean()) if keep.any() and len(net) else None


def boot(sessions: np.ndarray, net: np.ndarray, w: np.ndarray, flag: np.ndarray, rng: np.random.Generator) -> dict:
    """Sessions resampled jointly: the interval of D on the unflagged events, on the flagged ones, and of their
    difference (the same resamples for all three)."""
    u, idx = np.unique(sessions, return_inverse=True)
    pick = rng.integers(0, len(u), size=(N_BOOT, len(u)))
    d = {}
    for name, m in (("unflagged", ~flag), ("flagged", flag)):
        swn, sw, sn, cnt = (np.bincount(idx, np.where(m, x, 0.0), len(u)) for x in (w * net, w, net, np.ones_like(net)))
        with np.errstate(invalid="ignore", divide="ignore"):
            d[name] = swn[pick].sum(1) / sw[pick].sum(1) - sn[pick].sum(1) / cnt[pick].sum(1)
    q = lambda x: [float(v) for v in np.nanquantile(x, [0.025, 0.975])]  # noqa: E731
    return {"d_unflagged_ci": q(d["unflagged"]), "d_flagged_ci": q(d["flagged"]),
            "d_diff_ci": q(d["unflagged"] - d["flagged"])}


def outcome(n_known_unflagged: int, ci: list[float]) -> str:
    if n_known_unflagged < MIN_KNOWN:
        return "TOO FEW"
    lo, hi = ci
    if lo > 0:
        return "HOLDS OUTSIDE THE PRICE TEST"
    return "REVERSED" if hi < 0 else "NOT SHOWN"


def table(ev: pd.DataFrame) -> list[dict]:
    rows = []
    for flag in (False, True):
        for g in GROUPS:
            s = ev[(ev.flag == flag) & (ev.grp == g)]
            rows.append({"flag": bool(flag), "sigma": g, "n": int(len(s)),
                         "mean": float(s.net.mean()) if len(s) else None,
                         "win": float((s.net > 0).mean()) if len(s) else None,
                         "stopped": float((s.net <= STOPPED).mean()) if len(s) else None})
    return rows


def load(store) -> tuple[pd.DataFrame, int]:
    ev = pd.read_csv(SRC)
    assert (ev.session.astype(str) < HOLDOUT_START).all(), "the event file holds held-out sessions"
    unknown_flag = int(ev.flag.isna().sum())
    ev = ev[ev.flag.notna()].copy()
    ev["flag"] = ev.flag.astype(str).str.lower().eq("true")
    src = pd.read_csv(ENTRIES)[["symbol", "session", "entry_ts"]].drop_duplicates(["symbol", "session"])
    ev = ev.merge(src, on=["symbol", "session"], how="left")
    ev["sigma"] = [sigma(store, r.symbol, str(r.session), pd.Timestamp(r.entry_ts)) if isinstance(r.entry_ts, str) else None
                   for r in ev.itertuples()]
    return ev.reset_index(drop=True), unknown_flag


def evaluate(ev: pd.DataFrame, unknown_flag: int = 0) -> dict:
    sg = ev.sigma.astype(float).to_numpy()
    net, flag = ev.net.to_numpy(float), ev.flag.to_numpy(bool)
    w = weights(sg)
    ev = ev.assign(grp=group(sg))
    known = np.isfinite(sg) & (sg > 0)
    b = boot(ev.session.astype(str).to_numpy(), net, w, flag, np.random.default_rng(SEED))
    res = {"id": "fade-vol-exec-v1 2026-12-16", "events": int(len(ev)), "flag_unknown_left_out": unknown_flag,
           "sessions": int(ev.session.nunique()), "sigma_known": int(known.sum()),
           "unflagged": {"n": int((~flag).sum()), "sigma_known": int((known & ~flag).sum()),
                         "equal": float(net[~flag].mean()), "d": d_stat(net[~flag], w[~flag]),
                         "calm_skip": calm_skip(net[~flag], sg[~flag]), "mean_w": float(w[~flag].mean())},
           "flagged": {"n": int(flag.sum()), "sigma_known": int((known & flag).sum()),
                       "equal": float(net[flag].mean()), "d": d_stat(net[flag], w[flag]),
                       "calm_skip": calm_skip(net[flag], sg[flag]), "mean_w": float(w[flag].mean())},
           **b, "table": table(ev), "constants": {"CALM": CALM, "M": M, "LO": LO, "HI": HI},
           "seed": SEED, "n_boot": N_BOOT}
    res["outcome"] = outcome(res["unflagged"]["sigma_known"], b["d_unflagged_ci"])
    return res


def main() -> int:
    if (OUT / "result.json").exists():
        print("already run: reports/fade_vol_exec/result.json exists (single run, prereg_fade_vol_executable_2026-12-16)")
        return 1
    from sgt.intraday.store import ParquetBarStore

    ev, unknown_flag = load(ParquetBarStore("data/alpaca"))
    res = evaluate(ev, unknown_flag)
    OUT.mkdir(parents=True, exist_ok=True)
    ev.assign(w=weights(ev.sigma.astype(float).to_numpy()))[["symbol", "session", "posted_at", "net", "flag", "sigma", "w"]] \
        .to_csv(OUT / "events.csv", index=False)
    (OUT / "result.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
