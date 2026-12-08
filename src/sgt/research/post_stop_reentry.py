"""Post-stop re-entry for the alert fade: RESEARCH ONLY (docs/findings/prereg_post_stop_reentry_2026-12-07.md).

The live short book takes one short per stock a day and stops watching the stock when that short is closed. This
module defines ONE candidate for a separate decision after a stop: the first short was closed by its risk rule (the
loss is taken and stays taken), and the stock later shows a NEW setup that did not exist when the stop was hit. The
new trade has its own entry, its own invalidation and its own expiry; at most one per stock a day.

Nothing here is imported by the live books (``sgt.fast``), and nothing here changes a stop, a result or a rule.
Everything is decided from completed official one-minute bars in time order: a decision at bar j reads bars <= j.

The candidate ("failed squeeze"), from the parent's stop bar onward:

1. the HIGH BAR is the bar with the highest high since the stop bar (the stop bar included; a tie goes to the later
   bar). A bar that reaches or passes that high becomes the high bar; it is never a trigger.
2. TRIGGER: the first completed bar after the stop bar that does not reach the high and CLOSES below the high bar's
   low. The stock has stopped making highs and has taken out the low of its highest minute. It must come within
   EXPIRE_MIN of the stop bar.
3. ENTRY: the open of the next bar (within ENTRY_LIMIT_MIN of the trigger bar's end, inside the entry hours, $1-50).
4. INVALIDATION: the post-stop high, never further than the registered 20% (the stop is never wider than the rule's).
5. EXIT: the invalidation, or HOLD_MIN minutes after the entry, or the close (the fade's own exit).

It ABSTAINS, with the reason on the record, when the setup cannot be read or is not a setup: no trigger in time, a
gap in the bars between the stop and the trigger (a halt: the state is unknown), no bar to enter on, a price outside
the band, an open at or above the invalidation, an invalidation closer than MIN_DIST.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import pandas as pd

STOP = 0.20                 # the fade's registered stop; the re-entry's stop is never wider
HOLD_MIN = 60               # the fade's registered hold
EXPIRE_MIN = 60             # a trigger later than this after the stop bar is no setup of this stop
ENTRY_LIMIT_MIN = 5         # the fade's own limit between a decision and its entry bar
MAX_GAP_MIN = 5             # consecutive bars further apart than this between the stop and the trigger = unknown state
MIN_DIST = 0.05             # an invalidation closer than this is inside the noise of a one-minute bar (assumption)
PRICE_MIN, PRICE_MAX = 1.0, 50.0
MAX_ATTEMPTS = 1            # per stock and day, whatever happens to it
ET = "America/New_York"

TRADE = "trade"
NO_STOP = "no parent stop"
NO_TRIGGER = "abstain: no trigger within 60 min of the stop"
GAP = "abstain: bars missing between the stop and the trigger (a halt or no data: state unknown)"
NO_ENTRY_BAR = "abstain: no bar within 5 min of the trigger"
HOURS = "abstain: entry bar outside the entry hours"
BAND = "abstain: entry price outside $1-50"
ABOVE = "abstain: opened at or above its invalidation"
TOO_CLOSE = "abstain: invalidation closer than 5%"
ABSTAIN = (NO_TRIGGER, GAP, NO_ENTRY_BAR, HOURS, BAND, ABOVE, TOO_CLOSE)


@dataclass(frozen=True)
class Setup:
    status: str                                  # TRADE, NO_STOP or one of ABSTAIN
    stop_ts: pd.Timestamp | None = None          # start of the bar that hit the parent's stop
    high: float | None = None                    # the post-stop high when the trigger came (the invalidation's source)
    high_ts: pd.Timestamp | None = None
    trigger_ts: pd.Timestamp | None = None       # start of the trigger bar; the decision exists at its END
    entry_ts: pd.Timestamp | None = None
    entry: float | None = None
    level: float | None = None                   # the re-entry's stop level
    dist: float | None = None                    # level / entry - 1


def _rth(bars: pd.DataFrame) -> pd.DataFrame:
    b = bars.copy()
    b["ts"] = pd.to_datetime(b.ts, utc=True)
    if "segment" in b:
        b = b[b.segment == "rth"]
    return b.sort_values("ts").drop_duplicates("ts").reset_index(drop=True)


def parent_stop(bars: pd.DataFrame, entry_ts, entry: float) -> int | None:
    """Index (in the RTH frame) of the bar that hit the parent's 20% stop inside its 60-minute hold, else None.
    The registered rule (``alert_fade_test.cover``): the first bar from the entry bar on whose high reaches the level."""
    b, t0 = _rth(bars), pd.Timestamp(entry_ts)
    w = b[(b.ts >= t0) & (b.ts < t0 + pd.Timedelta(minutes=HOLD_MIN))]
    hit = w[w.high >= entry * (1 + STOP) - 1e-12]
    return int(hit.index[0]) if len(hit) else None


def find_setup(bars: pd.DataFrame, entry_ts, entry: float, last_entry: time = time(15, 44),
               min_dist: float = MIN_DIST) -> Setup:
    """The one re-entry decision of a stopped parent short, from completed bars in time order. ``min_dist`` is the
    registered MIN_DIST; another value is only ever passed for the registered sensitivity table."""
    b = _rth(bars)
    i = parent_stop(b, entry_ts, entry)
    if i is None:
        return Setup(NO_STOP)
    stop_ts = b.ts[i]
    hi, hi_i = float(b.high[i]), i
    for j in range(i + 1, len(b)):
        if b.ts[j] - stop_ts > pd.Timedelta(minutes=EXPIRE_MIN):
            break
        if b.ts[j] - b.ts[j - 1] > pd.Timedelta(minutes=MAX_GAP_MIN):
            return Setup(GAP, stop_ts, hi, b.ts[hi_i])
        if float(b.high[j]) >= hi:                       # a new (or equal) high: this bar is the high bar now
            hi, hi_i = float(b.high[j]), j
            continue
        if float(b.close[j]) < float(b.low[hi_i]):
            return _enter(b, j, stop_ts, hi, hi_i, last_entry, min_dist)
    return Setup(NO_TRIGGER, stop_ts, hi, b.ts[hi_i])


def _enter(b: pd.DataFrame, j: int, stop_ts, hi: float, hi_i: int, last_entry: time, min_dist: float) -> Setup:
    base = dict(stop_ts=stop_ts, high=hi, high_ts=b.ts[hi_i], trigger_ts=b.ts[j])
    decided = b.ts[j] + pd.Timedelta(minutes=1)          # the trigger bar is complete
    if j + 1 >= len(b) or b.ts[j + 1] - decided > pd.Timedelta(minutes=ENTRY_LIMIT_MIN):
        return Setup(NO_ENTRY_BAR, **base)
    ts, px = b.ts[j + 1], float(b.open[j + 1])
    base.update(entry_ts=ts, entry=px)
    if ts.tz_convert(ET).time() > last_entry:
        return Setup(HOURS, **base)
    if not PRICE_MIN <= px <= PRICE_MAX:
        return Setup(BAND, **base)
    if px >= hi:
        return Setup(ABOVE, **base)
    level = min(hi, px * (1 + STOP))                     # never wider than the registered stop
    dist = level / px - 1
    if dist < min_dist - 1e-12:
        return Setup(TOO_CLOSE, level=level, dist=dist, **base)
    return Setup(TRADE, level=level, dist=dist, **base)


def score(bars: pd.DataFrame, s: Setup) -> dict | None:
    """The re-entry's result before costs under the fade's own bar rules: stopped at the first bar (the entry bar
    included) whose high reaches the level, covered at max(level, that bar's open); else the close of the last bar
    inside HOLD_MIN. None unless ``s`` is a trade."""
    if s.status != TRADE:
        return None
    b = _rth(bars)
    w = b[(b.ts >= s.entry_ts) & (b.ts < s.entry_ts + pd.Timedelta(minutes=HOLD_MIN))]
    if w.empty:
        return None
    hit = w[w.high >= s.level - 1e-12]
    if len(hit):
        cover, why, at = max(s.level, float(hit.open.iloc[0])), "stop", hit.ts.iloc[0]
    else:
        cover, why, at = float(w.close.iloc[-1]), "time", w.ts.iloc[-1]
    return {"cover": cover, "exit": why, "exit_ts": at, "gross": (s.entry - cover) / s.entry}


def path_class(bars: pd.DataFrame, entry_ts, entry: float) -> str | None:
    """What the stock did in the 60 minutes after the parent's stop bar, named BEFORE any result is read:
    ``kept squeezing`` (traded 20% above the stop level), ``reversed`` (traded back to the parent's entry), ``both``,
    ``neither``. A description of the population the candidate is judged on, both kinds; None without a stop."""
    b = _rth(bars)
    i = parent_stop(b, entry_ts, entry)
    if i is None:
        return None
    w = b[(b.ts > b.ts[i]) & (b.ts <= b.ts[i] + pd.Timedelta(minutes=EXPIRE_MIN))]
    up = bool(len(w)) and float(w.high.max()) >= entry * (1 + STOP) * (1 + STOP)
    down = bool(len(w)) and float(w.low.min()) <= entry
    return "both" if up and down else "kept squeezing" if up else "reversed" if down else "neither"
