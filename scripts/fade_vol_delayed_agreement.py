"""Part C of prereg_fade_vol_executable_2026-12-16 (registered 2026-12-16 16:28 ET, before any Part C number): does
the volatility group from official minute bars as they stand 16 minutes before the entry equal the registered group?
FEATURES ONLY: no result of any alert is read (the input holds none); nothing by the price test or by stock loan.

    python scripts/fade_vol_delayed_agreement.py      # once; refuses a second run while its output exists

Input: reports/fade_vol_exec/forward_in/events.csv (symbol, session, entry_ts, entry, sigma) and the official bar
sets Part B saved under reports/fade_vol_exec/forward/bars. No vendor request: a bar set that is not on disk leaves
the delayed sigma unknown, never a guess.
One definition change, no other: the registered sigma function with the knowledge time = entry minus DELAY.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fade_vol_exec_forward import IN, OUT, OneDay, minute_bars  # noqa: E402
from fade_vol_exec_study import GROUPS, group  # noqa: E402
from fade_volsize_study import sigma  # noqa: E402

DELAY = pd.Timedelta(minutes=16)      # the vendor's 15-minute term plus one minute for the bar to be complete and served
KNOWN_MIN, SIDE_MIN = 0.90, 0.90      # the registered reading rule (working thresholds, no measurement behind them)
RESULT = OUT / "delayed_agreement.json"


def delayed(ev: pd.DataFrame, cache: Path) -> pd.DataFrame:
    """Delayed sigma of each alert from the saved official bars. A missing bar file = not read = unknown."""
    out = []
    for r in ev.itertuples():
        at = pd.Timestamp(r.entry_ts)
        at = at.tz_localize("UTC") if at.tzinfo is None else at.tz_convert("UTC")
        on_disk = (cache / f"sip_{r.symbol}_{r.session}.json").exists()
        bars = minute_bars(None, r.symbol, str(r.session), "sip", cache) if on_disk else None   # never a request
        s = sigma(OneDay(bars), r.symbol, str(r.session), at - DELAY) if bars is not None and len(bars) else None
        out.append({"symbol": r.symbol, "session": str(r.session), "sigma": r.sigma, "sigma_delayed": s,
                    "bars_read": bars is not None})
    return pd.DataFrame(out)


def counts(t: pd.DataFrame) -> dict:
    """Every figure names its denominator in its key. `reading` applies the registered rule and nothing else."""
    g = group(t.sigma.astype(float).to_numpy())
    gd = group(t.sigma_delayed.astype(float).to_numpy())
    known, dknown = g != GROUPS[3], gd != GROUPS[3]
    both = known & dknown
    side = both & ((g == GROUPS[2]) == (gd == GROUPS[2]))
    jumpy = known & (g == GROUPS[2])
    n, nb = int(known.sum()), int(both.sum())
    share_known = nb / n if n else None
    share_side = int(side.sum()) / nb if nb else None
    ok = share_known is not None and share_side is not None and share_known >= KNOWN_MIN and share_side >= SIDE_MIN
    return {
        "alerts": int(len(t)), "sessions": int(t.session.nunique()),
        "official_bars_not_on_disk": int((~t.bars_read.astype(bool)).sum()),
        "delay_minutes": int(DELAY.total_seconds() // 60),
        "of_registered_sigma_known": {"n": n, "delayed_sigma_known": nb, "delayed_sigma_unknown": int((known & ~dknown).sum()),
                                      "share_known": share_known},
        "of_both_known": {"n": nb, "same_group": int((both & (gd == g)).sum()), "same_side_of_M": int(side.sum()),
                          "wrong_side_reads_at_or_above_M": int((both & (g != GROUPS[2]) & (gd == GROUPS[2])).sum()),
                          "wrong_side_reads_below_M": int((both & (g == GROUPS[2]) & (gd != GROUPS[2])).sum()),
                          "share_same_side": share_side},
        "of_registered_M_and_above": {"n": int(jumpy.sum()), "delayed_at_or_above_M": int((jumpy & (gd == GROUPS[2])).sum()),
                                      "delayed_below_M": int((jumpy & dknown & (gd != GROUPS[2])).sum()),
                                      "delayed_unknown": int((jumpy & ~dknown).sum())},
        "registered_group_by_delayed_group": {
            name: {other: int(((g == name) & (gd == other)).sum()) for other in GROUPS} for name in GROUPS},
        "rule": {"known_min": KNOWN_MIN, "same_side_min": SIDE_MIN},
        "reading": "A STAND-IN WORTH ONE FORWARD SHADOW" if ok else "NOT A STAND-IN",
    }


def main() -> int:
    if RESULT.exists():
        print(f"not run: {RESULT} exists (Part C is run once)")
        return 1
    ev = pd.read_csv(IN / "events.csv", usecols=["symbol", "session", "entry_ts", "entry", "sigma"])
    t = delayed(ev, OUT / "bars")
    res = counts(t)
    t.to_csv(OUT / "delayed_alerts.csv", index=False)
    RESULT.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
