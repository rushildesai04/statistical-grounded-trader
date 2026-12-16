"""The forward record by exclusion flag: the runner script and its ONE read (amendment A1 of 2026-12-16). Nothing is
computed before F1's 300 point; nothing is labelled before F1's decision; a record that is missing is kept and named;
a read that cannot be completed is pending, never guessed. No network, no real data, and the guard tests never start
the real read."""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from sgt.fast import borrow
from sgt.fast import forward_split as fs
from tests.fast.forward_split_kit import CALM, FLAT, M, FakeApi, bars, events, put_list

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import forward_split as fsx  # noqa: E402

KEEP, CONTINUE = "KEEP (lower95 +0.40%)", "continue to 600 (lower95 -0.10%)"
AT_300 = {"2026-11": {"n": 163, "through": "2026-11-27"}, "2026-12": {"n": 301, "through": "2026-12-31"},
          "2027-01": {"n": 390, "through": "2027-01-29"}}


def boom(*a, **k):
    raise AssertionError("the read was started")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(fsx, "OUT", tmp_path / "forward_split")
    monkeypatch.setattr(fsx, "SUMMARY", tmp_path / "forward_summary.json")
    monkeypatch.setattr(sys, "argv", ["forward_split.py"])
    return tmp_path


def only_the_count() -> bool:
    return [f.name for f in fsx.OUT.iterdir()] == ["postponed.json"]


# ---------------------------------------------------------------- nothing before the read is due

def test_nothing_is_computed_until_f1s_300_point(home, monkeypatch, capsys):
    monkeypatch.setattr(fsx, "read", boom)
    monkeypatch.setattr(fsx, "f1_record", boom)                                      # not even F1's own status
    assert fsx.main() == 0 and capsys.readouterr().out.strip() == fsx.NOT_DUE       # no summary file at all
    fsx.SUMMARY.write_text("{ not json")
    assert fsx.main() == 0 and capsys.readouterr().out.strip() == fsx.NOT_DUE
    fsx.SUMMARY.write_text(json.dumps({"months": {"2026-11": {"n": 299, "through": "2026-11-27"}}}))
    assert fsx.main() == 0 and capsys.readouterr().out.strip() == fsx.NOT_DUE
    assert not fsx.OUT.exists()                                                      # and nothing was written


def test_check_never_reads_and_a_finished_read_is_never_repeated(home, monkeypatch, capsys):
    fsx.SUMMARY.write_text(json.dumps({"months": AT_300}))
    monkeypatch.setattr(fsx, "read", boom)
    monkeypatch.setattr(fsx, "f1_record", boom)
    monkeypatch.setattr(sys, "argv", ["forward_split.py", "--check"])
    assert fsx.main() == 0 and "300 point is reached (month 2026-12, sessions to 2026-12-31)" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["forward_split.py"])
    fsx.OUT.mkdir()
    (fsx.OUT / "result.json").write_text("{}")
    assert fsx.main() == 0 and "already read" in capsys.readouterr().out


# ---------------------------------------------------------------- A1 point 3: the read is at F1's DECISION, once

def f1_says(monkeypatch, by_through: dict) -> list:
    asked = []

    def f1_record(through):
        asked.append(through)
        return pd.DataFrame({"symbol": ["AAA"], "net": [0.1]}), by_through[through]

    monkeypatch.setattr(fsx, "f1_record", f1_record)
    return asked


def test_a_keep_or_a_drop_at_300_starts_the_read_with_that_month(home, monkeypatch):
    fsx.SUMMARY.write_text(json.dumps({"months": AT_300}))
    for status in (KEEP, "DROP (mean net <= 0)"):
        got = []
        monkeypatch.setattr(fsx, "read", lambda month, through, ev, st: got.append((month, through, len(ev), st)) or 0)
        assert f1_says(monkeypatch, {"2026-12-31": status}) == [] and fsx.main() == 0
        assert got == [("2026-12", "2026-12-31", 1, status)]


