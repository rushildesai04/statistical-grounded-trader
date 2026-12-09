"""The alert-path diagnostic's measures on bars whose answer is known by construction (no market data is read).

Registration: docs/findings/prereg_alert_path_diagnostic_2026-12-09.md."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import alert_path_diagnostic as d  # noqa: E402


def bars(rows, start="2026-03-02 14:00", segment="rth"):
    """rows: (open, high, low, close) per minute from ``start`` (UTC; 14:30 UTC = 09:30 ET)."""
    ts = pd.date_range(start, periods=len(rows), freq="1min", tz="UTC")
    seg = [("rth" if t.hour * 60 + t.minute >= 14 * 60 + 30 else "pre") for t in ts] if segment == "rth" else [segment] * len(rows)
    o, h, lo, c = zip(*rows)
    return pd.DataFrame({"ts": ts, "open": o, "high": h, "low": lo, "close": c, "segment": seg})


def flat(px, n):
    return [(px, px, px, px)] * n


def test_run_up_delay_horizons_and_the_path_are_what_the_bars_say():
    # 14:00-14:59 at 8.00; 15:00-15:14 at 9.00; 15:15-15:19 at 10.00 (the run); the alert posts at 15:20:30;
    # entry bar 15:21 opens 10.50; then a fall to 9.45 by minute 10, back to 10.08 at 30, 9.87 at 60.
    b = bars(flat(8.0, 60) + flat(9.0, 15) + flat(10.0, 6)                       # .. 15:20 (the bar containing T)
             + [(10.5, 10.6, 10.4, 10.5)] + flat(10.3, 4) + flat(10.0, 5) + [(9.6, 9.6, 9.45, 9.5)] + flat(9.8, 19)
             + flat(10.08, 30) + flat(9.87, 40))
    posted, t0 = pd.Timestamp("2026-03-02 15:20:30", tz="UTC"), pd.Timestamp("2026-03-02 15:21", tz="UTC")
    m = d.measure(b, posted, t0, 10.5)
    assert m["lag_s"] == 30
    assert m["runup_5"] == pytest.approx(10.0 / 9.0 - 1)        # last complete bar 15:19 (10.00) against 15:14 (9.00)
    assert m["runup_15"] == pytest.approx(10.0 / 9.0 - 1)       # 15:04 is 9.00
    assert m["runup_60"] == pytest.approx(10.0 / 8.0 - 1)       # 14:19 is 8.00
    assert m["delay"] == pytest.approx(10.5 / 10.0 - 1)         # posting to the registered entry
    assert m["long_5"] == pytest.approx(10.0 / 10.5 - 1) and m["long_15"] == pytest.approx(9.8 / 10.5 - 1)
    assert m["long_30"] == pytest.approx(10.08 / 10.5 - 1) and m["long_60"] == pytest.approx(9.87 / 10.5 - 1)
    assert m["long_close"] == pytest.approx(9.87 / 10.5 - 1)
    assert m["low"] == pytest.approx((10.5 - 9.45) / 10.5) and m["t_low"] == 10
    assert m["high"] == pytest.approx((10.6 - 10.5) / 10.5) and m["t_high"] == 0
    assert m["stopped"] == 0 and m["rule_gross"] == m["nostop_gross"] == pytest.approx((10.5 - 10.08) / 10.5)


def test_the_registered_stop_is_the_fade_tests_cover_and_a_gap_is_paid_in_full():
    b = bars(flat(10.0, 40) + [(10.0, 10.1, 9.9, 10.0)] + flat(10.5, 3) + [(12.6, 13.0, 12.5, 12.8)] + flat(9.0, 70),
             start="2026-03-02 14:30")
    t0 = pd.Timestamp("2026-03-02 15:10", tz="UTC")
    m = d.measure(b, t0 - pd.Timedelta(seconds=20), t0, 10.0)
    assert m["stopped"] == 1 and m["rule_gross"] == pytest.approx((10.0 - 12.6) / 10.0)      # opened through 12.00
    assert m["nostop_gross"] == pytest.approx(0.10)                                          # stopped, then right
    t = d.add_nets(pd.DataFrame([{**m, "cost_rt": 0.01}]))
    assert t.rule_net[0] == pytest.approx(-0.26 - 0.01 - d.LOCATE)
    assert t.long_net_60[0] == pytest.approx(9.0 / 10.0 - 1 - 0.01)                          # a long pays no locate
    assert t.short_net_60[0] == pytest.approx(0.10 - 0.01 - d.LOCATE)


def test_missing_bars_give_no_number_and_an_alert_before_any_bar_has_no_run_up():
    b = bars(flat(10.0, 30), start="2026-03-02 14:30")
    m = d.measure(b, pd.Timestamp("2026-03-02 14:30:05", tz="UTC"), pd.Timestamp("2026-03-02 14:31", tz="UTC"), 10.0)
    assert np.isnan(m["runup_5"]) and np.isnan(m["delay"])                       # no bar had completed at the posting
    late = d.measure(b, pd.Timestamp("2026-03-02 15:30", tz="UTC"), pd.Timestamp("2026-03-02 15:31", tz="UTC"), 10.0)
    # Correction 2026-12-09: an entry after the last regular-hours bar has NO horizon figure. The first version let
    # the last close (a price from before the entry) stand in; on flat bars that looked like a harmless 0.0.
    assert np.isnan(late["rule_gross"]) and all(np.isnan(late[f"long_{h}"]) for h in d.HORIZONS)
    assert np.isnan(late["long_close"])


def test_an_entry_after_the_regular_close_is_never_compared_with_a_price_from_before_it():
    """The half day 2026-11-27: the session closed at 13:00 ET at 2.00, the alert's entry bar is after hours at 3.00.
    The first version reported (2.00 / 3.00 - 1) = -33% as the long's result at every horizon."""
    b = bars(flat(2.0, 30), start="2026-03-02 14:30")
    after = pd.concat([b, bars(flat(3.0, 10), start="2026-03-02 15:20", segment="post")], ignore_index=True)
    m = d.measure(after, pd.Timestamp("2026-03-02 15:20:40", tz="UTC"), pd.Timestamp("2026-03-02 15:21", tz="UTC"), 3.0)
    assert all(np.isnan(m[f"long_{h}"]) for h in d.HORIZONS) and np.isnan(m["long_close"]) and np.isnan(m["rule_gross"])
    t = d.add_nets(pd.DataFrame([{**m, "cost_rt": 0.01}]))
    assert t[[f"short_net_{h}" for h in d.HORIZONS]].isna().all(axis=None)       # no net figure either
    # an entry inside the session keeps "the last close when the session ends first"
    inside = d.measure(b, pd.Timestamp("2026-03-02 14:50:40", tz="UTC"), pd.Timestamp("2026-03-02 14:51", tz="UTC"), 2.0)
    assert inside["long_60"] == 0.0 and inside["long_close"] == 0.0


