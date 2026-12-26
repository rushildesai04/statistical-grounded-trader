"""scripts/gainer_reversal_study.py: the development leg on SYNTHETIC bars (no vendor call, no real outcome)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import gainer_reversal_study as g  # noqa: E402

SESSIONS = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2025-07-01", periods=30)]


def bars(symbol: str, closes: list[float], volume: float = 1_000_000.0, skip: tuple[int, ...] = ()) -> pd.DataFrame:
    rows = [(symbol, SESSIONS[i], c, c, c, c, volume) for i, c in enumerate(closes) if i not in skip]
    return pd.DataFrame(rows, columns=["symbol", "day", "open", "high", "low", "close", "volume"])


def events(*frames: pd.DataFrame, keys=frozenset()) -> pd.DataFrame:
    raw = pd.concat(frames, ignore_index=True)
    return g.dev_events(g.panel(raw, raw), SESSIONS, set(keys), first=SESSIONS[0], last=SESSIONS[-1])


def test_universe_filter_is_the_registered_one():
    ok = {"symbol": "ABCD", "name": "Abcd Inc. Common Stock", "exchange": "NASDAQ"}
    assert g.common_stock(ok)
    for change in ({"symbol": "ABCDW"}, {"symbol": "AB.C"}, {"symbol": "ABCDEF"}, {"name": "Abcd Acquisition Units"},
                   {"name": "Abcd ETF"}, {"name": "Abcd Trust"}, {"exchange": "OTC"}, {"name": None}, {"symbol": 7}):
        assert not g.common_stock({**ok, **change})
    assert g.common_stock({**ok, "symbol": "ABCDE"})


def test_event_and_both_horizons_are_the_short_return():
    closes = [10.0] * 5 + [14.0, 12.6] + [12.6] * 3 + [7.0] + [7.0] * 19
    ev = events(bars("AAA", closes))
    assert list(ev.day) == [SESSIONS[5]]
    assert ev.S1[0] == pytest.approx(0.10) and ev.S5[0] == pytest.approx(0.50)


def test_thresholds_price_band_and_dollar_volume():
    flat = [10.0] * 5
    assert events(bars("LOW", flat + [12.9] * 25)).empty                        # +29%
    assert events(bars("PEN", [0.5] * 5 + [0.9] * 25)).empty                    # under $1
    assert events(bars("BIG", [40.0] * 5 + [60.0] * 25)).empty                  # over $50
    assert events(bars("THN", flat + [14.0] * 25, volume=50_000.0)).empty       # $700k traded
    assert len(events(bars("YES", flat + [13.0] * 25))) == 1


def test_first_such_day_in_six_sessions_and_a_missing_previous_session():
    again = [10.0] * 5 + [14.0, 10.0, 10.0, 14.0] + [10.0] * 5 + [14.0] + [14.0] * 15
    assert list(events(bars("REP", again)).day) == [SESSIONS[5], SESSIONS[14]]
    assert events(bars("GAP", [10.0] * 5 + [14.0] * 25, skip=(4,))).empty        # gain spans a missing session


def test_a_symbol_near_a_channel_alert_day_never_takes_part():
    closes = [10.0] * 10 + [14.0] * 20
    for off in (-5, 0, 5):
        assert events(bars("AAA", closes), keys={("AAA", SESSIONS[10 + off])}).empty
    assert len(events(bars("AAA", closes), keys={("AAA", SESSIONS[16]), ("BBB", SESSIONS[10])})) == 1


def test_missing_exit_takes_the_next_close_else_unresolved():
    closes = [10.0] * 5 + [14.0] + [7.0] * 24
    assert events(bars("HLT", closes, skip=(6,))).S1[0] == pytest.approx(0.50)
    gone = bars("DEL", closes)
    gone = gone[gone.day <= SESSIONS[5]]
    assert np.isnan(events(gone).S1[0]) and np.isnan(events(gone).S5[0])


def test_short_loss_is_clipped():
    assert events(bars("SQZ", [10.0] * 5 + [14.0, 140.0] + [140.0] * 23)).S1[0] == pytest.approx(-0.95)


def test_bootstrap_bound_is_by_session_and_seeded():
    v = np.array([0.02, 0.03, 0.01, 0.04, -0.5, -0.5])
    d = np.array(["a", "b", "c", "d", "e", "e"])
    one, two = g.boot(v, d), g.boot(v, d)
    assert one == two and one["sessions"] == 5 and one["lower"] < one["mean"]
    assert g.boot(np.array([0.1, np.nan]), np.array(["a", "a"]))["lower"] is None
    assert g.boot(np.array([np.nan]), np.array(["a"]))["n"] == 0


def test_gate_needs_enough_events_and_a_positive_hedged_bound():
    iwm = pd.DataFrame({"day": SESSIONS, "close": 100.0})
    n = g.MIN_DEV
    ev = pd.DataFrame({"symbol": [f"S{k}" for k in range(n)], "day": [SESSIONS[k % 20] for k in range(n)],
                       "i": [k % 20 for k in range(n)], "close": 5.0, "gain": 0.4,
                       "S1": 0.05 + 0.001 * (np.arange(n) % 7), "S5": -0.02})
    rep = g.dev_report(ev, iwm, SESSIONS)
    assert rep["gate_passed_for"] == ["S1"] and rep["horizons"]["S5"]["gate"] is False
    assert rep["horizons"]["S1"]["net"]["mean"] == pytest.approx(ev.S1.mean() - g.COST_DEV)
    few = g.dev_report(ev.iloc[: n - 1], iwm, SESSIONS)
    assert few["gate_passed_for"] == [] and few["verdict"].startswith("NO GATE")


def test_hedge_adds_the_market_return():
    iwm = pd.DataFrame({"day": SESSIONS, "close": [100.0] * 5 + [110.0] * 25})
    assert g.market_leg(iwm, SESSIONS, pd.Series([4, 6]), 1) == pytest.approx([0.10, 0.0])


def test_parse_bars_drops_malformed_rows():
    page = {"bars": {"AAA": [{"t": "2026-01-02T05:00:00Z", "o": 1, "h": 2, "l": 1, "c": 2, "v": 10},
                             {"t": "2026-01-03T05:00:00Z", "o": 1, "h": 0.5, "l": 1, "c": 2, "v": 10},
                             {"t": "2026-01-04T05:00:00Z", "o": "x", "h": 2, "l": 1, "c": 2, "v": 10}, 7],
                     "BBB": "no", 5: []}}
    assert g.parse_bars(page) == [("AAA", "2026-01-02", 1.0, 2.0, 1.0, 2.0, 10.0)]
    assert g.parse_bars({"bars": None}) == [] and g.parse_bars([]) == []


def test_dev_refuses_a_second_run(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / g.OUT).mkdir(parents=True)
    (tmp_path / g.OUT / "result_dev.json").write_text("{}")
    monkeypatch.setattr(g, "_client", lambda: pytest.fail("no vendor call on a refused run"))
    assert g.main(["dev"]) == 2 and (tmp_path / g.OUT / "result_dev.json").read_text() == "{}"


def test_one_symbol_list_never_reads_the_cache_of_another(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "CACHE", tmp_path)
    page = {"bars": {"AAA": [{"t": "2026-01-02T05:00:00Z", "o": 1, "h": 2, "l": 1, "c": 2, "v": 10}]}}
    monkeypatch.setattr(g, "_get", lambda client, url, params: page)
    assert list(g.fetch_daily(None, ["AAA"], "split").symbol) == ["AAA"]
    with pytest.raises(RuntimeError):                    # same tag, other list: refused, never answered from AAA
        g.fetch_daily(None, ["IWM"], "split")
    page["bars"] = {"IWM": page["bars"]["AAA"]}
    assert list(g.fetch_daily(None, ["IWM"], "split", tag="iwm").symbol) == ["IWM"]