def test_when_f1_reads_continue_nothing_is_labelled_until_its_decision_at_600(home, monkeypatch, capsys):
    fsx.SUMMARY.write_text(json.dumps({"months": AT_300}))
    monkeypatch.setattr(fsx, "read", boom)
    asked = f1_says(monkeypatch, {"2026-12-31": CONTINUE})
    assert fsx.main() == 0 and asked == ["2026-12-31"]
    said = capsys.readouterr().out
    assert "not due" in said and CONTINUE in said and "no decision yet" in said and "read once, at F1's decision" in said
    assert not fsx.OUT.exists()                                                      # no file, no label, no count
    months = {**AT_300, "2027-03": {"n": 604, "through": "2027-03-31"}, "2027-04": {"n": 650, "through": "2027-04-30"}}
    fsx.SUMMARY.write_text(json.dumps({"months": months}))
    got = []
    monkeypatch.setattr(fsx, "read", lambda month, through, ev, st: got.append((month, through, st)) or 0)
    late = "KEEP (mean net > 0 at n >= 600)"
    asked = f1_says(monkeypatch, {"2026-12-31": CONTINUE, "2027-03-31": late})
    assert fsx.main() == 0 and asked == ["2026-12-31", "2027-03-31"]
    assert got == [("2027-03", "2027-03-31", late)]                                  # one read, at the 600 decision


def test_a_published_count_the_record_does_not_confirm_is_pending_and_never_a_read(home, monkeypatch, capsys):
    fsx.SUMMARY.write_text(json.dumps({"months": AT_300}))
    monkeypatch.setattr(fsx, "read", boom)
    for status in ("collecting (299/300 trades)", "no event"):
        f1_says(monkeypatch, {"2026-12-31": status})
        assert fsx.main() == 0 and "PENDING" in capsys.readouterr().out and only_the_count()
    months = {**AT_300, "2027-03": {"n": 604, "through": "2027-03-31"}}
    fsx.SUMMARY.write_text(json.dumps({"months": months}))
    f1_says(monkeypatch, {"2026-12-31": CONTINUE, "2027-03-31": CONTINUE})          # 600 published, the rule disagrees
    assert fsx.main() == 0 and "reaches 600" in capsys.readouterr().out and only_the_count()


# ---------------------------------------------------------------- A1 point 2: one cutoff for both facts

def test_the_price_test_is_read_at_the_cutoff_and_a_later_start_is_kept_beside_it():
    api = FakeApi({"FELL": (bars([10.0] * 5 + [8.9] + [10.0] * 10), (10.0, 9.9, 10.0)),      # traded 11% under the prior close
                   "CARRY": (bars([10.0] * 16), (10.0, 8.0, 9.5)),                           # yesterday's low was 16% under
                   "FLAT": FLAT,
                   "BETWEEN": (bars([10.0] * 9 + [8.0] + [10.0] * 6), (10.0, 9.9, 10.0)),    # fell in the minute of the posting
                   "LATER": (bars([10.0] * 10 + [8.0] * 6), (10.0, 9.9, 10.0)),              # fell only in the entry minute
                   "NOPRIOR": (bars([10.0] * 16), (None, None, None)), "DOWN": "fail"})
    cut, entry, failed = fsx.price_tests(api, events(["FELL", "CARRY", "FLAT", "BETWEEN", "LATER", "NOPRIOR", "DOWN"]))
    assert cut == [True, True, False, False, False, None, None]                      # minutes completed by the posting
    assert entry == [True, True, False, True, False, None, None] and failed == 1     # a failed request is never a "no"


