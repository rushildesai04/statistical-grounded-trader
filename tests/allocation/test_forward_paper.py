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


# --- 2026-12-03 (owner): an unchanged failure is not texted every night; it stays visible; escalation is kept ----------

def _halt_nights(tmp_path, monkeypatch, bad=("SHY",)):
    from datetime import date

    px = _prices(end="2026-12-01")
    _gate(tmp_path, monkeypatch, px)
    for m, sig in (("2026-11", "2026-10-30"), ("2026-12", "2026-11-30")):           # December is written: none pending
        (tmp_path / f"{m}.json").write_text(json.dumps({"signal_date": sig, "weights": {}}))
    monkeypatch.setattr(fp, "cross_check", lambda raw: list(bad))
    monkeypatch.setattr(fp, "diagnose", lambda b: "SHY: a publication lag at the primary source, not a market halt")
    return date


def test_an_unchanged_halt_is_texted_on_its_first_night_then_every_fifth_and_near_the_next_weights(
        tmp_path, monkeypatch, capsys):
    date = _halt_nights(tmp_path, monkeypatch)
    nights = [date(2026, 12, d) for d in (1, 2, 3, 4, 7, 8, 9, 10, 11, 14)]
    codes = [fp.refresh(today=d) for d in nights]
    assert codes == [1, 0, 0, 0, 1, 0, 0, 0, 0, 1]                    # nights 1, 5 and 10 text; the others do not
    st = json.loads((tmp_path / fp.STATUS_NAME).read_text())
    assert st["ok"] is False and st["since"] == "2026-12-01" and st["nights"] == 10 and "publication lag" in st["diagnosis"]
    assert fp.data_problem() == "cross-check halted on SHY"            # the gate itself never opens on a quiet night
    out = capsys.readouterr().out
    assert "No repeat text tonight: unchanged since 2026-12-01 (night 2)" in out and "DIAGNOSIS: SHY:" in out
    assert fp.refresh(today=date(2026, 12, 14)) == 1 and json.loads(
        (tmp_path / fp.STATUS_NAME).read_text())["nights"] == 10        # a second run the same night counts once
    # from five sessions before the first session of January (2027-01-04) it is texted every night
    assert [fp.refresh(today=date(2026, 12, d)) for d in (23, 24, 28, 29, 30, 31)] == [0, 1, 1, 1, 1, 1]
    assert fp.weights_night(date(2026, 12, 3)) == date(2027, 1, 4) and fp.sessions_until(date(2026, 12, 24), date(2027, 1, 4)) == 5


def test_a_halt_that_changes_or_blocks_a_due_rebalance_is_texted_at_once_and_a_pass_ends_it(tmp_path, monkeypatch, capsys):
    date = _halt_nights(tmp_path, monkeypatch)
    assert [fp.refresh(today=date(2026, 12, d)) for d in (1, 2)] == [1, 0]
    monkeypatch.setattr(fp, "cross_check", lambda raw: ["IEF", "SHY"])                 # another fund joins: a new failure
    assert fp.refresh(today=date(2026, 12, 3)) == 1
    st = json.loads((tmp_path / fp.STATUS_NAME).read_text())
    assert st["since"] == "2026-12-03" and st["nights"] == 1 and st["halted"] == ["IEF", "SHY"]
    assert fp.refresh(today=date(2026, 12, 4)) == 0
    (tmp_path / "2026-12.json").unlink()                                               # the month's rebalance waits on it
    assert fp.refresh(today=date(2026, 12, 7)) == 1 and "a rebalance is due and waiting" in capsys.readouterr().out
    (tmp_path / "2026-12.json").write_text("{}")
    monkeypatch.setattr(fp, "cross_check", lambda raw: [])
    assert fp.refresh(today=date(2026, 12, 8)) == 0
    st = json.loads((tmp_path / fp.STATUS_NAME).read_text())
    assert st["ok"] is True and "since" not in st and fp.data_problem() is None
    assert "DATA CHECK PASSES AGAIN: the failure recorded since 2026-12-03 (3 night(s)" in capsys.readouterr().out


def test_the_failure_on_record_before_this_history_existed_is_not_texted_as_new(tmp_path, monkeypatch):
    """The runner's record on 2026-12-03 (two nights of the SHY halt, no history fields): tonight is not night one."""
    date = _halt_nights(tmp_path, monkeypatch)
    (tmp_path / fp.STATUS_NAME).write_text(json.dumps({"ok": False, "reason": "cross-check halted on SHY",
                                                       "halted": ["SHY"], "prices_through": "2026-12-02",
                                                       "checked_at": "2026-12-02T22:45:05+00:00"}))
    assert fp.refresh(today=date(2026, 12, 3)) == 0
    st = json.loads((tmp_path / fp.STATUS_NAME).read_text())
    assert st["since"] == "2026-12-02" and st["since_at_least"] is True and st["nights"] == 2


