"""The forward record by exclusion flag (clarification_forward_borrow_split_2026-11-25, accepted 2026-12-16, with
extension E1 and amendment A1): the label of an alert from the list this system HELD at the cutoff, the rows, the
tables and the wording. The script and the one read: ``test_forward_split_read.py``. No network, no real data."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from sgt.fast import borrow
from sgt.fast import forward_split as fs
from tests.fast.forward_split_kit import CALM, M, at, frame, put_list

KEEP = "KEEP (lower95 +0.40%)"


@pytest.fixture
def lists(tmp_path):
    put_list(tmp_path, "20261201", "1415", "2026-12-01T14:15:10+00:00",
             [("AAA", 12.5, 0.1, 500), ("ZZZ", 80.0, 0.1, 0), ("NOFEE", float("nan"), 0.1, 900)],
             received="2026-12-01T14:15:30+00:00")
    put_list(tmp_path, "20261201", "1430", "2026-12-01T14:30:10+00:00", [("AAA", 12.5, 0.1, 0)],
             received="2026-12-01T14:31:00+00:00")
    return tmp_path


# ---------------------------------------------------------------- when the read is due (amendment A1, point 3)

def test_a_point_of_f1_is_the_first_finished_month_with_enough_trades_and_a_malformed_summary_is_never_one():
    months = {"2026-10": {"n": 9, "through": "2026-10-30"}, "2026-11": {"n": 163, "through": "2026-11-27"}}
    assert fs.due({"months": months}) is None
    months["2026-12"] = {"n": 300, "through": "2026-12-31"}
    months["2027-01"] = {"n": 388, "through": "2027-01-29"}
    assert fs.due({"months": months}) == ("2026-12", "2026-12-31")
    assert fs.due({"months": months}, fs.EXTEND_N) is None                          # the 600 point is its own point
    months["2027-03"] = {"n": 611, "through": "2027-03-31"}
    assert fs.due({"months": months}, fs.EXTEND_N) == ("2027-03", "2027-03-31")
    for bad in (None, [], {"months": None}, {"months": {"2026-12": {"n": True, "through": "2026-12-31"}}},
                {"months": {"2026-12": {"n": "300", "through": "2026-12-31"}}},
                {"months": {"2026-12": {"n": 300, "through": ""}}}, {"months": {"2026-12": [300]}}):
        assert fs.due(bad) is None, bad


def test_only_keep_and_drop_are_decisions_of_f1():
    assert fs.decided(KEEP) and fs.decided("KEEP (mean net > 0 at n >= 600)") and fs.decided("DROP (mean net <= 0)")
    for not_yet in ("continue to 600 (lower95 -0.10%)", "collecting (299/300 trades)", "no event", "", None, 7, "keep"):
        assert not fs.decided(not_yet), not_yet


# ---------------------------------------------------------------- C1 / C2 / A1: one label, from the list in hand

def test_the_label_comes_from_the_newest_list_received_at_or_before_the_cutoff(lists):
    c: dict = {}
    a = fs.listing(lists, "AAA", at(14, 20), c)
    assert (a["label"], a["avail"], a["fee"], a["list"]) == (fs.LISTED, 500.0, 12.5, "20261201/1415.parquet")
    assert a["received"] == "2026-12-01T14:15:30+00:00" and a["snap"] == "2026-12-01T14:15:10+00:00"
    assert fs.listing(lists, "ZZZ", at(14, 20), c)["label"] == fs.ZERO              # on the list with no shares
    assert fs.listing(lists, "QQQ", at(14, 20), c)["label"] == fs.ABSENT            # a list was held; it is not on it
    assert fs.listing(lists, "NOFEE", at(14, 20), c)["fee"] is None                 # listed, fee not published
    assert fs.listing(lists, "AAA", at(14, 15, 20), c)["why"] == fs.NO_LIST         # stamped, not yet received: none in hand


def test_a_list_stamped_by_the_cutoff_but_received_after_it_is_identified_and_never_used(lists):
    c: dict = {}
    late = fs.listing(lists, "AAA", at(14, 30, 40), c)          # the 14:30 list exists (stamp 14:30:10), arrives 14:31:00
    assert (late["label"], late["list"]) == (fs.LISTED, "20261201/1415.parquet")    # the list in hand decides
    assert late["newer_after_cutoff"] is True
    assert (late["stamp_list"], late["stamp_label"]) == ("20261201/1430.parquet", fs.ZERO)   # kept beside, not used
    held = fs.listing(lists, "AAA", at(14, 31), c)              # from its receipt time on, it is the list in hand
    assert (held["label"], held["list"], held["newer_after_cutoff"]) == (fs.ZERO, "20261201/1430.parquet", False)
    # a list named for the cutoff's own minute but stamped seconds AFTER the cutoff did not exist yet: not "newer"
    early = fs.listing(lists, "AAA", at(14, 30, 5), c)
    assert (early["label"], early["newer_after_cutoff"], early["stamp_list"]) == (fs.LISTED, False, "20261201/1415.parquet")


def test_a_list_with_no_stored_receipt_time_cannot_be_shown_to_have_been_held(tmp_path):
    put_list(tmp_path, "20261124", "1430", "2026-11-24T14:30:10+00:00", [("AAA", 9.0, 0.1, 500)], received=None)
    c: dict = {}
    old = fs.listing(tmp_path, "AAA", at(14, 40).replace(month=11, day=24), c)
    assert (old["label"], old["why"]) == (fs.UNKNOWN, fs.NO_RECEIPT) and "avail" not in old
    assert (old["stamp_list"], old["stamp_label"]) == ("20261124/1430.parquet", fs.LISTED)   # what its stamp would say
    assert "received" not in old
    # a newer list that arrived late does not make the older, receipt-less one usable
    put_list(tmp_path, "20261124", "1445", "2026-11-24T14:45:10+00:00", [("AAA", 9.0, 0.1, 0)],
             received="2026-11-24T14:50:00+00:00")
    both = fs.listing(tmp_path, "AAA", at(14, 46).replace(month=11, day=24), {})
    assert (both["why"], both["newer_after_cutoff"], both["stamp_label"]) == (fs.NO_RECEIPT, True, fs.ZERO)
    # a receipt time with no zone is not a receipt time
    put_list(tmp_path, "20261125", "1430", "2026-11-25T14:30:10+00:00", [("AAA", 9.0, 0.1, 500)],
             received="2026-11-25T14:30:30")
    assert fs.listing(tmp_path, "AAA", at(14, 40).replace(month=11, day=25), {})["why"] == fs.NO_RECEIPT


def test_the_bots_own_age_rule_and_no_other(tmp_path):
    put_list(tmp_path, "20261201", "1430", "2026-12-01T14:30:00+00:00", [("AAA", 1.0, 0.1, 500)])
    c: dict = {}
    assert fs.listing(tmp_path, "AAA", at(14, 30) + borrow.STALE, c)["label"] == fs.LISTED
    old = fs.listing(tmp_path, "AAA", at(14, 30) + borrow.STALE + timedelta(seconds=1), c)
    assert (old["label"], old["why"]) == (fs.UNKNOWN, fs.TOO_OLD)                   # measured from the list's stamp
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

def test_every_table_adds_up_to_the_alerts_and_nothing_received_later_moves_a_label():
    ev = frame([
        {"net": 0.10, "avail": 1000, "fee": 5.0, "stamp": 1000, "taken": True, "size": 500},          # neither, ENOUGH
        {"net": -0.20, "session": "2026-12-02", "avail": 100, "fee": 50.0, "stamp": 0, "taken": True, "size": 500},  # TOO FEW; stamp disagrees
        {"net": 0.04, "avail": 300, "fee": 20.0, "newer_after_cutoff": True, "stamp_label": fs.ZERO},  # neither; a later list says zero
        {"net": 0.30, "pt": fs.PT_YES, "avail": 800},                                                  # price test only
        {"net": -0.05, "label": fs.ZERO, "avail": 0.0, "stamp": 0, "pt_after": True},                  # zero only; price test began after
        {"net": 0.02, "label": fs.ABSENT, "stamp": 0, "newer_after_cutoff": True, "stamp_label": fs.ABSENT},   # a later list says the same
        {"net": 0.40, "pt": fs.PT_YES, "label": fs.ABSENT},                                            # both
        {"net": -0.21, "label": fs.UNKNOWN, "why": fs.NO_LIST, "stamp": 700},                          # unknown: no list
        {"net": 0.07, "label": fs.UNKNOWN, "why": fs.TOO_OLD, "pt": fs.PT_YES},                        # unknown, though flagged
        {"net": 0.01, "pt": fs.PT_UNDET, "avail": 50},                                                 # unknown: price test
        {"net": 0.03, "label": fs.UNKNOWN, "why": fs.NO_RECEIPT, "stamp_label": fs.LISTED, "vol_why": fs.V_NO_LINE},
    ])
    t = fs.table(ev, CALM, M)
    assert t["alerts"] == 11 and t["sessions"] == 2
    assert sum(t["rows"][r]["n"] for r in fs.ROWS) == 11
    assert sum(t["grid"][p][lab]["n"] for p in fs.PT for lab in fs.LABELS) == 11
    assert sum(v["n"] for v in t["headline"].values()) == 11
    assert sum(sum(t["rows"][r]["volatility"]["groups"].values()) for r in fs.ROWS) == 11
    h = t["headline"]
    assert h["no exclusion flag"]["n"] == 3 and h["no exclusion flag"]["mean"] == pytest.approx((0.10 - 0.20 + 0.04) / 3)
    assert h["any exclusion flag"]["n"] == 4 and h["any exclusion flag"]["mean"] == pytest.approx((0.30 - 0.05 + 0.02 + 0.40) / 4)
    assert h["unknown (on neither side)"]["n"] == 4
    assert [t["rows"][r]["n"] for r in fs.ROWS] == [3, 1, 1, 1, 1, 4]
    assert t["unknown_causes"] == {fs.NO_LIST: 1, fs.TOO_OLD: 1, fs.UNREADABLE: 0, fs.NO_RECEIPT: 1,
                                   "price test undetermined, listing known": 1}
    assert t["shares_listed_any_price_test"]["n"] == 5                               # C8 reads the listed alerts, any state
    assert t["fee_of_shares_listed"] == {"with_a_fee": 3, "no_fee_published": 2, "q25": 12.5, "median": 20.0, "q75": 35.0}
    d = t["too_few_diagnostic"]
    assert (d[fs.ENOUGH]["n"], d[fs.TOO_FEW]["n"], d[fs.NOT_ASSESSABLE]["n"]) == (1, 1, 3)
    b = t["bot_stamp_beside_the_list"]
    assert b == {"no stamp": 6, "stamp, list unknown": 1, "agree": 3, "disagree (counted, not resolved)": 1}
    assert list(t["after_the_cutoff"].values()) == [2, 1, 1]                         # identified and counted; rows unchanged
    assert t["receipt_not_recorded_by_the_lists_own_stamp"] == {fs.LISTED: 1, fs.ZERO: 0, fs.ABSENT: 0, "not readable": 0}
    assert t["volatility_unknown_causes"] == {fs.V_NO_LINE: 1, fs.V_NO_SIGMA: 0}
    first = t["first_lines"]
    assert first[0].startswith("UNKNOWN is the largest row")
    assert "too small to read" in first[1] and "not a result for or against" in first[1] and "counts only" in first[1]
    assert first[2].startswith("INCOMPLETE volatility column: 1 alert(s)") and "cause is not established" in first[2]
    assert "none is left out" in first[2]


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


def test_statistics_are_withheld_on_a_small_headline_row_only_and_small_is_never_a_result():
    g = fs.group(np.array([np.nan, 0.0, 0.01, CALM, 0.02, M, 0.09]), CALM, M).tolist()
    assert g == [fs.G_UNKNOWN, fs.G_UNKNOWN, fs.G_CALM, fs.G_MID, fs.G_MID, fs.G_JUMPY, fs.G_JUMPY]
    rng = np.random.default_rng(3)
    sig = np.concatenate([np.full(10, 0.01), np.full(10, 0.02), np.full(29, 0.05), [np.nan]])
    x = frame([{"net": float(n), "sigma": float(s), "w_up": 1.0 if not np.isfinite(s) else float(np.clip(s / M, 0.5, 2.0)),
                "w_calm": 0.0 if s < CALM else 1.0} for n, s in zip(rng.normal(0.01, 0.1, 50), sig, strict=True)])
    net, w = x.net.to_numpy(), x.w_up.to_numpy()
    head = fs.vol(x, CALM, M, headline=True)                    # E1's written rule: the HEADLINE row, under 30
    assert head["groups"] == {fs.G_CALM: 10, fs.G_MID: 10, fs.G_JUMPY: 29, fs.G_UNKNOWN: 1}
    assert head["insufficient"] and head["withheld"] and head["vol_up"] is None and head["calm_skip"] is None
    beside = fs.vol(x, CALM, M)                                 # a row beside it: its statistics, with its counts
    assert beside["insufficient"] and not beside["withheld"] and beside["groups"] == head["groups"]
    assert beside["vol_up"] == pytest.approx((w * net).sum() / w.sum() - net.mean())
    more = pd.concat([x, frame([{"net": 0.5, "sigma": 0.05, "w_up": float(np.clip(0.05 / M, 0.5, 2.0))}])], ignore_index=True)
    v = fs.vol(more, CALM, M, headline=True)
    net, w = more.net.to_numpy(), more.w_up.to_numpy()
    assert not v["insufficient"] and not v["withheld"] and v["groups"][fs.G_JUMPY] == 30
    assert v["vol_up"] == pytest.approx((w * net).sum() / w.sum() - net.mean())
    assert v["calm_skip"] == pytest.approx(net[more.w_calm.to_numpy() > 0].mean() - net.mean())
    empty = fs.vol(more.iloc[:0], CALM, M, headline=True)
    assert empty["groups"] == dict.fromkeys(fs.GROUPS, 0) and empty["vol_up"] is None
    t = fs.table(x.assign(avail=9.0), CALM, M)                  # the whole table: only the first row is withheld
    assert t["rows"][fs.R_NEITHER]["volatility"]["withheld"] and not t["all_alerts"]["volatility"]["withheld"]
    assert not any(t["rows"][r]["volatility"]["withheld"] for r in fs.ROWS[1:])


def doc_of(d: dict, status: str = KEEP, gone: list | None = None) -> dict:
    doc = {"rule": fs.RULE, "month": "2026-12", "through": "2026-12-31", "f1_status": status, "d": d, "development": d,
           "beside": {"events of the record with no result": 2}, "no_volatility_line": gone or []}
    doc["informs"] = fs.informs(status, d)
    return doc


def test_the_split_says_only_its_two_fixed_things_and_has_no_verdict():
    lose = fs.table(frame([{"net": -0.02, "avail": 9}, {"net": 0.01, "avail": 9}, {"net": 0.5, "pt": fs.PT_YES, "label": fs.ZERO}]), CALM, M)
    said = fs.informs(KEEP, lose)
    assert "does not sit in alerts with shares listed" in said[0] and "before anything else" in said[0]
    assert "2 alerts, bar-replay mean -0.50%" in said[0]                             # the sentence carries its count
    assert "insufficient sample" in said[1] and "not a result for or against" in said[1]
    assert "changes nothing" in fs.informs("DROP (mean net <= 0)", lose)[0]
    waiting = fs.informs("continue to 600 (lower95 -0.10%)", lose)[0]                # not a decision: nothing follows
    assert "has not decided" in waiting and "nothing follows" in waiting
    win = fs.table(frame([{"net": 0.02, "avail": 9}]), CALM, M)
    assert fs.informs(KEEP, win)[0].startswith("F1 reads KEEP and the SHARES LISTED alerts are above zero (1 alerts,")
    none = fs.table(frame([{"net": 0.02, "label": fs.UNKNOWN, "why": fs.NO_RECEIPT}, {"net": 0.3, "label": fs.ZERO}]), CALM, M)
    nothing = fs.informs(KEEP, none)[0]                                              # no listed alert: missing evidence
    assert "holds no SHARES LISTED alert" in nothing and "missing evidence, not a result" in nothing
    assert "above zero" not in nothing and "under zero" not in nothing
    big = frame([{"net": -0.05, "sigma": 0.05, "w_up": 1.9, "avail": 9}] * 30 + [{"net": 0.10, "sigma": 0.01, "w_up": 0.5, "w_calm": 0.0, "avail": 9}] * 30)
    two = fs.informs("DROP (mean net <= 0)", fs.table(big, CALM, M))
    assert "`vol up`" in two[1] and "at or below zero" in two[1] and "does not sit in alerts a real account" in two[1]
    assert "`calm skip`" in two[2] and "at or below zero" in two[2]


def test_the_report_names_its_unit_and_never_reads_a_pricing_difference_as_strategy():
    lose = fs.table(frame([{"net": -0.02, "avail": 9}, {"net": 0.01, "avail": 9}, {"net": 0.5, "pt": fs.PT_YES, "label": fs.ZERO}]), CALM, M)
    text = fs.render(doc_of(lose, gone=[{"symbol": "QQQ", "session": "2026-12-01", "session_in_shadow": False}]))
    flat = " ".join(text.split())
    for word in ("cannot be borrowed", "unborrowable", "verdict: ", "plumbing"):
        assert word not in flat
    assert flat.count("impossible") == 1 and "no row is called impossible to borrow" in flat    # said once, as a denial
    assert "no verdict" in flat
    assert "Every figure is a BAR-REPLAY net" in flat and "It is not an execution-model net" in flat
    assert "it is not evidence about the strategy" in flat
    assert "were EXECUTION-MODEL nets" in flat and "never compared row by row" in flat and "not a locate quote" in flat
    assert "the IBKR list this system held at the alert's posting time" in flat
    assert "insufficient sample: counts only" in flat                                # the headline row of this table is small
    assert "- QQQ 2026-12-01: the shadow holds no other line for that session" in text and "cause not established" in flat
    order = [text.index(f"| {r} |") for r in fs.ROWS]
    assert order == sorted(order)                                                    # the row order is fixed in the code
    line = fs.summary_line(doc_of(lose))
    assert len(line) <= 300 and "no verdict" in line and "no flag 2 alerts" in line and "any flag 1" in line
    assert "bar-replay nets" in line