def test_labels_use_what_was_held_at_the_posting_and_keep_what_came_later_in_its_own_columns(tmp_path):
    put_list(tmp_path, "20261201", "1415", "2026-12-01T14:15:10+00:00", [("AAA", 12.5, 0.1, 500), ("BBB", 3.0, 0.1, 700)])
    put_list(tmp_path, "20261201", "1430", "2026-12-01T14:30:10+00:00", [("AAA", 12.5, 0.1, 0), ("BBB", 3.0, 0.1, 700)],
             received="2026-12-01T14:40:30+00:00")                                   # arrives after the 14:39:30 posting
    out = fsx.labelled(events(["AAA", "BBB", "CCC"]), [False, False, None], [False, True, None], tmp_path).set_index("symbol")
    a, b, c = out.loc["AAA"], out.loc["BBB"], out.loc["CCC"]
    assert (a.label, a.list_read, a.stamp_list, a.stamp_label) == (fs.LISTED, "20261201/1415.parquet", "20261201/1430.parquet", fs.ZERO)
    assert bool(a.newer_after_cutoff) and a.list_received == "2026-12-01T14:15:30+00:00" and a.avail == 500.0
    assert (b.pt, b.pt_at_entry, bool(b.pt_after)) == (fs.PT_NO, fs.PT_YES, True)    # the label stays "not under"
    assert (a.pt, bool(a.pt_after)) == (fs.PT_NO, False)
    assert (c.pt, c.label, bool(c.pt_after)) == (fs.PT_UNDET, fs.ABSENT, False)


def test_stamps_read_the_bots_row_read_only_with_the_recorded_size_and_never_the_channel(tmp_path):
    db = tmp_path / "ops.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE fade_trades (id INTEGER, symbol TEXT, posted_at TEXT, created_at TEXT, ib_avail REAL, weight REAL, "
              "est_entry REAL, channel TEXT)")
    c.executemany("INSERT INTO fade_trades VALUES (?,?,?,?,?,?,?,?)", [
        (1, "AAA", "2026-12-01T14:39:30+00:00", "2026-12-01T14:39:35+00:00", 65000, 0.0125, 2.0, "secret"),
        (2, "BBB", "2026-12-01T14:39:30+00:00", "2026-12-01T14:39:36+00:00", 0, 0.0125, None, "secret"),
        (3, "CCC", "2026-12-01T14:39:30+00:00", "2026-12-01T14:39:37+00:00", None, None, None, "secret")])
    c.commit()
    c.close()
    s = fsx.stamps(str(db)).set_index("symbol")
    assert "channel" not in s.columns and "channel" not in Path(fsx.__file__).read_text().split('"""', 2)[2].split("def stamps")[1].split("def ")[0]
    assert bool(s.taken["AAA"]) and s["size"]["AAA"] == pytest.approx(0.0125 * 100_000 / 2.0) and s.stamp["AAA"] == 65000
    assert not s.taken["BBB"] and np.isnan(s["size"]["BBB"]) and s.stamp["BBB"] == 0    # refused: no size is made up
    assert not s.taken["CCC"] and np.isnan(s.stamp["CCC"])                              # never stamped: no stamp, not zero


# ---------------------------------------------------------------- A1 point 5: a missing record is kept and named

def test_an_alert_the_shadow_does_not_hold_is_kept_as_unknown_with_its_cause_apart():
    ev = events(["AAA", "BBB", "CCC"]).assign(net=[0.05, -0.02, 0.01], session=["2026-12-01", "2026-12-01", "2026-12-02"])
    up = pd.DataFrame({"symbol": ["AAA", "DDD"], "session": ["2026-12-01", "2026-12-01"], "sigma": [0.05, np.nan],
                       "w": [1.9577, 1.0], "net": [0.06, 0.0]})
    calm = pd.DataFrame({"symbol": ["AAA"], "session": ["2026-12-01"], "w": [1.0]})
    out, notes, gone = fsx.with_volatility(ev, up, calm)
    a, b = out.iloc[0], out.iloc[1]
    assert len(out) == 3                                                             # nobody is dropped
    assert a.sigma == 0.05 and a.w_up == 1.9577 and pd.isna(a.vol_why)
    assert np.isnan(b.sigma) and b.w_up == 1.0 and b.w_calm == 1.0 and b.vol_why == fs.V_NO_LINE
    assert notes == {fsx.NO_SHADOW_LINE: 2, "alerts whose net differs from the shadow's stored net": 1}
    assert gone == [{"symbol": "BBB", "session": "2026-12-01", "session_in_shadow": True},
                    {"symbol": "CCC", "session": "2026-12-02", "session_in_shadow": False}]
    few = pd.DataFrame({"symbol": ["AAA", "BBB", "CCC"], "session": ["2026-12-01", "2026-12-01", "2026-12-02"],
                        "sigma": [np.nan, 0.02, 0.0], "w": [1.0, 0.8, 1.0], "net": [0.05, -0.02, 0.01]})
    out, notes, gone = fsx.with_volatility(ev, few, calm)
    assert [None if pd.isna(x) else x for x in out.vol_why] == [fs.V_NO_SIGMA, None, fs.V_NO_SIGMA]
    assert gone == [] and notes[fsx.NO_SHADOW_LINE] == 0


