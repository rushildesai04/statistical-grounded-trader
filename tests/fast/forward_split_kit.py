"""Stand-ins shared by the forward-split tests: stored lists, events, bars, the ledger's reader. No network, no real
data."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from sgt.fast import exec_model as em
from sgt.fast import forward_split as fs

UTC = timezone.utc
CALM, M = 0.015072, 0.025540
AUTO = "20 s after its stamp"


def put_list(root: Path, day: str, hhmm: str, snap: str, rows: list, received: str | None = AUTO) -> Path:
    """One stored list. ``received``: when this system stored it; None = a list stored before receipt times were kept."""
    d = root / day
    d.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows, columns=["symbol", "fee", "rebate", "avail"]).assign(snap=snap)
    if received == AUTO:
        received = (datetime.fromisoformat(snap) + timedelta(seconds=20)).isoformat()
    if received:
        df["received"] = received
    df.to_parquet(d / f"{hhmm}.parquet")
    return d / f"{hhmm}.parquet"


def at(h: int, m: int, s: int = 0, day: int = 1) -> datetime:
    return datetime(2026, 12, day, h, m, s, tzinfo=UTC)


def frame(rows: list[dict]) -> pd.DataFrame:
    base = {"symbol": "X", "session": "2026-12-01", "net": 0.0, "pt": fs.PT_NO, "pt_after": False, "label": fs.LISTED,
            "why": None, "stamp_label": None, "newer_after_cutoff": False, "sigma": np.nan, "vol_why": None, "w_up": 1.0,
            "w_calm": 1.0, "avail": np.nan, "fee": np.nan, "stamp": np.nan, "taken": False, "size": np.nan}
    return pd.DataFrame([{**base, **r} for r in rows])


def bars(lows: list[float]) -> pd.DataFrame:
    ts = pd.date_range("2026-12-01 14:30", periods=len(lows), freq="1min", tz="UTC")
    return pd.DataFrame({"ts": ts, "open": lows, "high": lows, "low": lows, "close": lows, "rth": True})


FLAT = (bars([10.0] * 16), (10.0, 9.9, 10.0))


class FakeApi:
    """Stand-in for the ledger's reader: per symbol, the day's bars and the prior closes, or a failed request."""

    def __init__(self, table):
        self.table = table

    def day(self, symbol, session):
        if self.table[symbol] == "fail":
            raise em.NoData("bars: HTTP 500")
        return self.table[symbol][0]

    def prior(self, symbol, session):
        return self.table[symbol][1]


def events(symbols: list[str], minute: int = 40) -> pd.DataFrame:
    """Alerts posted at 14:<minute - 1>:30 UTC with the forward record's entry at 14:<minute>:00."""
    n = len(symbols)
    return pd.DataFrame({"symbol": symbols, "session": ["2026-12-01"] * n, "alert_type": ["new_high"] * n,
                         "posted_at": pd.to_datetime([f"2026-12-01T14:{minute - 1}:30+00:00"] * n, utc=True),
                         "entry_ts": pd.to_datetime([f"2026-12-01T14:{minute}:00+00:00"] * n, utc=True),
                         "entry": [2.0] * n, "cost_rt": [0.0125] * n, "status": ["ok"] * n})
