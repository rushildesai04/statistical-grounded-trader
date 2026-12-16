"""Part B of prereg_fade_vol_executable_2026-12-16 (as narrowed by amendment A1): could the volatility group have been
known from the free feed. No network, no real data, no result column, and no price-test or stock-loan class."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_vol_exec_forward as fw  # noqa: E402
import fade_vol_exec_study as st  # noqa: E402

ET = ZoneInfo("America/New_York")


class Answer:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class Client:
    """Stand-in for the data vendor: answers by (symbol, timeframe, feed)."""

    def __init__(self, table):
        self.table, self.calls = table, []

    def get(self, path, params):
        sym = path.split("/")[3]
        self.calls.append((sym, params["timeframe"], params["feed"]))
        return self.table.get((sym, params["timeframe"], params["feed"]), Answer(500, {}))


def minutes(start, closes, low=None):
    t0 = pd.Timestamp(start, tz="UTC")
    return [{"t": (t0 + pd.Timedelta(minutes=i)).isoformat(), "o": c, "h": c, "l": (low if low is not None else c), "c": c}
            for i, c in enumerate(closes)]


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(fw, "THROTTLE", 0.0)


def test_no_vendor_request_inside_alert_hours():
    assert fw.in_alert_hours(datetime(2026, 12, 16, 9, 25, tzinfo=ET)) is True
    assert fw.in_alert_hours(datetime(2026, 12, 16, 16, 9, tzinfo=ET)) is True
    assert fw.in_alert_hours(datetime(2026, 12, 16, 16, 10, tzinfo=ET)) is False
    assert fw.in_alert_hours(datetime(2026, 12, 16, 9, 24, tzinfo=ET)) is False
    assert fw.in_alert_hours(datetime(2026, 12, 19, 11, 0, tzinfo=ET)) is False        # a Saturday


def test_no_alert_is_classified_by_price_test_or_stock_loan():
    """Amendment A1: the owner's 2026-11-26 rulings. The script holds no such class and reads no stamp."""
    src = Path(fw.__file__).read_text()
    code = src[src.index("from __future__"):]
    for word in ("ib_avail", "price_test", "stamps", "loan", "SIZES", "net"):
        assert word not in code, word
    for name in ("loan", "reach", "classify", "SIZES"):
        assert not hasattr(fw, name)


def test_minute_bars_tell_an_empty_session_from_an_unanswered_request(tmp_path):
    c = Client({("AAA", "1Min", "iex"): Answer(200, {"bars": None}),
                ("BBB", "1Min", "iex"): Answer(200, ValueError("not json")),
                ("CCC", "1Min", "iex"): Answer(200, {"bars": [{"t": "2026-12-01T15:00:00Z", "o": 1, "h": 1, "l": 1, "c": 1},
                                                             {"t": "2026-12-01T15:01:00Z", "o": 1, "h": 1, "l": True, "c": 1},
                                                             "junk"]})})
    empty = fw.minute_bars(c, "AAA", "2026-12-01", "iex", tmp_path)
    assert empty is not None and len(empty) == 0
    assert fw.minute_bars(c, "BBB", "2026-12-01", "iex", tmp_path) is None
    assert fw.minute_bars(c, "ZZZ", "2026-12-01", "iex", tmp_path) is None             # a 500 answer
    assert not (tmp_path / "iex_BBB_2026-12-01.json").exists()                          # a failure is never cached
    good = fw.minute_bars(c, "CCC", "2026-12-01", "iex", tmp_path)
    assert len(good) == 1                                                               # a boolean price and junk are dropped
    n = len(c.calls)
    fw.minute_bars(c, "CCC", "2026-12-01", "iex", tmp_path)
    assert len(c.calls) == n                                                            # the second read is the cache