def put_shadow(home: Path, ev: pd.DataFrame, nets, asof: str = "2026-12-31") -> None:
    """Both shadows as their own job leaves them: the table first, the summary last."""
    for name, cols in (("fade_volup", {"sigma": 0.05, "w": 1.9, "net": nets}), ("fade_calmskip", {"w": 1.0})):
        d = home / name
        d.mkdir(exist_ok=True)
        pd.DataFrame({"symbol": ev.symbol, "session": ev.session, **cols}).to_csv(d / "shadow.csv", index=False)
        (d / "shadow_summary.json").write_text(json.dumps({"asof": asof, "n": len(ev), "line": "x"}))
        os.utime(d / "shadow_summary.json", (2_000_000_000, 2_000_000_000))


def test_the_shadow_is_read_only_when_its_own_run_finished_and_covers_the_month(home, monkeypatch):
    monkeypatch.setattr(fsx, "SHADOW_UP", home / "fade_volup" / "shadow.csv")
    monkeypatch.setattr(fsx, "SHADOW_CALM", home / "fade_calmskip" / "shadow.csv")
    assert "could not be read (fade_volup" in fsx.shadow_pending("2026-12-31")       # no file at all
    put_shadow(home, events(["AAA"]), [0.1])
    assert fsx.shadow_pending("2026-12-31") is None
    assert "does not cover the decision month yet (fade_volup: 2026-12-31)" in fsx.shadow_pending("2027-01-29")
    summ = home / "fade_calmskip" / "shadow_summary.json"
    os.utime(summ, (1_000, 1_000))                                                   # the table is newer than its summary
    assert "being written or did not finish (fade_calmskip)" in fsx.shadow_pending("2026-12-31")
    for bad in ("{ not json", '{"asof": 20261231}', '{"asof": "soon"}', "[]"):
        summ.write_text(bad)
        os.utime(summ, (2_000_000_000, 2_000_000_000))
        assert "could not be read (fade_calmskip" in fsx.shadow_pending("2026-12-31"), bad


class Calls(list):
    decided_on: list


