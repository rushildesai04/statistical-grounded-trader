"""F2 signal and the forward paper script (prereg 2026-10-29), synthetic prices only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import forward_paper as fp  # noqa: E402

from sgt.allocation.signals import sixty_forty_trend  # noqa: E402


def _prices(end="2027-01-29", spy_drift=0.0005, ief_drift=0.0002, shy_drift=0.0001):
    idx = pd.bdate_range("2025-06-02", end)
    t = np.arange(len(idx))
    drift = {s: 0.0003 for s in fp.SYMBOLS} | {"SPY": spy_drift, "IEF": ief_drift, "SHY": shy_drift}
    return pd.DataFrame({s: 100 * np.exp(d * t) for s, d in drift.items()}, index=idx)


def test_sixty_forty_trend_legs():
    px = _prices()
    t = px.index[-1]
    assert sixty_forty_trend(px[["SPY", "IEF", "SHY"]], "SHY", t).to_dict() == {"SPY": 0.6, "IEF": 0.4}
    down = _prices(spy_drift=-0.0005)
    assert sixty_forty_trend(down[["SPY", "IEF", "SHY"]], "SHY", t).to_dict() == {"SPY": 0.0, "IEF": 0.4}


def test_completed_signals_skip_current_month():
    px = _prices(end="2026-12-15")
    assert [str(t.date()) for t in fp.completed_signals(px)] == ["2026-10-30", "2026-11-30"]


def test_snapshot_append_only_and_verifies(tmp_path, monkeypatch):
    px = _prices()
    monkeypatch.setattr(fp, "OUT", tmp_path)
    monkeypatch.setattr(fp, "load_prices", lambda: px)
    fp.write_status(True, "ok", [], str(px.index[-1].date()))              # tonight's prices passed the data check
    fp.snapshot()
    files = sorted(p.name for p in tmp_path.glob("20*.json"))
    assert files == ["2026-11.json", "2026-12.json", "2027-01.json"]
    rec = json.loads((tmp_path / "2026-11.json").read_text())
    assert rec["weights"]["B_6040"] == {"SPY": 0.6, "IEF": 0.4}
    assert abs(sum(rec["weights"]["F1_dual_momentum"].values()) - 1.0) < 1e-9
    before = (tmp_path / "2026-11.json").read_text()
    fp.snapshot()
    assert (tmp_path / "2026-11.json").read_text() == before
    assert fp._verify_snapshots(px) == []
    rec["weights"]["B_6040"] = {"SPY": 1.0}
    (tmp_path / "2026-11.json").write_text(json.dumps(rec))
    assert fp._verify_snapshots(px)


def test_curves_start_at_first_execution():
    nav = fp.sleeve_curves(_prices())
    assert nav.index[0] == pd.Timestamp("2026-11-02")
    assert nav["B_6040"].iloc[0] == pytest.approx(fp.NAV0 * (1 - 2 * 1.0 * 5 / 1e4))


def test_tom_forward_counts_only_windows_entered_after_start():
    import forward_paper as fp

    idx = pd.bdate_range("2026-11-02", "2027-01-08")
    px = pd.DataFrame({"SPY": np.linspace(100, 110, len(idx))}, index=idx)
    t = fp.tom_forward(px)
    # Nov->Dec window enters 2026-11-27 (2nd-to-last bday of Nov) and exits 2026-12-03 (3rd of Dec);
    # Oct->Nov window is not in the data, Dec->Jan enters 2026-12-30.
    assert list(t.entry) == [pd.Timestamp("2026-11-27"), pd.Timestamp("2026-12-30")]
    assert list(t.index) == [pd.Timestamp("2026-12-03"), pd.Timestamp("2027-01-05")]


# --- 2026-12-02 (owner): prices that did not pass the data check give no new signal, and nothing else ------------------

def _gate(tmp_path, monkeypatch, px):
    monkeypatch.setattr(fp, "OUT", tmp_path)
    monkeypatch.setattr(fp, "PRICES", tmp_path / "px.parquet")
    monkeypatch.setattr(fp, "load_prices", lambda: px)
    monkeypatch.setattr(fp, "download", lambda sleep=None: px.copy())


def test_2026_12_01_a_halted_cross_check_writes_no_snapshot_and_records_the_rebalance_as_pending(
        tmp_path, monkeypatch, capsys):
    """As it happened: SHY failed its cross-check at 17:45 and the December snapshot was written one second later.
    Now the signal is skipped, no weight is written (nothing flattened, nothing renewed), the month is pending from
    the first refused night, and the evaluation is not reported. When the check passes, the month is written."""
    from datetime import date

    px = _prices(end="2026-12-01")
    _gate(tmp_path, monkeypatch, px)
    (tmp_path / "2026-11.json").write_text(json.dumps({"signal_date": "2026-10-30", "weights": {}}))
    monkeypatch.setattr(fp, "cross_check", lambda raw: ["SHY"])
    assert fp.refresh() == 1
    st = json.loads((tmp_path / fp.STATUS_NAME).read_text())
    assert st["ok"] is False and st["halted"] == ["SHY"] and st["prices_through"] == "2026-12-01"
    assert fp.snapshot(today=date(2026, 12, 1)) == 0
    assert not (tmp_path / "2026-12.json").exists()
    pend = json.loads((tmp_path / fp.PENDING_NAME).read_text())
    assert pend["month"] == "2026-12" and pend["since"] == "2026-12-01" and "SHY" in pend["reason"]
    assert fp.evaluate() == 0
    out = capsys.readouterr().out
    assert "NO NEW SIGNAL: cross-check halted on SHY" in out and "EVALUATION NOT REPORTED" in out
    assert "REBALANCE PENDING for 2026-12 since 2026-12-01" in out and "keep the weights they hold" in out
    assert "forward window" not in out                                      # no NAV table from halted prices
    # the next night it is still halted: the first night stays on record
    px2 = _prices(end="2026-12-02")
    _gate(tmp_path, monkeypatch, px2)
    assert fp.refresh() == 1 and fp.snapshot(today=date(2026, 12, 2)) == 0
    assert json.loads((tmp_path / fp.PENDING_NAME).read_text())["since"] == "2026-12-01"
    # the night the check passes: the month is written from the month-end signal and the record is cleared
    monkeypatch.setattr(fp, "cross_check", lambda raw: [])
    assert fp.refresh() == 0 and fp.snapshot(today=date(2026, 12, 2)) == 0
    rec = json.loads((tmp_path / "2026-12.json").read_text())
    assert rec["signal_date"] == "2026-11-30" and not (tmp_path / fp.PENDING_NAME).exists()


def test_a_failed_download_is_a_failed_data_check_and_a_due_rebalance_is_still_named(tmp_path, monkeypatch, capsys):
    from datetime import date

    px = _prices(end="2026-11-30")                                          # last night's file: no December day in it
    _gate(tmp_path, monkeypatch, px)
    (tmp_path / "2026-11.json").write_text(json.dumps({"signal_date": "2026-10-30", "weights": {}}))
    monkeypatch.setattr(fp, "download", lambda sleep=None: None)
    with pytest.raises(SystemExit):
        fp.refresh()
    assert json.loads((tmp_path / fp.STATUS_NAME).read_text())["ok"] is False
    assert fp.snapshot(today=date(2026, 12, 1)) == 0                         # due by the calendar, whatever the file
    assert json.loads((tmp_path / fp.PENDING_NAME).read_text())["month"] == "2026-12"
    assert "price download returned no / partial data" in capsys.readouterr().out


def test_the_download_is_tried_three_times_and_a_partial_table_is_not_data(monkeypatch):
    import types

    px = _prices(end="2026-12-01")
    got, naps = [], []

    def dl(symbols, **kw):
        got.append(1)
        if len(got) == 1:
            raise ConnectionError("reset")
        return {"Close": px.drop(columns=["SHY"]) if len(got) == 2 else px}
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=dl))
    assert fp.download(sleep=naps.append).equals(px) and len(got) == 3 and naps == [fp.DOWNLOAD_WAIT] * 2
    got.clear()
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=lambda s, **k: {"Close": px.iloc[:0]}))
    assert fp.download(sleep=naps.append) is None


def test_prices_written_but_never_checked_do_not_inherit_last_nights_pass(tmp_path, monkeypatch):
    px = _prices(end="2026-12-01")
    _gate(tmp_path, monkeypatch, px)
    fp.write_status(True, "ok", [], "2026-11-30")                           # last night passed

    def killed(raw):
        raise KeyboardInterrupt
    monkeypatch.setattr(fp, "cross_check", killed)
    with pytest.raises(KeyboardInterrupt):
        fp.refresh()
    assert fp.data_problem(px) == "cross-check did not finish"
    fp.write_status(True, "ok", [], "2026-11-30")                           # a pass that describes other prices
    assert "covers prices through 2026-11-30" in fp.data_problem(px)
    (tmp_path / fp.STATUS_NAME).write_text("{")                             # half a file is no pass
    assert fp.data_problem(px) == "no data check on record"


def test_the_nightly_report_counts_the_sessions_a_rebalance_is_late(tmp_path):
    from datetime import date

    from sgt.ops import digest

    assert digest.etf_needs(date(2026, 12, 3), root=tmp_path) == []
    (tmp_path / "forward").mkdir()
    (tmp_path / "forward" / "pending.json").write_text(json.dumps(
        {"month": "2026-12", "since": "2026-12-01", "reason": "cross-check halted on SHY"}))
    line = digest.etf_needs(date(2026, 12, 3), root=tmp_path)[0]
    assert line.startswith("ETF rebalance for 2026-12 NOT done, 3 session(s) late: cross-check halted on SHY.")
    assert "nothing was flattened" in line and "tries again every night" in line
    assert digest.etf_needs(date(2026, 12, 7), root=tmp_path)[0].count("5 session(s) late") == 1   # a weekend between
    (tmp_path / "forward" / "pending.json").write_text("{")
    assert digest.etf_needs(date(2026, 12, 3), root=tmp_path) == ["ETF sleeves: the pending-rebalance record cannot be read"]