def test_summaries_say_too_few_and_the_interval_is_by_session():
    rng = np.random.default_rng(d.SEED)
    few = d.summary(pd.Series([0.1] * 10), pd.Series(["a"] * 10), rng)
    assert few == {"n": 10, "mean": pytest.approx(0.1), "too_few": True}
    x = pd.Series([0.02] * 20 + [-0.02] * 20)
    s = d.summary(x, pd.Series(["s1"] * 20 + ["s2"] * 20), rng)                  # two sessions, opposite: wide interval
    assert s["n"] == 40 and s["mean"] == pytest.approx(0.0) and s["lo"] == pytest.approx(-0.02) and s["hi"] == pytest.approx(0.02)
    one = d.summary(x, pd.Series([f"s{i}" for i in range(40)]), np.random.default_rng(d.SEED))
    assert -0.02 < one["lo"] < 0 < one["hi"] < 0.02                              # 40 sessions: a narrower one


def test_a_few_trades_can_be_the_average():
    x = np.array([-0.01] * 99 + [2.0])
    assert x.mean() > 0 and d.trimmed(x, 0.01, True) == pytest.approx(-0.01)
    assert d.trimmed(x, 0.05, False) > x.mean()


def test_the_live_books_action_is_read_from_its_stored_reason_and_the_held_out_period_is_never_in():
    assert d.action("settled", "60 min") == "short taken"
    assert d.action("filtered", "news (no-news rule, amendment F6)") == "filtered: news"
    assert d.action("filtered", "beta >= 3 (no shorts on high beta, amendment F7)") == "filtered: other rule"
    assert d.action("filtered", "no shares to borrow at IBKR (a real account could not short it)") == "refused: borrow"
    assert d.action("skipped", "no trade print within 5 min (halted or no quote)") == "operational"
    assert d.action(float("nan"), None) == "no live row"
    assert d.in_held_out("2026-07-01") and d.in_held_out(date(2026, 10, 29))
    assert not d.in_held_out("2026-06-30") and not d.in_held_out("2026-10-30")
    assert set(d.HORIZONS) == {5, 15, 30, 60} and (d.STOP, d.HOLD_MIN, d.LOCATE) == (0.20, 60, 0.005)