def stub_read(monkeypatch, home, ev: pd.DataFrame, api_table: dict, nets: list[float], calls: Calls, status: str = KEEP):
    """Everything the read loads from the other scripts and from the vendor, replaced by stand-ins."""
    import exec_ledger

    def score(e, store):
        calls.append("score")
        return pd.DataFrame({"net": nets, "gross": nets})

    def decision(t, rng):
        decided_on.append(list(t.symbol))                                            # F1's rows: those with a gross result
        return status

    decided_on = calls.decided_on = []
    monkeypatch.setitem(sys.modules, "alert_fade_forward", SimpleNamespace(
        CHANNEL="x", DB="x", SEED=1, decision=decision,
        forward_events=lambda alerts, store, end, fill_bars: ev))
    monkeypatch.setitem(sys.modules, "alert_fade_test", SimpleNamespace(score=score))
    monkeypatch.setitem(sys.modules, "telegram_alert_test", SimpleNamespace(load_alerts=lambda db, channel: None))
    monkeypatch.setitem(sys.modules, "fade_volsize_study", SimpleNamespace(CALM=CALM, M=M))
    monkeypatch.setattr(exec_ledger, "Api", lambda client: FakeApi(api_table))
    monkeypatch.setattr("sgt.core.secrets.get_secret", lambda name: "k")
    monkeypatch.setattr("sgt.intraday.store.ParquetBarStore", lambda root: None)
    monkeypatch.setattr("sgt.ops.vendor_budget.client", lambda klass, **kw: contextlib.nullcontext(object()))
    monkeypatch.setattr(fsx, "stamps", lambda: pd.DataFrame({"symbol": ["AAA"], "posted_at": ev.posted_at.iloc[:1],
                                                             "stamp": [500.0], "taken": [True], "size": [100.0]}))
    monkeypatch.setattr(fsx, "SHADOW_UP", home / "fade_volup" / "shadow.csv")
    monkeypatch.setattr(fsx, "SHADOW_CALM", home / "fade_calmskip" / "shadow.csv")
    put_shadow(home, ev, nets)
    monkeypatch.setattr(borrow, "ROOT", home / "borrow")


def run(ev: pd.DataFrame, nets: list[float], status: str = KEEP) -> int:
    return fsx.read("2026-12", "2026-12-31", ev.assign(net=nets), status)


def test_failed_requests_leave_the_read_pending_and_nothing_is_written(home, monkeypatch, capsys):
    ev, calls = events(["AAA", "BBB", "CCC"]), Calls()
    stub_read(monkeypatch, home, ev, {"AAA": "fail", "BBB": FLAT, "CCC": FLAT}, [0.1, 0.1, 0.1], calls)
    assert run(ev, [0.1, 0.1, 0.1]) == 0                                             # one postponed night is not a failure
    assert "PENDING, not read tonight (1 of 3 price-test requests failed)" in capsys.readouterr().out and only_the_count()


def test_a_shadow_that_is_absent_unfinished_or_behind_leaves_the_read_pending(home, monkeypatch, capsys):
    ev, calls, nets = events(["AAA", "BBB", "CCC"]), Calls(), [0.10, -0.20, 0.05]
    stub_read(monkeypatch, home, ev, {"AAA": FLAT, "BBB": FLAT, "CCC": FLAT}, nets, calls)
    put_shadow(home, ev.iloc[:2], nets[:2])                                          # one alert of three has no line
    assert run(ev, nets) == 0
    assert "1 of 3 alerts have no line in the volatility shadow; cause not established" in capsys.readouterr().out
    kept = json.loads((fsx.OUT / "postponed.json").read_text())
    assert kept["missing"] == [{"symbol": "CCC", "session": "2026-12-01", "session_in_shadow": True}] and only_the_count()
    fsx.SHADOW_UP.unlink()
    assert run(ev, nets) == 0 and "could not be read" in capsys.readouterr().out and only_the_count()
    put_shadow(home, ev, nets, asof="2026-12-30")                                    # a day behind the decision month
    assert run(ev, nets) == 0 and "does not cover the decision month yet" in capsys.readouterr().out and only_the_count()
    put_shadow(home, ev, nets)
    fsx.SHADOW_UP.write_text("symbol,session\nAAA,2026-12-01\n")                    # caught half written, summary old
    os.utime(fsx.SHADOW_UP, (2_100_000_000, 2_100_000_000))
    assert run(ev, nets) == 0 and "being written or did not finish" in capsys.readouterr().out and only_the_count()
    os.utime(fsx.SHADOW_UP, (1_000, 1_000))                                          # finished, but columns are missing
    assert run(ev, nets) == 0 and "could not be read: ValueError" in capsys.readouterr().out and only_the_count()
    doc = json.loads((fsx.OUT / "postponed.json").read_text())
    assert doc["nights"] == 1 and doc["missing"] == []                               # five runs, one night
    put_shadow(home, ev, nets)
    assert run(ev, nets) == 0 and (fsx.OUT / "result.json").exists()


