"""Part B of prereg_fade_vol_executable_2026-12-16: the forward alerts by volatility group and by what a real account
could have done at the alert. COMPOSITION ONLY: no result of any alert is read (the inputs hold none).

    python scripts/fade_vol_exec_forward.py            # after a session's close, outside alert hours

Inputs (made by read-only prints from the runner, see `forward_in/README` written beside them):
  reports/fade_vol_exec/forward_in/events.csv   symbol, session, entry_ts, entry, sigma   (the volatility shadow, no result)
  reports/fade_vol_exec/forward_in/stamps.csv   symbol, session, posted_at, ib_avail      (the stock-loan stamp of each alert row)
For each alert: the price-test flag at the entry (official daily and minute bars), the stock-loan class at two order
sizes, and sigma recomputed from the official minute bars and from the one-exchange (free) minute bars, to see
whether the group could have been known at the decision from the feed the live book reads.
External bytes: bars are parsed strictly, one throttled request each, cached under the output folder (data, not
results); a bar set that cannot be read leaves its field "unknown", never a guess.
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
from fade_price_test_study import daily_bars, price_test  # noqa: E402
from fade_vol_exec_study import GROUPS, group  # noqa: E402
from fade_volsize_study import sigma  # noqa: E402

IN = Path("reports/fade_vol_exec/forward_in")
OUT = Path("reports/fade_vol_exec/forward")
ET = ZoneInfo("America/New_York")
THROTTLE, TIMEOUT = 1.0, 15.0                 # one request a second: far under the account's limit, outside alert hours
SIZES = (1250.0, 5000.0)                      # dollars of one short: today's 1.25% of the book, and the full 5%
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


def rth(b: pd.DataFrame) -> pd.DataFrame:
    t = b.ts.dt.tz_convert(ET)
    m = t.dt.hour * 60 + t.dt.minute
    return b[(m >= 570) & (m < 960)]


def loan(avail: object, entry: float, dollars: float) -> str:
    """The stock-loan stamp against the shares one short of ``dollars`` needs."""
    if avail is None or (isinstance(avail, float) and np.isnan(avail)):
        return "no stamp"
    if not entry or entry <= 0:
        return "no stamp"
    return "enough" if float(avail) >= dollars / entry else "none or too few"


def reach(flag: object, loan_class: str) -> str:
    """What a real account could have done at the alert, from the two records."""
    if flag is None or loan_class == "no stamp":
        return "unknown"
    if flag is True:
        return "under the price test"
    return "sellable at the bid, shares listed" if loan_class == "enough" else "not under the price test, no shares"


def classify(ev: pd.DataFrame, stamps: pd.DataFrame, client: httpx.Client, cache: Path) -> pd.DataFrame:
    st = stamps.sort_values("posted_at").drop_duplicates(["symbol", "session"], keep="first").set_index(["symbol", "session"])
    span = ev.groupby("symbol").session.agg(["min", "max"])
    daily = {sym: daily_bars(client, sym, date.fromisoformat(str(v["min"])) - timedelta(days=20),
                             date.fromisoformat(str(v["max"])), cache) for sym, v in span.iterrows()}
    out = []
    for r in ev.itertuples():
        at = pd.Timestamp(r.entry_ts)
        at = at.tz_localize("UTC") if at.tzinfo is None else at.tz_convert("UTC")
        d = daily[r.symbol]
        prev = d[d.d < str(r.session)]
        sip = minute_bars(client, r.symbol, str(r.session), "sip", cache)
        iex = minute_bars(client, r.symbol, str(r.session), "iex", cache)
        flag = None
        if len(prev) and sip is not None:
            flag = price_test(rth(sip), at, float(prev.close.iloc[-1]), float(prev.low.iloc[-1]),
                              float(prev.close.iloc[-2]) if len(prev) > 1 else None)
        s_sip = sigma(OneDay(sip), r.symbol, str(r.session), at) if sip is not None and len(sip) else None
        s_iex = sigma(OneDay(iex), r.symbol, str(r.session), at) if iex is not None and len(iex) else None
        avail = st.ib_avail.get((r.symbol, str(r.session))) if (r.symbol, str(r.session)) in st.index else None
        row = {"symbol": r.symbol, "session": str(r.session), "sigma": r.sigma, "sigma_sip": s_sip, "sigma_iex": s_iex,
               "iex_read": iex is not None, "flag": flag}
        for dollars in SIZES:
            row[f"loan_{int(dollars)}"] = loan(avail, float(r.entry), dollars)
        out.append(row)
    return pd.DataFrame(out)


def counts(t: pd.DataFrame) -> dict:
    g = group(t.sigma.astype(float).to_numpy())
    gi = group(t.sigma_iex.astype(float).to_numpy())
    res = {"alerts": int(len(t)), "sessions": int(t.session.nunique()), "by_group": {}, "feed": {}}
    for dollars in SIZES:
        col = f"loan_{int(dollars)}"
        r = np.array([reach(f, lc) for f, lc in zip(t.flag.tolist(), t[col].tolist(), strict=True)])
        res["by_group"][str(int(dollars))] = {
            name: {k: int(((g == name) & (r == k)).sum()) for k in sorted(set(r))} | {"all": int((g == name).sum())}
            for name in GROUPS}
    known = g != GROUPS[3]
    res["feed"] = {
        "official_sigma_known": int(known.sum()),
        "free_feed_sigma_known": int((known & (gi != GROUPS[3])).sum()),
        "same_side_of_M": int((known & (gi != GROUPS[3]) & ((g == GROUPS[2]) == (gi == GROUPS[2]))).sum()),
        "same_group": int((known & (gi == g)).sum()),
        "jumpy_official": int((g == GROUPS[2]).sum()),
        "jumpy_official_and_free_feed": int(((g == GROUPS[2]) & (gi == GROUPS[2])).sum()),
        "jumpy_free_feed_only": int(((g != GROUPS[2]) & known & (gi == GROUPS[2])).sum()),
        "recomputed_official_sigma_within_5pct": int((known & (np.abs(t.sigma_sip.astype(float) / t.sigma.astype(float) - 1) <= 0.05)).sum()),
    }
    return res


def main() -> int:
    if in_alert_hours(datetime.now(ET)):
        print("not run: inside alert hours (registration: composition is read after the close, outside alert hours)")
        return 1
    from sgt.core.secrets import get_secret

    ev = pd.read_csv(IN / "events.csv", usecols=["symbol", "session", "entry_ts", "entry", "sigma"])
    stamps = pd.read_csv(IN / "stamps.csv", usecols=["symbol", "session", "posted_at", "ib_avail"])
    cache = OUT / "bars"
    cache.mkdir(parents=True, exist_ok=True)
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    with httpx.Client(base_url="https://data.alpaca.markets", headers=h, timeout=TIMEOUT) as client:
        t = classify(ev, stamps, client, cache)
    res = counts(t)
    t.to_csv(OUT / "alerts.csv", index=False)
    (OUT / "composition.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