def test_a_run_that_dies_mid_check_keeps_the_history_and_a_failed_download_follows_the_same_rule(tmp_path, monkeypatch):
    date = _halt_nights(tmp_path, monkeypatch)
    assert fp.refresh(today=date(2026, 12, 1)) == 1

    def dies(raw):
        raise KeyboardInterrupt
    monkeypatch.setattr(fp, "cross_check", dies)
    with pytest.raises(KeyboardInterrupt):
        fp.refresh(today=date(2026, 12, 2))
    st = json.loads((tmp_path / fp.STATUS_NAME).read_text())
    assert st["interim"] is True and st["before"]["since"] == "2026-12-01" and fp.data_problem() == "cross-check did not finish"
    monkeypatch.setattr(fp, "cross_check", lambda raw: ["SHY"])
    assert fp.refresh(today=date(2026, 12, 3)) == 0                                    # night 2 of the same halt
    assert json.loads((tmp_path / fp.STATUS_NAME).read_text())["since"] == "2026-12-01"
    monkeypatch.setattr(fp, "download", lambda sleep=None: None)
    with pytest.raises(SystemExit):                                                    # a new failure: first night
        fp.refresh(today=date(2026, 12, 4))
    assert fp.refresh(today=date(2026, 12, 7)) == 0                                    # the same one again: quiet
    assert json.loads((tmp_path / fp.STATUS_NAME).read_text())["nights"] == 2


def test_the_diagnosis_recognises_a_dividend_the_primary_source_has_not_posted_and_nothing_else(monkeypatch):
    """SHY 2026-12-01 as measured: the sources differ by 30.6 bp on the ex-date of a $0.25242 distribution
    (0.25242 / 81.53 = 31.0 bp) and agree without that day."""
    fp._DETAIL.clear()
    fp._DETAIL["SHY"] = {"day": "2026-12-01", "diff": -0.00306, "prev_close": 81.53, "corr_without": 0.9999}
    monkeypatch.setattr(fp, "_dividends", lambda s, around: {"2026-11-02": 0.254426, "2026-12-01": 0.25242})
    line = fp.diagnose(["SHY"])
    assert "differs most on 2026-12-01 (30.6 bp), the ex-dividend date of a $0.25242 distribution" in line
    assert "publication lag at the primary source, not a market halt" in line
    monkeypatch.setattr(fp, "_dividends", lambda s, around: {"2026-11-02": 0.254426})
    assert fp.diagnose(["SHY"]) == "SHY: differs most on 2026-12-01 (30.6 bp); not explained by a dividend on record"
    monkeypatch.setattr(fp, "_dividends", lambda s, around: {"2026-12-01": 0.60})         # a dividend of another size
    assert "not explained" in fp.diagnose(["SHY"])
    fp._DETAIL["SHY"]["corr_without"] = 0.95                                              # they disagree on other days too
    monkeypatch.setattr(fp, "_dividends", lambda s, around: {"2026-12-01": 0.25242})
    assert "not explained" in fp.diagnose(["SHY"])

    def down(s, around):
        raise ConnectionError
    monkeypatch.setattr(fp, "_dividends", down)
    assert "cause not determined (the dividend record could not be read: ConnectionError)" in fp.diagnose(["SHY"])
    assert fp.diagnose(["TLT"]) == "TLT: cause not determined"


def test_a_large_yearly_distribution_is_sized_against_the_close_as_it_traded(monkeypatch):
    """DBC 2026-12-21 as measured on the runner: the sources differ by 296.4 bp on the ex-date of the $0.86433
    yearly distribution (the fund's own page: ex-date 12/21/2026). The check source's previous close is adjusted
    (28.31); the fund traded at 29.17, and 0.86433 / 29.17 = 296.3 bp. Over the adjusted close the same distribution
    reads 305.3 bp, which the first version called unexplained for four nights."""
    fp._DETAIL.clear()
    fp._DETAIL["DBC"] = {"day": "2026-12-21", "diff": -0.02964, "prev_close": 28.31, "corr_without": 0.9999}
    monkeypatch.setattr(fp, "_dividends", lambda s, around: {"2026-12-21": 0.86433})
    line = fp.diagnose(["DBC"])
    assert "the ex-dividend date of a $0.86433 distribution" in line and "not a market halt" in line
    monkeypatch.setattr(fp, "_dividends", lambda s, around: {"2026-12-21": 0.95})           # 0.09 more: 30 bp away
    assert "not explained" in fp.diagnose(["DBC"])


