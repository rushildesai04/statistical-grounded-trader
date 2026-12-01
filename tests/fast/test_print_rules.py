"""print-eligibility-v1: a sale-condition letter is read per tape, never universally. Also pins, as a record and not
as an endorsement, where the FROZEN execution model's single list differs (it is not changed here)."""
import numpy as np
import pandas as pd
import pytest

from sgt.decision.intrabar import EXCLUDED_CONDITIONS, clean_trades
from sgt.fast import exec_model as em
from sgt.fast import print_rules as pr


def test_the_version_names_its_date():
    assert pr.VERSION == "print-eligibility-v1 2026-11-30"


@pytest.mark.parametrize("tape, conds", [("A", (" ",)), ("B", ("F",)), ("A", (" ", "E")), ("A", ("K",)), ("C", ("@",)),
                                         ("C", ("@", "F")), ("C", ("B",)), ("C", ("Y",)), ("A", ()), ("", ("@", "F"))])
def test_ordinary_executions_of_a_round_lot_can_fill(tape, conds):
    assert pr.refusal(tape, conds, 100.0) is None


@pytest.mark.parametrize("tape, conds, why", [
    ("A", ("B",), "average price"), ("B", ("B",), "average price"), ("C", ("W",), "average price"),
    ("A", ("W",), "code not in the tape's table"),       # CTA has no "W"
    ("A", ("G",), "code not in the tape's table"),       # nor "G"
    ("C", ("G",), "out of sequence"), ("C", ("E",), "reserved code"), ("C", ("1",), "special trade (stopped stock)"),
    ("C", ("A",), "special trade (acquisition)"), ("A", ("Y",), "code not in the tape's table"),
    ("", ("B",), "tape unknown: the code's meaning depends on the tape"),
    ("", ("E",), "tape unknown: the code's meaning depends on the tape"),
    ("", ("I",), "odd lot"), ("", ("J",), "code not in the tape's table"), ("C", ("@", "?"), "code not in the tape's table"),
])
def test_one_letter_has_no_universal_meaning(tape, conds, why):
    assert pr.refusal(tape, conds, 500.0) == why


def test_a_print_under_a_round_lot_and_a_corrected_print_never_fill():
    assert pr.refusal("C", ("@",), 99.0) == "odd lot"
    assert pr.refusal("C", ("@",), 500.0, corrected=True) == "corrected"


def test_fail_closed_every_code_of_both_plans_is_either_a_fill_or_refused_with_a_reason():
    cta = set(" BCEFHIKLMNOPQRTUVXZ456789")
    utp = set("@ABCDEFGHIKLMNOPQRSTUVWXYZ1456789")
    for plan, codes, tape in ((pr.CTA, cta, "A"), (pr.UTP, utp, "C")):
        for c in codes:
            assert (c in pr.FILLS[plan]) != (c in pr.REFUSED[plan]), (plan, c)
            assert (pr.refusal(tape, (c,), 500.0) is None) == (c in pr.FILLS[plan])


def test_whatever_the_official_record_refuses_cannot_fill_on_any_tape():
    for tape in ("A", "B", "C", ""):
        for c in EXCLUDED_CONDITIONS:
            assert pr.refusal(tape, (c,), 500.0) is not None and pr.official(tape, (c,)) is False, (tape, c)


def test_an_average_price_print_is_never_price_setting():
    assert pr.official("A", ("B",)) is False and pr.official("B", ("B",)) is False and pr.official("", ("B",)) is False
    assert pr.official("C", ("W",)) is False
    assert pr.official("C", ("B",)) is True          # bunched: an ordinary trade on tape C
    assert pr.official("A", (" ",)) is True and pr.official("C", ("@", "F")) is True


# --- the frozen execution model, as it is (docs/findings/exec_model_2026-11-21.md): recorded, not changed -----------------

T0 = pd.Timestamp("2026-11-24T15:00:00Z")


def _row(after_s, px, conds, tape, size=500):
    return {"t": (T0 + pd.Timedelta(seconds=after_s)).isoformat(), "p": px, "s": size, "c": list(conds), "z": tape}


def test_recorded_the_frozen_cleaning_keeps_an_average_price_print_of_tapes_a_and_b():
    kept = clean_trades([_row(1, 9.99, ("B",), "A"), _row(2, 9.99, ("W",), "C"), _row(3, 5.0, (" ",), "A")])
    assert [float(p) for p in kept[:, 1]] == [9.99, 5.0]      # the tape-A average-price print is still there


