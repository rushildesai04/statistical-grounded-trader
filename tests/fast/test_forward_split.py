"""The forward record by exclusion flag (clarification_forward_borrow_split_2026-11-25, accepted 2026-12-16, with
extension E1): the label of an alert from the stored lists, the rows, the one read. No network, no real data, and the
guard tests never start the real read."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from sgt.fast import borrow
from sgt.fast import exec_model as em
from sgt.fast import forward_split as fs

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import forward_split as fsx  # noqa: E402

UTC = timezone.utc
CALM, M = 0.015072, 0.025540


def put_list(root: Path, day: str, hhmm: str, snap: str, rows: list, received: str | None = None) -> Path:
    d = root / day
    d.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows, columns=["symbol", "fee", "rebate", "avail"]).assign(snap=snap)
    if received:
        df["received"] = received
    df.to_parquet(d / f"{hhmm}.parquet")
    return d / f"{hhmm}.parquet"


def at(h: int, m: int, s: int = 0, day: int = 1) -> datetime:
    return datetime(2026, 12, day, h, m, s, tzinfo=UTC)


@pytest.fixture
def lists(tmp_path):
    put_list(tmp_path, "20261201", "1430", "2026-12-01T14:30:10+00:00",
             [("AAA", 12.5, 0.1, 500), ("ZZZ", 80.0, 0.1, 0), ("NOFEE", float("nan"), 0.1, 900)],
             received="2026-12-01T14:50:00+00:00")
    put_list(tmp_path, "20261201", "1445", "2026-12-01T14:45:20+00:00", [("AAA", 12.5, 0.1, 0)],
             received="2026-12-01T14:45:40+00:00")
    return tmp_path


# ---------------------------------------------------------------- the read is due once, and never on a guess

def test_due_is_the_first_finished_month_with_300_and_a_malformed_summary_is_not_due():
    months = {"2026-10": {"n": 9, "through": "2026-10-30"}, "2026-11": {"n": 163, "through": "2026-11-27"}}
    assert fs.due({"months": months}) is None
    months["2026-12"] = {"n": 300, "through": "2026-12-31"}
    months["2027-01"] = {"n": 388, "through": "2027-01-29"}
    assert fs.due({"months": months}) == ("2026-12", "2026-12-31")
    for bad in (None, [], {"months": None}, {"months": {"2026-12": {"n": True, "through": "2026-12-31"}}},
                {"months": {"2026-12": {"n": "300", "through": "2026-12-31"}}},
                {"months": {"2026-12": {"n": 300, "through": ""}}}, {"months": {"2026-12": [300]}}):
        assert fs.due(bad) is None, bad


# ---------------------------------------------------------------- C1 / C2: one label from the stored lists

def test_the_label_comes_from_the_last_list_stamped_at_or_before_the_posting(lists):
    c: dict = {}
    a = fs.listing(lists, "AAA", at(14, 44, 59), c)
    assert (a["label"], a["avail"], a["fee"], a["list"]) == (fs.LISTED, 500.0, 12.5, "20261201/1430.parquet")
    assert fs.listing(lists, "ZZZ", at(14, 44), c)["label"] == fs.ZERO              # on the list with no shares
    assert fs.listing(lists, "QQQ", at(14, 44), c)["label"] == fs.ABSENT            # a list was read; it is not on it
    assert fs.listing(lists, "NOFEE", at(14, 44), c)["fee"] is None                 # listed, fee not published
    # a list named for the posting's own minute but stamped seconds AFTER the posting is not knowledge of that moment
    assert fs.listing(lists, "AAA", at(14, 45, 10), c)["list"] == "20261201/1430.parquet"
    assert fs.listing(lists, "AAA", at(14, 46), c)["label"] == fs.ZERO              # the 14:45 list now applies
    # a list stamped before the posting but RECEIVED after it is counted, not resolved
    assert fs.listing(lists, "AAA", at(14, 44), c)["received_after_posting"] is True
    assert fs.listing(lists, "AAA", at(14, 46), c)["received_after_posting"] is False


def test_the_bots_own_age_rule_and_no_other(tmp_path):
    put_list(tmp_path, "20261201", "1430", "2026-12-01T14:30:00+00:00", [("AAA", 1.0, 0.1, 500)])
    c: dict = {}
    assert fs.listing(tmp_path, "AAA", at(14, 30) + borrow.STALE, c)["label"] == fs.LISTED
    old = fs.listing(tmp_path, "AAA", at(14, 30) + borrow.STALE + timedelta(seconds=1), c)
    assert (old["label"], old["why"]) == (fs.UNKNOWN, fs.TOO_OLD)
    assert fs.listing(tmp_path, "AAA", at(15, 0, day=2), c)["why"] == fs.TOO_OLD    # yesterday's list, a day old
    none = fs.listing(tmp_path, "AAA", at(15, 0, day=9), c)
    assert (none["label"], none["why"]) == (fs.UNKNOWN, fs.NO_LIST)
    assert fs.listing(tmp_path, "AAA", at(14, 29), c)["why"] == fs.NO_LIST          # nothing stamped before it


def test_a_file_that_cannot_be_read_is_unknown_and_an_older_list_never_stands_in(tmp_path):
    put_list(tmp_path, "20261201", "1430", "2026-12-01T14:30:00+00:00", [("AAA", 1.0, 0.1, 500)])
    (tmp_path / "20261201" / "1445.parquet").write_bytes(b"not a parquet file")
    c: dict = {}
    bad = fs.listing(tmp_path, "AAA", at(14, 50), c)
    assert (bad["label"], bad["why"], bad["list"]) == (fs.UNKNOWN, fs.UNREADABLE, "20261201/1445.parquet")
    assert fs.listing(tmp_path, "AAA", at(14, 44), c)["label"] == fs.LISTED         # before the bad file: unaffected
    pd.DataFrame({"symbol": ["AAA"], "snap": ["2026-12-01T15:00:00+00:00"]}).to_parquet(tmp_path / "20261201" / "1500.parquet")
    assert fs.listing(tmp_path, "AAA", at(15, 1), c)["why"] == fs.UNREADABLE        # no "avail" column
    put_list(tmp_path, "20261201", "1515", "2026-12-01T11:15:00+00:00", [("AAA", 1.0, 0.1, 500)])
    assert fs.listing(tmp_path, "AAA", at(15, 16), c)["why"] == fs.UNREADABLE       # the stamp inside is not its name
    put_list(tmp_path, "20261201", "1530", "2026-12-01T15:30:00", [("AAA", 1.0, 0.1, 500)])
    assert fs.listing(tmp_path, "AAA", at(15, 31), c)["why"] == fs.UNREADABLE       # a stamp with no zone
    put_list(tmp_path, "20261201", "1545", "2026-12-01T15:45:00+00:00", [("AAA", 1.0, 0.1, float("nan"))])
    assert fs.listing(tmp_path, "AAA", at(15, 46), c)["why"] == fs.UNREADABLE       # shares that are not a number
    (tmp_path / "20261201" / "notes.parquet").write_bytes(b"x")                     # a name that is not a time: ignored
    assert fs.listing(tmp_path, "AAA", at(14, 44), {})["label"] == fs.LISTED


def test_every_alert_has_exactly_one_row_and_missing_data_is_on_neither_side():
    seen = {(p, lab): fs.row_of(p, lab) for p in fs.PT for lab in fs.LABELS}
    assert set(seen.values()) == set(fs.ROWS)
    assert seen[(fs.PT_NO, fs.LISTED)] == fs.R_NEITHER and seen[(fs.PT_YES, fs.LISTED)] == fs.R_PT
    assert seen[(fs.PT_NO, fs.ZERO)] == fs.R_ZERO and seen[(fs.PT_NO, fs.ABSENT)] == fs.R_ABSENT    # shown apart
    assert seen[(fs.PT_YES, fs.ZERO)] == seen[(fs.PT_YES, fs.ABSENT)] == fs.R_BOTH
    for p in fs.PT:                                                                  # no list: never unflagged, never flagged
        assert seen[(p, fs.UNKNOWN)] == fs.R_UNKNOWN
    for lab in fs.LABELS:
        assert seen[(fs.PT_UNDET, lab)] == fs.R_UNKNOWN
    assert fs.R_UNKNOWN not in fs.FLAGGED and fs.R_NEITHER not in fs.FLAGGED
    assert [fs.price_test(x) for x in (True, False, None, "True", 1)] == [fs.PT_YES, fs.PT_NO, fs.PT_UNDET, fs.PT_UNDET, fs.PT_UNDET]


# ---------------------------------------------------------------- the tables

def frame(rows: list[dict]) -> pd.DataFrame:
    base = {"symbol": "X", "session": "2026-12-01", "net": 0.0, "pt": fs.PT_NO, "label": fs.LISTED, "why": None,
            "sigma": np.nan, "w_up": 1.0, "w_calm": 1.0, "avail": np.nan, "fee": np.nan, "stamp": np.nan, "taken": False,
            "size": np.nan, "received_after_posting": False}
    return pd.DataFrame([{**base, **r} for r in rows])


def test_every_table_adds_up_to_the_alerts_and_the_headline_keeps_unknown_apart():
    ev = frame([
        {"net": 0.10, "avail": 1000, "fee": 5.0, "stamp": 1000, "taken": True, "size": 500},          # neither, ENOUGH
        {"net": -0.20, "session": "2026-12-02", "avail": 100, "fee": 50.0, "stamp": 0, "taken": True, "size": 500},  # TOO FEW; stamp disagrees
        {"net": 0.04, "avail": 300, "fee": 20.0},                                                      # neither, untaken
        {"net": 0.30, "pt": fs.PT_YES, "avail": 800},                                                  # price test only
        {"net": -0.05, "label": fs.ZERO, "avail": 0.0, "stamp": 0},                                    # zero listed only
        {"net": 0.02, "label": fs.ABSENT, "stamp": 0},                                                 # not on the list only
        {"net": 0.40, "pt": fs.PT_YES, "label": fs.ABSENT},                                            # both
        {"net": -0.21, "label": fs.UNKNOWN, "why": fs.NO_LIST, "stamp": 700},                          # unknown: no list
        {"net": 0.07, "label": fs.UNKNOWN, "why": fs.TOO_OLD, "pt": fs.PT_YES},                        # unknown, though flagged
        {"net": 0.01, "pt": fs.PT_UNDET, "avail": 50, "received_after_posting": True},                 # unknown: price test
    ])
    t = fs.table(ev, CALM, M)
    assert t["alerts"] == 10 and t["sessions"] == 2
    assert sum(t["rows"][r]["n"] for r in fs.ROWS) == 10
    assert sum(t["grid"][p][lab]["n"] for p in fs.PT for lab in fs.LABELS) == 10
    assert sum(v["n"] for v in t["headline"].values()) == 10
    h = t["headline"]
    assert h["no exclusion flag"]["n"] == 3 and h["no exclusion flag"]["mean"] == pytest.approx((0.10 - 0.20 + 0.04) / 3)
    assert h["any exclusion flag"]["n"] == 4 and h["any exclusion flag"]["mean"] == pytest.approx((0.30 - 0.05 + 0.02 + 0.40) / 4)
    assert h["unknown (on neither side)"]["n"] == 3
    assert [t["rows"][r]["n"] for r in fs.ROWS] == [3, 1, 1, 1, 1, 3]
    assert t["unknown_causes"] == {fs.NO_LIST: 1, fs.TOO_OLD: 1, fs.UNREADABLE: 0, "price test undetermined, listing known": 1}
    assert t["shares_listed_any_price_test"]["n"] == 5                               # C8 reads the listed alerts, any state
    assert t["fee_of_shares_listed"] == {"with_a_fee": 3, "no_fee_published": 2, "q25": 12.5, "median": 20.0, "q75": 35.0}
    d = t["too_few_diagnostic"]
    assert (d[fs.ENOUGH]["n"], d[fs.TOO_FEW]["n"], d[fs.NOT_ASSESSABLE]["n"]) == (1, 1, 3)
    b = t["bot_stamp_beside_the_list"]
    assert b == {"no stamp": 5, "stamp, list unknown": 1, "agree": 3, "disagree (counted, not resolved)": 1}
    assert t["lists_received_after_the_posting"] == 1
    assert any("counts only" in line for line in t["first_lines"])                   # 0 alerts in M AND ABOVE


def test_no_size_is_ever_constructed_for_an_alert_the_book_did_not_take():
    x = frame([{"avail": 10, "taken": False, "size": np.nan}, {"avail": 10, "taken": False, "size": 5.0},
               {"avail": 10, "taken": True, "size": np.nan}, {"avail": 10, "taken": True, "size": 0.0},
               {"avail": 10, "taken": True, "size": 10.0}, {"avail": 10, "taken": True, "size": 10.5}])
    assert fs.diagnostic(x).tolist() == [fs.NOT_ASSESSABLE] * 4 + [fs.ENOUGH, fs.TOO_FEW]
    src = Path(fs.__file__).read_text()
    assert "WEIGHT" not in src and "BOOK" not in src                                 # the module knows no default size


def test_unknown_as_the_largest_row_is_said_first():
    ev = frame([{"label": fs.UNKNOWN, "why": fs.NO_LIST}] * 3 + [{"avail": 5}] * 2)
    assert fs.table(ev, CALM, M)["first_lines"][0].startswith("UNKNOWN is the largest row")
    assert not any(line.startswith("UNKNOWN") for line in fs.table(frame([{"avail": 5}] * 2), CALM, M)["first_lines"])


def test_the_volatility_column_gives_counts_only_when_the_row_is_small_and_the_registered_statistics_otherwise():
    g = fs.group(np.array([np.nan, 0.0, 0.01, CALM, 0.02, M, 0.09]), CALM, M).tolist()
    assert g == [fs.G_UNKNOWN, fs.G_UNKNOWN, fs.G_CALM, fs.G_MID, fs.G_MID, fs.G_JUMPY, fs.G_JUMPY]
    rng = np.random.default_rng(3)
    sig = np.concatenate([np.full(10, 0.01), np.full(10, 0.02), np.full(29, 0.05), [np.nan]])
    x = frame([{"net": float(n), "sigma": float(s), "w_up": 1.0 if not np.isfinite(s) else float(np.clip(s / M, 0.5, 2.0)),
                "w_calm": 0.0 if s < CALM else 1.0} for n, s in zip(rng.normal(0.01, 0.1, 50), sig, strict=True)])
    small = fs.vol(x, CALM, M)
    assert small["groups"] == {fs.G_CALM: 10, fs.G_MID: 10, fs.G_JUMPY: 29, fs.G_UNKNOWN: 1}
    assert small["too_small"] and small["vol_up"] is None and small["calm_skip"] is None
    more = pd.concat([x, frame([{"net": 0.5, "sigma": 0.05, "w_up": float(np.clip(0.05 / M, 0.5, 2.0))}])], ignore_index=True)
    v = fs.vol(more, CALM, M)
    net, w = more.net.to_numpy(), more.w_up.to_numpy()
    assert not v["too_small"] and v["groups"][fs.G_JUMPY] == 30
    assert v["vol_up"] == pytest.approx((w * net).sum() / w.sum() - net.mean())
    assert v["calm_skip"] == pytest.approx(net[more.w_calm.to_numpy() > 0].mean() - net.mean())
    assert fs.vol(more.iloc[:0], CALM, M)["groups"] == dict.fromkeys(fs.GROUPS, 0)


def doc_of(d: dict, status: str = "KEEP (lower95 +0.40%)") -> dict:
    doc = {"rule": fs.RULE, "month": "2026-12", "through": "2026-12-31", "f1_status": status, "d": d, "development": d,
           "beside": {"events of the record with no result": 2}}
    doc["informs"] = fs.informs(status, d)
    return doc


def test_the_split_says_only_its_two_fixed_things_and_has_no_verdict():
    lose = fs.table(frame([{"net": -0.02, "avail": 9}, {"net": 0.01, "avail": 9}, {"net": 0.5, "pt": fs.PT_YES, "label": fs.ZERO}]), CALM, M)
    said = fs.informs("KEEP (lower95 +0.40%)", lose)
    assert "does not sit in alerts with shares listed" in said[0] and "before anything else" in said[0]
    assert "too small to read" in said[1]
    assert "changes nothing" in fs.informs("DROP (mean net <= 0)", lose)[0]
    assert "changes nothing" in fs.informs("continue to 600 (lower95 -0.10%)", lose)[0]
    win = fs.table(frame([{"net": 0.02, "avail": 9}]), CALM, M)
    assert fs.informs("KEEP (lower95 +0.40%)", win)[0] == "F1 reads KEEP and the SHARES LISTED alerts are above zero."
    big = frame([{"net": -0.05, "sigma": 0.05, "w_up": 1.9, "avail": 9}] * 30 + [{"net": 0.10, "sigma": 0.01, "w_up": 0.5, "w_calm": 0.0, "avail": 9}] * 30)
    two = fs.informs("DROP (mean net <= 0)", fs.table(big, CALM, M))
    assert "`vol up`" in two[1] and "at or below zero" in two[1] and "does not sit in alerts a real account" in two[1]
    assert "`calm skip`" in two[2] and "at or below zero" in two[2]
    text = fs.render(doc_of(lose))
    flat = " ".join(text.split())
    for word in ("cannot be borrowed", "unborrowable", "verdict: "):
        assert word not in flat
    assert flat.count("impossible") == 1 and "no row is called impossible to borrow" in flat    # said once, as a denial
    assert "no verdict" in flat
    assert "not a locate quote" in flat and "never compared row by row" in flat                    # C7 and the unit of the development table
    order = [text.index(f"| {r} |") for r in fs.ROWS]
    assert order == sorted(order)                                                    # the row order is fixed in the code
    line = fs.summary_line(doc_of(lose))
    assert len(line) <= 300 and "no verdict" in line and "no flag 2 alerts" in line and "any flag 1" in line


# ---------------------------------------------------------------- the script: nothing before the read is due

def boom(*a, **k):
    raise AssertionError("the read was started")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(fsx, "OUT", tmp_path / "forward_split")
    monkeypatch.setattr(fsx, "SUMMARY", tmp_path / "forward_summary.json")
    monkeypatch.setattr(sys, "argv", ["forward_split.py"])
    return tmp_path


def test_nothing_is_computed_until_the_read_is_due(home, monkeypatch, capsys):
    monkeypatch.setattr(fsx, "read", boom)
    assert fsx.main() == 0 and capsys.readouterr().out.strip() == fsx.NOT_DUE       # no summary file at all
    fsx.SUMMARY.write_text("{ not json")
    assert fsx.main() == 0 and capsys.readouterr().out.strip() == fsx.NOT_DUE
    fsx.SUMMARY.write_text(json.dumps({"months": {"2026-11": {"n": 299, "through": "2026-11-27"}}}))
    assert fsx.main() == 0 and capsys.readouterr().out.strip() == fsx.NOT_DUE
    assert not fsx.OUT.exists()                                                      # and nothing was written


def test_check_never_reads_and_a_finished_read_is_never_repeated(home, monkeypatch, capsys):
    fsx.SUMMARY.write_text(json.dumps({"months": {"2026-12": {"n": 301, "through": "2026-12-31"}}}))
    monkeypatch.setattr(fsx, "read", boom)
    monkeypatch.setattr(sys, "argv", ["forward_split.py", "--check"])
    assert fsx.main() == 0 and "due (month 2026-12, sessions to 2026-12-31)" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["forward_split.py"])
    fsx.OUT.mkdir()
    (fsx.OUT / "result.json").write_text("{}")
    assert fsx.main() == 0 and "already read" in capsys.readouterr().out


def test_a_due_read_is_started_with_the_decision_month(home, monkeypatch):
    fsx.SUMMARY.write_text(json.dumps({"months": {"2026-11": {"n": 163, "through": "2026-11-27"},
                                                  "2026-12": {"n": 301, "through": "2026-12-31"},
                                                  "2027-01": {"n": 390, "through": "2027-01-29"}}}))
    got = []
    monkeypatch.setattr(fsx, "read", lambda month, through: got.append((month, through)) or 0)
    assert fsx.main() == 0 and got == [("2026-12", "2026-12-31")]


def bars(lows: list[float]) -> pd.DataFrame:
    ts = pd.date_range("2026-12-01 14:30", periods=len(lows), freq="1min", tz="UTC")
    return pd.DataFrame({"ts": ts, "open": lows, "high": lows, "low": lows, "close": lows, "rth": True})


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
    n = len(symbols)
    return pd.DataFrame({"symbol": symbols, "session": ["2026-12-01"] * n, "alert_type": ["new_high"] * n,
                         "posted_at": pd.to_datetime([f"2026-12-01T14:{minute - 1}:30+00:00"] * n, utc=True),
                         "entry_ts": pd.to_datetime([f"2026-12-01T14:{minute}:00+00:00"] * n, utc=True),
                         "entry": [2.0] * n, "cost_rt": [0.0125] * n, "status": ["ok"] * n})


def test_price_tests_use_the_minutes_completed_before_the_entry_and_a_failed_request_is_never_a_no():
    api = FakeApi({"FELL": (bars([10.0] * 5 + [8.9] + [10.0] * 10), (10.0, 9.9, 10.0)),      # traded 11% under the prior close
                   "CARRY": (bars([10.0] * 16), (10.0, 8.0, 9.5)),                           # yesterday's low was 16% under
                   "FLAT": (bars([10.0] * 16), (10.0, 9.9, 10.0)),
                   "LATER": (bars([10.0] * 10 + [8.0] * 6), (10.0, 9.9, 10.0)),              # fell only in the entry minute
                   "NOPRIOR": (bars([10.0] * 16), (None, None, None)), "DOWN": "fail"})
    flags, failed = fsx.price_tests(api, events(["FELL", "CARRY", "FLAT", "LATER", "NOPRIOR", "DOWN"]))
    assert flags == [True, True, False, False, None, None] and failed == 1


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


def test_volatility_comes_from_the_shadows_own_lines_and_a_missing_line_is_unknown():
    ev = events(["AAA", "BBB"]).assign(net=[0.05, -0.02], session="2026-12-01")
    up = pd.DataFrame({"symbol": ["AAA"], "session": ["2026-12-01"], "sigma": [0.05], "w": [1.9577], "net": [0.06]})
    calm = pd.DataFrame({"symbol": ["AAA"], "session": ["2026-12-01"], "w": [1.0]})
    out, notes = fsx.with_volatility(ev, up, calm)
    a, b = out.iloc[0], out.iloc[1]
    assert a.sigma == 0.05 and a.w_up == 1.9577 and np.isnan(b.sigma) and b.w_up == 1.0 and b.w_calm == 1.0
    assert notes == {fsx.NO_SHADOW_LINE: 1, "alerts whose net differs from the shadow's stored net": 1}


def stub_read(monkeypatch, home, ev: pd.DataFrame, api_table: dict, nets: list[float], calls: list):
    """Everything ``read`` loads from the other scripts and from the vendor, replaced by stand-ins."""
    import exec_ledger

    def score(e, store):
        calls.append("score")
        return pd.DataFrame({"net": nets})

    monkeypatch.setitem(sys.modules, "alert_fade_forward", SimpleNamespace(
        CHANNEL="x", DB="x", SEED=1, decision=lambda t, rng: "KEEP (lower95 +0.40%)",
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
    up, calm = home / "up.csv", home / "calm.csv"
    pd.DataFrame({"symbol": ev.symbol, "session": ev.session, "sigma": 0.05, "w": 1.9, "net": nets}).to_csv(up, index=False)
    pd.DataFrame({"symbol": ev.symbol, "session": ev.session, "w": 1.0}).to_csv(calm, index=False)
    monkeypatch.setattr(fsx, "SHADOW_UP", up)
    monkeypatch.setattr(fsx, "SHADOW_CALM", calm)
    monkeypatch.setattr(borrow, "ROOT", home / "borrow")


def test_failed_requests_stop_the_read_before_any_result_is_computed(home, monkeypatch, capsys):
    ev, calls = events(["AAA", "BBB", "CCC"]), []
    stub_read(monkeypatch, home, ev, {"AAA": "fail", "BBB": (bars([10.0] * 16), (10.0, 9.9, 10.0)),
                                      "CCC": (bars([10.0] * 16), (10.0, 9.9, 10.0))}, [0.1, 0.1, 0.1], calls)
    assert fsx.read("2026-12", "2026-12-31") == 0                                    # one postponed night is not a failure
    assert "not read tonight (1 of 3 price-test requests failed)" in capsys.readouterr().out
    assert calls == [] and [f.name for f in fsx.OUT.iterdir()] == ["postponed.json"]    # no result computed or written


def test_a_shadow_that_is_missing_or_behind_stops_the_read_and_nothing_is_written(home, monkeypatch, capsys):
    ev, calls = events(["AAA", "BBB", "CCC"]), []
    ok = (bars([10.0] * 16), (10.0, 9.9, 10.0))
    stub_read(monkeypatch, home, ev, {"AAA": ok, "BBB": ok, "CCC": ok}, [0.10, -0.20, 0.05], calls)
    whole = pd.read_csv(fsx.SHADOW_UP)
    whole.iloc[:2].to_csv(fsx.SHADOW_UP, index=False)                               # the shadow has not reached CCC yet
    only_the_count = lambda: [f.name for f in fsx.OUT.iterdir()] == ["postponed.json"]   # noqa: E731
    assert fsx.read("2026-12", "2026-12-31") == 0
    assert "1 of 3 alerts have no line in the volatility shadow" in capsys.readouterr().out and only_the_count()
    fsx.SHADOW_UP.unlink()
    assert fsx.read("2026-12", "2026-12-31") == 0
    assert "could not be read" in capsys.readouterr().out and only_the_count()
    fsx.SHADOW_UP.write_text("symbol,session\nAAA,2026-12-01\n")                    # caught half written: columns missing
    assert fsx.read("2026-12", "2026-12-31") == 0 and only_the_count()
    assert json.loads((fsx.OUT / "postponed.json").read_text())["nights"] == 1      # three runs, one night
    whole.to_csv(fsx.SHADOW_UP, index=False)
    assert fsx.read("2026-12", "2026-12-31") == 0 and (fsx.OUT / "result.json").exists()


def test_a_postponed_read_is_quiet_for_two_nights_said_on_the_third_and_then_weekly(home, monkeypatch, capsys):
    from datetime import date, timedelta

    codes = []
    for night in range(17):
        monkeypatch.setattr(fsx, "today", lambda d=date(2027, 1, 1) + timedelta(days=night): d)
        codes.append(fsx.postponed("the vendor was busy"))
        assert fsx.postponed("the vendor was busy") == 0                            # a rerun the same day never texts twice
    assert [i + 1 for i, c in enumerate(codes) if c] == [3, 10, 17] and set(codes) == {0, 3}
    doc = json.loads((fsx.OUT / "postponed.json").read_text())
    assert doc == {"nights": 17, "last": "2027-01-17", "reason": "the vendor was busy"}
    assert "night 17 without the read" in capsys.readouterr().out
    assert sorted(f.name for f in fsx.OUT.iterdir()) == ["postponed.json"]          # a count; no result, no label
    for bad in ("{ not json", '{"nights": true, "last": "2027-01-17"}', '{"nights": -4, "last": "x"}', '{"nights": "9"}'):
        (fsx.OUT / "postponed.json").write_text(bad)                                # a damaged count starts again, quietly
        monkeypatch.setattr(fsx, "today", lambda: date(2027, 2, 1))
        assert fsx.postponed("x") == 0 and json.loads((fsx.OUT / "postponed.json").read_text())["nights"] == 1


def test_the_whole_read_writes_its_result_last_and_is_final(home, monkeypatch, capsys):
    ev, calls = events(["AAA", "BBB", "CCC"]), []
    put_list(home / "borrow", "20261201", "1430", "2026-12-01T14:30:00+00:00", [("AAA", 12.0, 0.1, 500), ("BBB", 5.0, 0.1, 0)])
    ok = (bars([10.0] * 16), (10.0, 9.9, 10.0))
    stub_read(monkeypatch, home, ev, {"AAA": ok, "BBB": ok, "CCC": (bars([10.0] * 5 + [8.0] + [10.0] * 10), (10.0, 9.9, 10.0))},
              [0.10, -0.20, float("nan")], calls)
    fsx.SUMMARY.write_text(json.dumps({"months": {"2026-12": {"n": 301, "through": "2026-12-31"}}}))
    assert fsx.main() == 0 and calls == ["score"]
    doc = json.loads((fsx.OUT / "result.json").read_text())
    assert doc["rule"] == fs.RULE and doc["month"] == "2026-12" and doc["f1_status"].startswith("KEEP")
    d = doc["d"]
    assert d["alerts"] == 2 and d["rows"][fs.R_NEITHER]["n"] == 1 and d["rows"][fs.R_ZERO]["n"] == 1
    assert doc["beside"]["events of the record with no result (no bar after the entry), in no row"] == 1
    assert doc["beside"]["the record's own count at that month-end"] == 301
    assert doc["beside"][fsx.NO_SHADOW_LINE] == 0
    assert doc["development"]["alerts"] == 0                                         # its own table, never added to D
    assert d["bot_stamp_beside_the_list"]["agree"] == 1 and d["too_few_diagnostic"][fs.ENOUGH]["n"] == 1
    line = json.loads((fsx.OUT / "shadow_summary.json").read_text())
    assert line["asof"] == "2026-12-31" and "no verdict" in line["line"] and len(line["line"]) <= 300
    assert line["read_on"] == datetime.now(fsx.ET).date().isoformat()               # the report shows it from that day
    got = pd.read_csv(fsx.OUT / "alerts.csv")
    assert list(got.symbol) == ["AAA", "BBB"] and "channel" not in got.columns
    assert not (fsx.OUT / "result.json.tmp").exists() and "## Sessions from 2026-11-23 (D): 2 alerts" in (fsx.OUT / "report.md").read_text()
    capsys.readouterr()
    monkeypatch.setattr(fsx, "read", boom)
    assert fsx.main() == 0 and "already read" in capsys.readouterr().out             # never a second read


def test_the_nightly_report_shows_the_line_for_a_few_days_from_the_read_and_never_before(tmp_path):
    from datetime import date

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