def test_the_cross_check_notes_where_a_halted_fund_differs_most(monkeypatch):
    px = _prices(end="2026-12-02")
    rng = np.random.default_rng(7)
    noisy = {s: px[s] * np.exp(np.cumsum(rng.normal(0, 0.001, len(px)))) for s in fp.SYMBOLS}
    yf_px = pd.DataFrame(noisy, index=px.index)
    other = yf_px.copy()
    day = pd.Timestamp("2026-12-01")
    other.loc[day:, "SHY"] *= 1.02                                       # the other source moves 2% more that one day
    monkeypatch.setattr(fp, "_alpaca_daily", lambda s, around: other[s])
    assert fp.cross_check(yf_px) == ["SHY"]
    d = fp._DETAIL["SHY"]
    assert d["day"] == "2026-12-01" and d["diff"] == pytest.approx(-0.02, abs=2e-3) and d["corr_without"] > 0.99


def test_the_nightly_report_shows_a_failing_price_check_every_night(tmp_path):
    from datetime import date

    from sgt.ops import digest

    (tmp_path / "forward").mkdir()
    st = tmp_path / "forward" / "data_status.json"
    st.write_text(json.dumps({"ok": True, "reason": "ok"}))
    assert digest.etf_needs(date(2026, 12, 3), root=tmp_path) == []
    st.write_text(json.dumps({"ok": False, "reason": "cross-check halted on SHY", "halted": ["SHY"], "nights": 3,
                              "since": "2026-12-02", "since_at_least": True,
                              "diagnosis": "SHY: a publication lag at the primary source, not a market halt"}))
    (line,) = digest.etf_needs(date(2026, 12, 3), root=tmp_path)
    assert line == ("ETF price check failing since at least 12-02 (3+ night(s)): cross-check halted on SHY. SHY: a "
                    "publication lag at the primary source, not a market halt. No new signal is written, the "
                    "evaluation is not reported, the sleeves keep their weights. Next month's weights are due the "
                    "night of 01-04 (20 sessions).")
    st.write_text(json.dumps({"ok": False, "reason": "cross-check did not finish", "interim": True, "before": {}}))
    assert "did not finish" in digest.etf_needs(date(2026, 12, 3), root=tmp_path)[0]
    st.write_text("{")
    assert digest.etf_needs(date(2026, 12, 3), root=tmp_path) == ["ETF price check: its status record cannot be read"]


def test_the_dividend_request_reaches_past_the_ex_date_because_the_vendor_filters_by_processing_date(monkeypatch):
    """As probed on the runner 2026-12-03: SHY's dividend with ex-date 12-01 is processed 12-04; a request ending
    12-03 returns nothing, one ending 12-04 or later returns it. The request must span the future side."""
    from datetime import date

    seen = {}

    class R:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"corporate_actions": {"cash_dividends": [
                {"symbol": "SHY", "rate": 0.254426, "ex_date": "2026-11-02", "process_date": "2026-11-05"},
                {"symbol": "SHY", "rate": 0.25242, "ex_date": "2026-12-01", "process_date": "2026-12-04"},
                {"symbol": "SHY", "rate": "abc", "ex_date": "2026-12-01"}, {"symbol": "IEF", "rate": 1.0, "ex_date": "2026-12-01"},
                {"symbol": "SHY", "rate": -1, "ex_date": "2026-10-01"}, "junk"]}}

    def get(url, params=None, headers=None, timeout=None):
        seen.update(params, url=url, timeout=timeout)
        return R()
    monkeypatch.setattr(fp.httpx, "get", get)
    import sgt.intraday.sources as src

    monkeypatch.setattr(src, "_alpaca_headers", lambda: {})
    assert fp._dividends("SHY", date(2026, 12, 1)) == {"2026-11-02": 0.254426, "2026-12-01": 0.25242}
    assert seen["start"] == "2026-10-22" and seen["end"] == "2027-01-10" and seen["timeout"] == 20.0
    assert date.fromisoformat(seen["end"]) >= date(2026, 12, 4) and seen["url"].endswith("/v1/corporate-actions")