def test_recorded_such_a_print_can_set_the_time_of_a_stop_crossing_in_the_frozen_model_but_not_create_one():
    """The frozen model looks for a crossing only in a minute whose OFFICIAL bar reached the level. So an average-price
    print cannot create a crossing by itself (its minute's bar never reached the level: test 1), but inside a minute
    that did reach it, it can be taken as the FIRST crossing (test 2). Recorded for the owner; nothing is changed."""
    def tape(bar_high, rows):
        bars = pd.DataFrame({"ts": [T0], "open": [5.0], "high": [bar_high], "low": [5.0], "close": [5.0]})
        got = clean_trades(rows)
        return em.Tape(lambda s, t: None, lambda s, a, z: got, bars, T0 + pd.Timedelta(hours=1))
    avg = _row(10, 6.50, ("B",), "A")
    alone = em.first_touch(tape(5.20, [avg]), "X", T0, T0 + pd.Timedelta(minutes=1), hi=6.0)
    assert alone is None
    hit = em.first_touch(tape(6.10, [avg, _row(40, 6.10, (" ",), "A")]), "X", T0, T0 + pd.Timedelta(minutes=1), hi=6.0)
    assert hit is not None and hit[0] == T0 + pd.Timedelta(seconds=10) and hit[1] == 6.50
    assert isinstance(clean_trades([avg]), np.ndarray)


# --- the proposed per-tape cleaning (average-price-per-tape-v1): beside the frozen one, wired into nothing ----------------

def test_the_per_tape_cleaning_equals_the_frozen_one_except_for_average_price_prints_of_tapes_a_and_b():
    same = [_row(1, 5.0, (" ",), "A"), _row(2, 5.1, ("F",), "B"), _row(3, 5.2, ("@",), "C"), _row(4, 5.3, ("B",), "C"),
            _row(5, 9.9, ("@", "I"), "C"), _row(6, 9.9, ("Z",), "A"), _row(7, 9.9, ("@", "W"), "C"), {"t": "x", "p": 1, "s": 1},
            _row(8, -1.0, (" ",), "A"), _row(9, 5.4, ("@", "4"), "C")]
    assert pr.clean_trades_average_price_per_tape(same).tolist() == clean_trades(same).tolist()
    avg = [_row(1, 9.99, ("B",), "A"), _row(2, 9.98, ("B",), "B"), _row(3, 5.0, (" ",), "A")]
    assert [float(p) for p in clean_trades(avg)[:, 1]] == [9.99, 9.98, 5.0]                 # the frozen list keeps both
    assert [float(p) for p in pr.clean_trades_average_price_per_tape(avg)[:, 1]] == [5.0]
    unknown = [{k: v for k, v in _row(1, 9.99, ("B",), "A").items() if k != "z"}]
    assert len(pr.clean_trades_average_price_per_tape(unknown)) == 0 and len(clean_trades(unknown)) == 1   # tape unknown: the stricter reading
    assert pr.clean_trades_average_price_per_tape([]).shape == (0, 3) and pr.CLEANING == "average-price-per-tape-v1 2026-12-01"


def test_with_the_per_tape_cleaning_an_average_price_print_no_longer_sets_the_time_of_a_stop_crossing():
    """The same tape as the 'recorded' test above: under the frozen cleaning the average-price print at +10 s is taken
    as the first crossing; under the per-tape cleaning the first OFFICIAL print at the level is (+40 s)."""
    rows = [_row(10, 6.50, ("B",), "A"), _row(40, 6.10, (" ",), "A")]
    bars = pd.DataFrame({"ts": [T0], "open": [5.0], "high": [6.10], "low": [5.0], "close": [5.0]})
    def tape(clean):
        got = clean(rows)
        return em.Tape(lambda s, t: None, lambda s, a, z: got, bars, T0 + pd.Timedelta(hours=1))
    frozen = em.first_touch(tape(clean_trades), "X", T0, T0 + pd.Timedelta(minutes=1), hi=6.0)
    per_tape = em.first_touch(tape(pr.clean_trades_average_price_per_tape), "X", T0, T0 + pd.Timedelta(minutes=1), hi=6.0)
    assert frozen[0] == T0 + pd.Timedelta(seconds=10) and frozen[1] == 6.50
    assert per_tape[0] == T0 + pd.Timedelta(seconds=40) and per_tape[1] == 6.10


def test_the_proposal_is_wired_into_nothing_authoritative():
    """The ledger, the frozen model and the nightly step still read the frozen cleaning. Adoption is the owner's decision."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for f in ("scripts/exec_ledger.py", "src/sgt/fast/exec_model.py", "src/sgt/decision/intrabar.py", "scripts/fade_live.py"):
        assert "clean_trades_average_price_per_tape" not in (root / f).read_text(), f
    assert "from sgt.decision.intrabar import clean_trades" in (root / "scripts/exec_ledger.py").read_text()


def test_the_correction_is_the_average_price_code_only_g_and_t_stay_as_the_frozen_list_has_them():
    """Owner 2026-12-01: do not quietly broaden the correction. "G" (tape C, Bunched Sold Trade) and "T" (extended hours)
    are not in the frozen list; they were checked and left alone: both cleanings keep them, identically."""
    rows = [_row(1, 5.0, ("@", "G"), "C"), _row(2, 5.1, ("@", "T"), "C"), _row(3, 5.2, (" ", "T"), "A"), _row(4, 5.3, ("@",), "C")]
    assert pr.clean_trades_average_price_per_tape(rows).tolist() == clean_trades(rows).tolist()
    assert len(clean_trades(rows)) == 4
    assert "average-price" in pr.CLEANING and "G" not in pr.AVERAGE.values()
