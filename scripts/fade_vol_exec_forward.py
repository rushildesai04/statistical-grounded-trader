"""Part B of prereg_fade_vol_executable_2026-12-16, as narrowed by its amendment A1 (2026-12-16, before any Part B
number existed): could the volatility group of a forward alert have been known at the decision? FEATURES ONLY: no
result of any alert is read (the input holds none), and no alert is classified by the price test or by stock loan.

    python scripts/fade_vol_exec_forward.py            # after a session's close, outside alert hours

Input (made by a read-only print from the runner):
  reports/fade_vol_exec/forward_in/events.csv   symbol, session, entry_ts, entry, sigma   (the volatility shadow, no result)
For each alert sigma is recomputed from the official minute bars (a check of this script against the shadow's own
figure) and from the one-exchange (free) minute bars, the feed the live book reads during the day.
External bytes: bars are parsed strictly, one throttled request each, cached under the output folder (data, not
results); a bar set that cannot be read leaves its field "unknown", never a guess.

2026-12-16, amendment A1: the first draft (commit 4b69e3b, never run) also counted each alert by the price test and
by the stock-loan stamp against two order sizes. Removed before any run: the owner ruled on 2026-11-26 that no
position size is invented for an alert the book did not take, that a listed zero, an absent listing and missing
data stay apart, and that the forward record's flagged / unflagged split is not computed before its decision
(`clarification_forward_borrow_split_2026-11-25.md`).
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fade_vol_exec_study import GROUPS, group  # noqa: E402
from fade_volsize_study import sigma  # noqa: E402

IN = Path("reports/fade_vol_exec/forward_in")
OUT = Path("reports/fade_vol_exec/forward")
ET = ZoneInfo("America/New_York")
THROTTLE, TIMEOUT = 1.0, 15.0                 # one request a second: far under the account's limit, outside alert hours
ALERT_HOURS = ((9, 25), (16, 10))             # no vendor request of this script inside these New York hours
NUM = ("o", "h", "l", "c")


class OneDay:
    """The registered sigma reads a bar store; this hands it one already fetched session."""

    def __init__(self, frame: pd.DataFrame) -> None:
        self.frame = frame

    def read_frame(self, symbol: str, start: date, end: date) -> pd.DataFrame:  # noqa: ARG002
        return self.frame


def in_alert_hours(now: datetime) -> bool:
    t = now.astimezone(ET)
    return t.weekday() < 5 and ALERT_HOURS[0] <= (t.hour, t.minute) < ALERT_HOURS[1]


def minute_bars(client: httpx.Client, symbol: str, session: str, feed: str, cache: Path) -> pd.DataFrame | None:
    """One session's 1-minute bars of one feed (04:00 to 20:00 New York), from the cache or one throttled request.
    None = could not be read (not cached)."""
    f = cache / f"{feed}_{symbol}_{session}.json"
    if f.exists():
        rows = json.loads(f.read_text())
    else:
        d = date.fromisoformat(session)
        lo = datetime(d.year, d.month, d.day, 4, 0, tzinfo=ET)
        time.sleep(THROTTLE)
        try:
            r = client.get(f"/v2/stocks/{symbol}/bars", params={
                "timeframe": "1Min", "feed": feed, "adjustment": "raw", "limit": 10_000,
                "start": lo.isoformat(), "end": (lo + timedelta(hours=16)).isoformat()})
            body = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            body = None
        if not isinstance(body, dict) or "bars" not in body:
            return None                                                  # not answered: unknown, not cached
        got = body["bars"] if body["bars"] is not None else []           # answered with no bar: an empty session
        if not isinstance(got, list):
            return None
        rows = [{"ts": str(x.get("t")), "low": x.get("l"), "close": x.get("c")} for x in got
                if isinstance(x, dict) and isinstance(x.get("t"), str)
                and all(isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool) for k in NUM)]
        f.write_text(json.dumps(rows))
    b = pd.DataFrame(rows, columns=["ts", "low", "close"])
    b["ts"] = pd.to_datetime(b.ts, utc=True, errors="coerce")
    return b.dropna(subset=["ts"]).sort_values("ts").reset_index(drop=True)


def recompute(ev: pd.DataFrame, client: httpx.Client, cache: Path) -> pd.DataFrame:
    """Sigma of each alert from the official and from the free-feed minute bars, with the registered function."""
    out = []
    for r in ev.itertuples():
        at = pd.Timestamp(r.entry_ts)
        at = at.tz_localize("UTC") if at.tzinfo is None else at.tz_convert("UTC")
        sip = minute_bars(client, r.symbol, str(r.session), "sip", cache)
        iex = minute_bars(client, r.symbol, str(r.session), "iex", cache)
        s_sip = sigma(OneDay(sip), r.symbol, str(r.session), at) if sip is not None and len(sip) else None
        s_iex = sigma(OneDay(iex), r.symbol, str(r.session), at) if iex is not None and len(iex) else None
        before = int((iex.ts < at).sum()) if iex is not None else None
        out.append({"symbol": r.symbol, "session": str(r.session), "sigma": r.sigma, "sigma_sip": s_sip, "sigma_iex": s_iex,
                    "sip_read": sip is not None, "iex_read": iex is not None, "iex_bars_before_entry": before})
    return pd.DataFrame(out)


def counts(t: pd.DataFrame) -> dict:
    """How often the free feed gives the group the official bars give. Every figure names its denominator in its key."""
    g = group(t.sigma.astype(float).to_numpy())
    gi = group(t.sigma_iex.astype(float).to_numpy())
    known, iknown = g != GROUPS[3], gi != GROUPS[3]
    both = known & iknown
    ratio = t.sigma_sip.astype(float) / t.sigma.astype(float)
    return {
        "alerts": int(len(t)), "sessions": int(t.session.nunique()),
        "official_group_counts": {name: int((g == name).sum()) for name in GROUPS},
        "free_feed_bars_not_read": int((~t.iex_read.astype(bool)).sum()),
        "official_bars_not_read": int((~t.sip_read.astype(bool)).sum()),
        "of_official_sigma_known": {
            "n": int(known.sum()),
            "free_feed_sigma_known": int(both.sum()),
            "free_feed_sigma_unknown": int((known & ~iknown).sum()),
            "recomputed_official_sigma_within_5pct": int((known & (np.abs(ratio - 1) <= 0.05)).sum()),
        },
        "of_both_known": {
            "n": int(both.sum()),
            "same_group": int((both & (gi == g)).sum()),
            "same_side_of_M": int((both & ((g == GROUPS[2]) == (gi == GROUPS[2]))).sum()),
        },
        "official_group_by_free_feed_group": {
            name: {other: int(((g == name) & (gi == other)).sum()) for other in GROUPS} for name in GROUPS},
    }


def main() -> int:
    if in_alert_hours(datetime.now(ET)):
        print("not run: inside alert hours (registration: read after the close, outside alert hours)")
        return 1
    from sgt.core.secrets import get_secret
    from sgt.ops import vendor_budget

    ev = pd.read_csv(IN / "events.csv", usecols=["symbol", "session", "entry_ts", "entry", "sigma"])
    cache = OUT / "bars"
    cache.mkdir(parents=True, exist_ok=True)
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    # 2026-12-16: through the vendor budget, in the diagnostic class (it yields to monitoring and to the nightly jobs;
    # a request the budget does not send is an unread session here, never a guessed one).
    with vendor_budget.client(vendor_budget.DIAGNOSTIC, base_url="https://data.alpaca.markets", headers=h,
                              timeout=TIMEOUT) as client:
        t = recompute(ev, client, cache)
    res = counts(t)
    t.to_csv(OUT / "alerts.csv", index=False)
    (OUT / "feed_agreement.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