def test_a_few_alerts_missing_from_a_finished_shadow_are_reported_incomplete_and_none_is_left_out(home, monkeypatch, capsys):
    names = [f"S{i:02d}" for i in range(60)]
    ev, calls, nets = events(names), Calls(), [0.01] * 60
    stub_read(monkeypatch, home, ev, dict.fromkeys(names, FLAT), nets, calls)
    put_shadow(home, ev.iloc[:59], nets[:59])                                        # the shadow finished without S59
    assert run(ev, nets) == 0
    doc = json.loads((fsx.OUT / "result.json").read_text())
    d = doc["d"]
    assert d["alerts"] == 60 and sum(d["rows"][r]["n"] for r in fs.ROWS) == 60      # the alert is in every table
    assert doc["no_volatility_line"] == [{"symbol": "S59", "session": "2026-12-01", "session_in_shadow": True}]
    assert d["volatility_unknown_causes"] == {fs.V_NO_LINE: 1, fs.V_NO_SIGMA: 0}
    assert d["all_alerts"]["volatility"]["groups"][fs.G_UNKNOWN] == 1
    assert any(line.startswith("INCOMPLETE volatility column: 1 alert(s)") for line in d["first_lines"])
    text = (fsx.OUT / "report.md").read_text()
    assert "- S59 2026-12-01: the shadow holds other line for that session" in text
    assert "S59" in list(pd.read_csv(fsx.OUT / "alerts.csv").symbol)
    assert d["unknown_causes"][fs.NO_LIST] == 60                                     # no list stored here: all UNKNOWN, all shown


def test_a_postponed_read_is_quiet_for_two_nights_said_on_the_third_and_then_weekly(home, monkeypatch, capsys):
    codes = []
    for night in range(17):
        monkeypatch.setattr(fsx, "today", lambda d=date(2027, 1, 1) + timedelta(days=night): d)
        codes.append(fsx.postponed("the vendor was busy"))
        assert fsx.postponed("the vendor was busy") == 0                            # a rerun the same day never texts twice
    assert [i + 1 for i, c in enumerate(codes) if c] == [3, 10, 17] and set(codes) == {0, 3}
    doc = json.loads((fsx.OUT / "postponed.json").read_text())
    assert doc == {"nights": 17, "last": "2027-01-17", "reason": "the vendor was busy", "missing": []}
    assert "night 17 without the read" in capsys.readouterr().out
    assert sorted(f.name for f in fsx.OUT.iterdir()) == ["postponed.json"]          # a count; no result, no label
    for bad in ("{ not json", '{"nights": true, "last": "2027-01-17"}', '{"nights": -4, "last": "x"}', '{"nights": "9"}'):
        (fsx.OUT / "postponed.json").write_text(bad)                                # a damaged count starts again, quietly
        monkeypatch.setattr(fsx, "today", lambda: date(2027, 2, 1))
        assert fsx.postponed("x") == 0 and json.loads((fsx.OUT / "postponed.json").read_text())["nights"] == 1


# ---------------------------------------------------------------- the whole read

