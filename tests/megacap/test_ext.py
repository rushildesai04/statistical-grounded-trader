"""Extended daily-model forward set (prereg_megacap_ext_forward_2026-11-09): set selection, its separate
decisions/marks/models directory, and the ``--set ext`` config. Reuses the same model code as the six-name
test; only the ticker list and the reports root differ."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from sgt.megacap import live
from sgt.megacap.daily import DAILY_FEATURES

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import megacap_forward as mf  # noqa: E402

ET = ZoneInfo("America/New_York")
REPO = Path(__file__).resolve().parents[2]


def _features(n=400):
    rng = np.random.default_rng(1)
    sess = [d.date() for d in pd.bdate_range("2025-01-02", periods=n)]
    df = pd.DataFrame({f: rng.normal(size=n) for f in DAILY_FEATURES})
    df["session"], df["label"] = sess, rng.normal(0, 0.01, n)
    return df


def test_ext_tickers_are_exactly_the_tape_minus_the_six():
    tape = json.loads((REPO / "config/models/model_tape.json").read_text())
    tape_syms = [r["symbol"] for r in tape]
    expected = [s for s in tape_syms if s not in live.TICKERS]
    assert list(live.EXT_TICKERS) == expected                      # frozen set == tape order minus the six
    assert len(live.EXT_TICKERS) == 15
    assert not set(live.EXT_TICKERS) & set(live.TICKERS)           # disjoint from the six-name test
    assert set(live.EXT_TICKERS) | set(live.TICKERS) == set(tape_syms)


def test_set_registry_is_wired_and_prereg_committed():
    orig, ext = mf.SETS["orig"], mf.SETS["ext"]
    assert orig.tickers == live.TICKERS and orig.root == live.ROOT
    assert ext.tickers == live.EXT_TICKERS and ext.root == live.ROOT_EXT
    assert ext.root != orig.root and ext.run_id != orig.run_id      # own directory and trial-ledger run
    assert ext.first_decision == date(2026, 11, 9)
    assert ext.symbols == list(live.EXT_TICKERS) + ["SPY", "QQQ"]
    assert (REPO / ext.prereg).exists()                            # committed before any decision


def test_decide_and_mark_use_the_ext_root_and_tickers(tmp_path, monkeypatch):
    live.train_month("2026-11", {s: _features() for s in live.EXT_TICKERS}, root=tmp_path)
    assert (tmp_path / "models" / "2026-11" / "meta.json").exists()
    monkeypatch.setattr(live, "today_row", lambda *a, **k: _features(1).iloc[0])
    p = live.decide(date(2026, 11, 9), datetime(2026, 11, 9, 15, 50, tzinfo=ET), {}, {},
                    tickers=live.EXT_TICKERS, root=tmp_path,
                    clock=lambda: datetime(2026, 11, 9, 15, 50, 30, tzinfo=ET))   # write time (pass 4, F-14)
    assert p == tmp_path / "decisions" / "2026-11-09.json"
    dec = json.loads(p.read_text())
    assert set(dec["positions"]) == set(live.EXT_TICKERS)          # ext names only, none of the six
    assert all(v["position"] in (-1, 0, 1) for v in dec["positions"].values())

    idx = [date(2026, 11, 9), date(2026, 11, 10)]
    daily = {s: pd.DataFrame({"close": [100.0, 101.0]}, index=idx) for s in live.EXT_TICKERS}
    m = live.mark(daily, root=tmp_path)
    assert set(m.symbol) == set(live.EXT_TICKERS) and not m.void.any()


def test_default_root_still_the_six_name_forward(tmp_path, monkeypatch):
    # The original path is untouched: no root/tickers args => module ROOT/TICKERS (six-name test).
    monkeypatch.setattr(live, "ROOT", tmp_path)
    live.train_month("2026-11", {s: _features() for s in live.TICKERS})
    monkeypatch.setattr(live, "today_row", lambda *a, **k: _features(1).iloc[0])
    p = live.decide(date(2026, 11, 9), datetime(2026, 11, 9, 15, 50, tzinfo=ET), {}, {})
    assert p == tmp_path / "decisions" / "2026-11-09.json"
    assert set(json.loads(p.read_text())["positions"]) == set(live.TICKERS)


def test_set_flag_selects_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                                     # cfg.root.mkdir lands under tmp, not the repo
    captured = {}

    def fake_auto(cfg):
        captured["cfg"] = cfg
        return 0
    monkeypatch.setattr(mf, "auto", fake_auto)
    monkeypatch.setattr(sys, "argv", ["megacap_forward.py", "auto", "--set", "ext"])
    assert mf.main() == 0
    assert captured["cfg"] is mf.SETS["ext"]


def test_retrain_refuses_a_thin_history():
    import megacap_forward as mf

    class Store:
        def __init__(self, days):
            self.days = days

        def sessions(self, s):
            return self.days
    cfg = mf.SETS["ext"]
    upto = date(2026, 10, 30)
    recent = [upto - timedelta(days=i) for i in range(45)]
    with pytest.raises(mf.LiveError, match="backfill from"):
        mf.check_history(Store(recent), cfg, upto)
    cal_days = [mf.HIST_START + timedelta(days=i) for i in range((upto - mf.HIST_START).days + 1)]
    full = [d for d in cal_days if mf.default_calendar().is_session(d)]
    mf.check_history(Store(full), cfg, upto)                                   # complete: passes
    with pytest.raises(mf.LiveError, match="sessions stored"):
        mf.check_history(Store(full[::2]), cfg, upto)                          # half the sessions missing


# --- 2026-12-02: the live decision stops waiting at the void minute ----------------------------------------------------

def test_stop_at_raises_at_the_deadline_and_disarm_clears_it():
    import signal
    import time

    if not hasattr(signal, "setitimer"):
        pytest.skip("no interval timer on this platform")
    now = datetime(2026, 12, 2, 15, 55, 59, 700000, tzinfo=ET)
    assert mf.stop_at(now - timedelta(seconds=1), now) is False            # already past: no timer
    assert mf.stop_at(now + timedelta(seconds=0.3), now) is True
    with pytest.raises(live.LiveError, match="would be void"):
        time.sleep(3)                                                      # a slow data request
    assert mf.stop_at(now + timedelta(seconds=0.3), now) is True
    mf.disarm()
    time.sleep(0.6)                                                        # nothing fires after disarm


def test_the_live_decision_is_bounded_by_the_void_minute_and_the_timer_is_always_cleared(monkeypatch):
    seen = {}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 2, 15, 50, 20, tzinfo=ET)

    monkeypatch.setattr(mf, "datetime", Clock)
    monkeypatch.setattr(mf, "stop_at", lambda when, now: seen.update(when=when, now=now) or True)
    monkeypatch.setattr(mf, "disarm", lambda: seen.update(disarmed=True))
    monkeypatch.setattr(mf, "_decide_now", lambda cfg, today, now: (_ for _ in ()).throw(live.LiveError("slow")))
    with pytest.raises(live.LiveError, match="slow"):
        mf.do_decide(mf.SETS["ext"])
    assert seen["when"] == datetime(2026, 12, 2, 15, 56, tzinfo=ET) and seen["disarmed"] is True


# --- 2026-12-02: retrain reads, grids and drops each market-context frame once --------------------------------------

def test_retrain_grids_each_context_symbol_once_and_never_hands_build_daily_the_raw_context_frames(tmp_path, monkeypatch):
    import dataclasses

    cfg = dataclasses.replace(mf.SETS["ext"], root=tmp_path, tickers=("AAA", "BBB", "CCC"))
    reads, grids, builds = [], [], []

    class Store:
        def __init__(self, *_a, **_k):
            pass

        def read_frame(self, s, a, b):
            reads.append(s)
            return f"frame:{s}"

    monkeypatch.setattr(mf, "ParquetBarStore", Store)
    monkeypatch.setattr(mf, "backfill", lambda *a, **k: {})
    monkeypatch.setattr(mf, "check_history", lambda *a, **k: None)
    monkeypatch.setattr(mf, "adjusted_daily", lambda upto, c: {s: f"daily:{s}" for s in c.symbols})
    monkeypatch.setattr(mf, "to_grid", lambda frame: grids.append(frame) or f"grid:{frame}")

    class Feats:
        def to_parquet(self, path):
            Path(path).write_text("x")

    def build(frame, daily, spy_bars, spy_daily, qqq_bars, qqq_daily, **kw):
        builds.append((frame, spy_bars, qqq_bars, kw))
        return Feats()

    monkeypatch.setattr(mf, "build_daily", build)
    monkeypatch.setattr(mf, "train_month", lambda month, feats, root: {"tickers": {s: {"rows": 1, "last_session": "x"} for s in feats}})
    assert mf.retrain("2026-12", cfg) == 0
    assert grids == ["frame:SPY", "frame:QQQ"] and reads == ["SPY", "QQQ", "AAA", "BBB", "CCC"]
    assert builds == [(f"frame:{s}", None, None, {"spy_grid": "grid:frame:SPY", "qqq_grid": "grid:frame:QQQ"})
                      for s in ("AAA", "BBB", "CCC")]
