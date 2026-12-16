"""Part B of prereg_fade_vol_executable_2026-12-16: composition of the forward alerts. No network, no real data, and
no result column anywhere in the inputs."""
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
    monkeypatch.setattr(sys.modules["fade_price_test_study"], "THROTTLE", 0.0)


def test_no_vendor_request_inside_alert_hours():
    assert fw.in_alert_hours(datetime(2026, 12, 16, 9, 25, tzinfo=ET)) is True
    assert fw.in_alert_hours(datetime(2026, 12, 16, 16, 9, tzinfo=ET)) is True
    assert fw.in_alert_hours(datetime(2026, 12, 16, 16, 10, tzinfo=ET)) is False
    assert fw.in_alert_hours(datetime(2026, 12, 16, 9, 24, tzinfo=ET)) is False
    assert fw.in_alert_hours(datetime(2026, 12, 19, 11, 0, tzinfo=ET)) is False        # a Saturday


def test_the_loan_class_needs_a_stamp_and_enough_shares_for_the_order():
    assert fw.loan(None, 2.0, 1250.0) == "no stamp"
    assert fw.loan(float("nan"), 2.0, 1250.0) == "no stamp"
    assert fw.loan(0, 2.0, 1250.0) == "none or too few"
    assert fw.loan(624, 2.0, 1250.0) == "none or too few"
    assert fw.loan(625, 2.0, 1250.0) == "enough"
    assert fw.loan(625, 2.0, 5000.0) == "none or too few"
    assert fw.loan(625, 0.0, 1250.0) == "no stamp"


def test_reach_never_guesses():
    assert fw.reach(None, "enough") == "unknown"
    assert fw.reach(False, "no stamp") == "unknown"
    assert fw.reach(True, "enough") == "under the price test"
    assert fw.reach(False, "enough") == "sellable at the bid, shares listed"
    assert fw.reach(False, "none or too few") == "not under the price test, no shares"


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


def test_classify_and_counts_read_no_result_and_use_only_what_was_known_at_the_entry(tmp_path):
    rng = np.random.default_rng(5)
    jumpy = (10 * np.exp(np.cumsum(rng.normal(0, 0.04, 40)))).tolist()                  # sigma about 0.04: M and above
    calm = (10 * np.exp(np.cumsum(rng.normal(0, 0.005, 40)))).tolist()                  # sigma about 0.005: under CALM
    day = "2026-12-01"
    daily_fell = {"bars": [{"t": "2026-11-27T05:00:00Z", "l": 9.0, "c": 10.0}, {"t": "2026-11-30T05:00:00Z", "l": 8.0, "c": 9.5}]}
    daily_flat = {"bars": [{"t": "2026-11-27T05:00:00Z", "l": 9.9, "c": 10.0}, {"t": "2026-11-30T05:00:00Z", "l": 9.8, "c": 10.0}]}
    c = Client({("AAA", "1Day", "sip"): Answer(200, daily_fell), ("BBB", "1Day", "sip"): Answer(200, daily_flat),
                ("AAA", "1Min", "sip"): Answer(200, {"bars": minutes(f"{day} 14:30", jumpy)}),
                ("AAA", "1Min", "iex"): Answer(200, {"bars": minutes(f"{day} 14:30", jumpy[:5])}),     # too few free-feed bars
                ("BBB", "1Min", "sip"): Answer(200, {"bars": minutes(f"{day} 14:30", calm)}),
                ("BBB", "1Min", "iex"): Answer(200, {"bars": minutes(f"{day} 14:30", calm)})})
    at = pd.Timestamp(f"{day} 15:10", tz="UTC")
    from fade_volsize_study import sigma
    ev = pd.DataFrame({"symbol": ["AAA", "BBB", "CCC"], "session": [day] * 3, "entry_ts": [str(at)] * 3, "entry": [10.0, 10.0, 5.0],
                       "sigma": [sigma(fw.OneDay(fw.minute_bars(c, "AAA", day, "sip", tmp_path)), "AAA", day, at),
                                 sigma(fw.OneDay(fw.minute_bars(c, "BBB", day, "sip", tmp_path)), "BBB", day, at), np.nan]})
    stamps = pd.DataFrame({"symbol": ["AAA", "BBB", "BBB"], "session": [day] * 3,
                           "posted_at": ["2026-12-01T15:09:00+00:00", "2026-12-01T15:09:10+00:00", "2026-12-01T16:00:00+00:00"],
                           "ib_avail": [1000, 100, 999999]})
    assert "net" not in ev and "net" not in stamps
    t = fw.classify(ev, stamps, c, tmp_path)
    a, b, cc = (t[t.symbol == s].iloc[0] for s in ("AAA", "BBB", "CCC"))
    assert a.flag is True and a.loan_1250 == "enough" and a.loan_5000 == "enough"       # yesterday fell 10%: carried
    assert b.flag is False and b.loan_1250 == "none or too few"                          # the FIRST stamp of the day decides
    assert cc.flag is None and cc.loan_1250 == "no stamp"                                # no bars at all: unknown
    assert np.isnan(a.sigma_iex) or a.sigma_iex is None                                  # five free-feed bars: not computable
    assert b.sigma_iex == pytest.approx(b.sigma)
    r = fw.counts(t)
    assert r["alerts"] == 3
    g = r["by_group"]["1250"]
    assert g[st.GROUPS[2]]["under the price test"] == 1 and g[st.GROUPS[2]]["all"] == 1
    assert g[st.GROUPS[0]]["not under the price test, no shares"] == 1
    assert g[st.GROUPS[3]]["unknown"] == 1
    assert r["feed"]["official_sigma_known"] == 2 and r["feed"]["free_feed_sigma_known"] == 1
    assert r["feed"]["jumpy_official"] == 1 and r["feed"]["jumpy_official_and_free_feed"] == 0
    assert sum(1 for x in c.calls if x[1] == "1Day") == 3                                # one daily read a stock


def test_main_refuses_inside_alert_hours(monkeypatch, capsys):
    monkeypatch.setattr(fw, "in_alert_hours", lambda now: True)
    assert fw.main() == 1
    assert "not run" in capsys.readouterr().out