def test_the_whole_read_writes_its_result_last_and_is_final(home, monkeypatch, capsys):
    ev, calls = events(["AAA", "BBB", "CCC"]), Calls()
    put_list(home / "borrow", "20261201", "1430", "2026-12-01T14:30:00+00:00", [("AAA", 12.0, 0.1, 500), ("BBB", 5.0, 0.1, 0)])
    stub_read(monkeypatch, home, ev, {"AAA": FLAT, "BBB": FLAT, "CCC": (bars([10.0] * 5 + [8.0] + [10.0] * 10), (10.0, 9.9, 10.0))},
              [0.10, -0.20, float("nan")], calls)
    fsx.SUMMARY.write_text(json.dumps({"months": {"2026-12": {"n": 301, "through": "2026-12-31"}}}))
    assert fsx.main() == 0 and calls == ["score"]                                    # F1's scorer, once
    assert calls.decided_on == [["AAA", "BBB"]]                                    # F1's rule saw F1's rows: a gross result
    doc = json.loads((fsx.OUT / "result.json").read_text())
    assert doc["rule"] == fs.RULE and "amendment A1" in doc["rule"] and doc["month"] == "2026-12" and doc["f1_status"] == KEEP
    d = doc["d"]
    assert d["alerts"] == 2 and d["rows"][fs.R_NEITHER]["n"] == 1 and d["rows"][fs.R_ZERO]["n"] == 1
    assert doc["beside"]["events of the record with no result (no bar after the entry), in no row"] == 1
    assert doc["beside"]["the record's own count at that month-end"] == 301
    assert doc["beside"][fsx.NO_SHADOW_LINE] == 0 and doc["no_volatility_line"] == []
    assert doc["development"]["alerts"] == 0                                         # its own table, never added to D
    assert d["bot_stamp_beside_the_list"]["agree"] == 1 and d["too_few_diagnostic"][fs.ENOUGH]["n"] == 1
    line = json.loads((fsx.OUT / "shadow_summary.json").read_text())
    assert line["asof"] == "2026-12-31" and "no verdict" in line["line"] and len(line["line"]) <= 300
    assert line["read_on"] == datetime.now(fsx.ET).date().isoformat()               # the report shows it from that day
    got = pd.read_csv(fsx.OUT / "alerts.csv")
    assert list(got.symbol) == ["AAA", "BBB"] and "channel" not in got.columns
    assert list(got.list_received) == ["2026-12-01T14:30:20+00:00"] * 2              # the receipt time is preserved
    assert {"pt", "pt_at_entry", "pt_after", "newer_after_cutoff", "stamp_label", "vol_why"} <= set(got.columns)
    report = (fsx.OUT / "report.md").read_text()
    assert not (fsx.OUT / "result.json.tmp").exists() and "## Sessions from 2026-11-23 (D): 2 alerts" in report
    assert "Every figure is a BAR-REPLAY net" in report
    capsys.readouterr()
    monkeypatch.setattr(fsx, "read", boom)
    monkeypatch.setattr(fsx, "f1_record", boom)
    assert fsx.main() == 0 and "already read" in capsys.readouterr().out             # never a second read


def test_the_nightly_report_shows_the_line_for_a_few_days_from_the_read_and_never_before(tmp_path):
    from sgt.ops import digest

    root, day = tmp_path / "forward_split", date(2027, 1, 4)
    assert digest.one_read_research(root, day) is None                              # before the read: no file, no line
    root.mkdir()
    f = root / "shadow_summary.json"
    f.write_text(json.dumps({"asof": "2026-12-31", "read_on": "2027-01-01", "n": 2, "line": "forward record by exclusion flag"}))
    assert digest.one_read_research(root, date(2027, 1, 1)) == "forward record by exclusion flag"
    assert digest.one_read_research(root, day) == "forward record by exclusion flag"
    assert digest.one_read_research(root, date(2027, 1, 6)) == "forward record by exclusion flag"
    assert digest.one_read_research(root, date(2027, 1, 7)) is None                 # an unchanged line is not repeated forever
    assert digest.one_read_research(root, date(2026, 12, 31)) is None               # a clock that is behind the read
    for bad in ('{"line": "x"}', '{"read_on": "soon", "line": "x"}', '{"read_on": 5, "line": "x"}', "{ not json",
                json.dumps({"read_on": "2027-01-01", "line": "x" * 301}), json.dumps({"read_on": "2027-01-01", "line": 7})):
        f.write_text(bad)
        assert digest.one_read_research(root, day) is None, bad
    assert 'digest.one_read_research(Path("reports/forward_split"), now.date())' in (Path(fsx.__file__).parent / "sms_control.py").read_text()