def test_recompute_and_counts_read_features_only(tmp_path):
    rng = np.random.default_rng(5)
    jumpy = (10 * np.exp(np.cumsum(rng.normal(0, 0.04, 40)))).tolist()                  # sigma about 0.04: M and above
    calm = (10 * np.exp(np.cumsum(rng.normal(0, 0.005, 40)))).tolist()                  # sigma about 0.005: under CALM
    mid = (10 * np.exp(np.cumsum(rng.normal(0, 0.02, 40)))).tolist()                    # official: CALM to under M
    day = "2026-12-01"
    c = Client({("AAA", "1Min", "sip"): Answer(200, {"bars": minutes(f"{day} 14:30", jumpy)}),
                ("AAA", "1Min", "iex"): Answer(200, {"bars": minutes(f"{day} 14:30", jumpy[:5])}),     # too few free-feed bars
                ("BBB", "1Min", "sip"): Answer(200, {"bars": minutes(f"{day} 14:30", calm)}),
                ("BBB", "1Min", "iex"): Answer(200, {"bars": minutes(f"{day} 14:30", calm)}),
                ("DDD", "1Min", "sip"): Answer(200, {"bars": minutes(f"{day} 14:30", mid)}),
                ("DDD", "1Min", "iex"): Answer(200, {"bars": minutes(f"{day} 14:30", jumpy)})})        # the free feed says jumpy
    at = pd.Timestamp(f"{day} 15:10", tz="UTC")
    from fade_volsize_study import sigma

    def official(sym):
        return sigma(fw.OneDay(fw.minute_bars(c, sym, day, "sip", tmp_path)), sym, day, at)

    ev = pd.DataFrame({"symbol": ["AAA", "BBB", "CCC", "DDD"], "session": [day] * 4, "entry_ts": [str(at)] * 4,
                       "entry": [10.0, 10.0, 5.0, 10.0], "sigma": [official("AAA"), official("BBB"), np.nan, official("DDD")]})
    assert st.group(ev.sigma.to_numpy()).tolist() == [st.GROUPS[2], st.GROUPS[0], st.GROUPS[3], st.GROUPS[1]]
    assert "net" not in ev
    t = fw.recompute(ev, c, tmp_path)
    assert list(t.columns) == ["symbol", "session", "sigma", "sigma_sip", "sigma_iex", "sip_read", "iex_read", "iex_bars_before_entry"]
    a, b, cc, d = (t[t.symbol == x].iloc[0] for x in ("AAA", "BBB", "CCC", "DDD"))
    assert a.sigma_iex is None or np.isnan(a.sigma_iex)                                  # five free-feed bars: not computable
    assert a.iex_bars_before_entry == 5
    assert b.sigma_iex == pytest.approx(b.sigma) and b.sigma_sip == pytest.approx(b.sigma)
    assert not cc.sip_read and not cc.iex_read                                           # no answer: unknown, never a guess
    r = fw.counts(t)
    assert r["alerts"] == 4 and r["free_feed_bars_not_read"] == 1 and r["official_bars_not_read"] == 1
    assert r["official_group_counts"] == {st.GROUPS[0]: 1, st.GROUPS[1]: 1, st.GROUPS[2]: 1, st.GROUPS[3]: 1}
    k = r["of_official_sigma_known"]
    assert k == {"n": 3, "free_feed_sigma_known": 2, "free_feed_sigma_unknown": 1, "recomputed_official_sigma_within_5pct": 3}
    assert r["of_both_known"] == {"n": 2, "same_group": 1, "same_side_of_M": 1}
    x = r["official_group_by_free_feed_group"]
    assert x[st.GROUPS[2]][st.GROUPS[3]] == 1 and x[st.GROUPS[1]][st.GROUPS[2]] == 1 and x[st.GROUPS[0]][st.GROUPS[0]] == 1
    assert sum(sum(v.values()) for v in x.values()) == r["alerts"]                       # the table adds to the population
    assert all(call[1] == "1Min" for call in c.calls)                                    # no daily read: no price-test flag


def test_main_refuses_inside_alert_hours(monkeypatch, capsys):
    monkeypatch.setattr(fw, "in_alert_hours", lambda now: True)
    assert fw.main() == 1
    assert "not run" in capsys.readouterr().out
