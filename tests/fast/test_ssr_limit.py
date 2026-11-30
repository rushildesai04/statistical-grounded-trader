"""Variant short-ssr-limit-v1: the fill mechanics as registered (prereg_short_price_test_limit_2026-11-22 + Amendment 1).
Mechanics only: no test here computes an entry-to-exit result."""
import pandas as pd
import pytest

from sgt.decision.intrabar import EXCLUDED_CONDITIONS
from sgt.fast import ssr_limit as sl

T0 = pd.Timestamp("2026-11-24T15:00:00Z")           # the decision
SUB = T0 + sl.LATENCY                               # the order is live


def q(bid=2.00, ask=2.05, ask_size=300, age_s=2.0):
    return {"bid": bid, "ask": ask, "bid_size": 500, "ask_size": ask_size, "t": (SUB - pd.Timedelta(seconds=age_s)).isoformat()}


def row(after_s, px, size=100, conds=("@",), tape="C", **more):
    return {"t": (SUB + pd.Timedelta(seconds=after_s)).isoformat(), "p": px, "s": size, "c": list(conds), "z": tape, **more}


def run(rows, quote=None, shares=200.0, latency=sl.LATENCY):
    return sl.mechanics(q() if quote is None else quote, rows, T0, shares, latency)


# --- the order -------------------------------------------------------------------------------------------------------

def test_the_limit_is_the_standing_offer_and_the_quote_age_is_recorded():
    m = run([])
    assert m["order"] and m["limit"] == 2.05 and m["quote_age_s"] == 2.0 and m["ask_size"] == 300 and m["tick"] == 0.01
    assert m["submitted_at"] == SUB and m["variant"] == "short-ssr-limit-v1" and m["latency_s"] == 1.0
    assert m["prints_version"] == "print-eligibility-v1 2026-11-30"


@pytest.mark.parametrize("quote, why", [
    (None, "no quote"),
    ({"bid": 0, "ask": 2.05, "t": SUB.isoformat()}, "no quote (a side is zero)"),
    ({"bid": 2.0, "ask": 0, "t": SUB.isoformat()}, "no quote (a side is zero)"),
    ({"bid": 2.05, "ask": 2.05, "t": SUB.isoformat()}, "no quote (offer at or under the bid)"),
    ({"bid": 2.06, "ask": 2.05, "t": SUB.isoformat()}, "no quote (offer at or under the bid)"),
])
def test_no_usable_quote_is_no_order_and_counts_as_not_filled(quote, why):
    m = sl.mechanics(quote, [row(5, 9.99, 5000)], T0, 200.0)
    assert m["order"] is False and m["why"] == why
    assert m["as_written"]["fill"] == "none" and m["as_specified"] == {"fill": "none", "fraction": 0.0}
    assert m["sensitivity_at_or_above"] == {"fill": "none"}


def test_the_tick_check_is_a_cent_from_one_dollar_and_a_hundredth_of_a_cent_under_it():
    assert sl.submit({"bid": 2.0, "ask": 2.005, "t": SUB.isoformat()}, SUB)["why"].startswith("tick check")
    assert sl.submit({"bid": 2.0, "ask": 2.01, "t": SUB.isoformat()}, SUB)["order"]
    under = sl.submit({"bid": 0.5, "ask": 0.5001, "t": SUB.isoformat()}, SUB)
    assert under["order"] and under["tick"] == 0.0001
    assert sl.submit({"bid": 0.9999, "ask": 1.0, "t": SUB.isoformat()}, SUB)["why"].startswith("tick check")   # $1.00 ticks in cents


def test_fills_refuses_an_order_that_fails_the_tick_check():
    with pytest.raises(AssertionError):
        sl.fills({"order": True, "limit": 2.005, "bid": 2.0, "submitted_at": SUB}, [], 100.0)


# --- AS WRITTEN ------------------------------------------------------------------------------------------------------

def test_as_written_a_touch_is_not_a_fill_and_a_trade_through_fills_in_full_at_its_time():
    assert run([row(5, 2.05, 5000)])["as_written"]["fill"] == "none"
    m = run([row(5, 2.05, 5000), row(7, 2.06, 10), row(9, 2.10, 100)])
    assert m["as_written"]["fill"] == "full" and m["as_written"]["at"] == SUB + pd.Timedelta(seconds=7)   # an odd lot is official
    assert m["as_written"]["by"] == {"px": 2.06, "size": 10.0, "conds": "@"}


def test_as_written_ends_at_sixty_seconds_and_ignores_the_instant_of_submission():
    assert run([row(0, 2.10, 500)])["as_written"]["fill"] == "none"            # stamped at the submission: not ours
    assert run([row(60, 2.10, 500)])["as_written"]["fill"] == "full"
    assert run([row(60.5, 2.10, 500)])["as_written"]["fill"] == "none"


@pytest.mark.parametrize("cond", sorted(EXCLUDED_CONDITIONS))
def test_as_written_reads_official_trades_as_the_official_record_does(cond):
    assert run([row(5, 2.10, 500, conds=("@", cond))])["as_written"]["fill"] == "none"


# --- AS SPECIFIED ----------------------------------------------------------------------------------------------------

def test_as_specified_full_fill_needs_the_volume_through_the_limit_to_reach_the_order():
    m = run([row(5, 2.06, 100), row(8, 2.05, 9000), row(11, 2.07, 100), row(20, 2.08, 300)], shares=200.0)
    s = m["as_specified"]
    assert s["fill"] == "full" and s["fraction"] == 1.0 and s["volume_through"] == 500.0
    assert s["at"] == SUB + pd.Timedelta(seconds=11)                           # the print that completes the order


def test_as_specified_partial_fill_is_the_fraction_and_the_rest_is_cancelled():
    s = run([row(5, 2.06, 100), row(30, 2.07, 100)], shares=800.0)["as_specified"]
    assert s["fill"] == "partial" and s["fraction"] == 0.25 and s["at"] == SUB + pd.Timedelta(seconds=30)


def test_as_specified_a_trade_at_the_limit_is_never_ours():
    s = run([row(5, 2.05, 50_000)])["as_specified"]
    assert s["fill"] == "none" and s["fraction"] == 0.0 and s["volume_through"] == 0.0 and s["at"] is None


def test_as_specified_a_print_while_the_cancel_is_in_flight_still_fills():
    m = run([row(60.9, 2.10, 500)])
    assert m["as_specified"]["fill"] == "full" and m["as_written"]["fill"] == "none"
    assert run([row(61.0, 2.10, 500)])["as_specified"]["fill"] == "full"
    assert run([row(61.001, 2.10, 500)])["as_specified"]["fill"] == "none"


@pytest.mark.parametrize("conds, tape, why", [
    (("@", "I"), "C", "odd lot"), (("@", "W"), "C", "average price"), (("B",), "A", "average price"),
    (("B",), "B", "average price"), (("B",), "", "tape unknown: the code's meaning depends on the tape"),
    (("@", "4"), "C", "derivatively priced"), (("@", "Z"), "C", "out of sequence"), (("@", "G"), "C", "out of sequence"),
    (("@", "L"), "C", "late report"), (("@", "T"), "C", "extended hours"),
    (("@", "U"), "C", "extended hours, out of sequence"), (("C",), "A", "not regular-way settlement"),
    (("@", "N"), "C", "not regular-way settlement"), (("@", "R"), "C", "not regular-way settlement"),
    (("@", "7"), "C", "contingent"), (("@", "P"), "C", "prior reference price"), (("@", "5"), "C", "auction print"),
    (("@", "X"), "C", "cross or periodic auction"), (("@", "J"), "C", "code not in the tape's table"),
])
def test_as_specified_ignores_the_prints_amendment_one_lists(conds, tape, why):
    m = run([row(5, 2.10, 500, conds=conds, tape=tape)])
    assert m["as_specified"]["fill"] == "none" and m["dropped"] == {why: 1}


def test_the_letter_b_is_an_ordinary_bunched_trade_on_tape_c_and_an_average_price_on_tapes_a_and_b():
    assert run([row(5, 2.10, 500, conds=("B",), tape="C")])["as_specified"]["fill"] == "full"
    assert run([row(5, 2.10, 500, conds=("B",), tape="C")])["as_written"]["fill"] == "full"
    for tape in ("A", "B", ""):                      # an average-price print creates no fill under either model
        m = run([row(5, 2.10, 500, conds=("B",), tape=tape)])
        assert m["as_written"]["fill"] == "none" and m["as_specified"]["fill"] == "none", tape


def test_as_specified_ignores_a_small_print_and_a_corrected_one():
    m = run([row(5, 2.10, 99), row(6, 2.10, 500, u="corrected")])
    assert m["as_specified"]["fill"] == "none" and m["dropped"] == {"corrected": 1, "odd lot": 1}


def test_as_specified_refuses_every_print_the_official_record_refuses():
    for tape in ("A", "B", "C", ""):
        for c in EXCLUDED_CONDITIONS:
            assert sl.ineligible(sl.Print(1, 2.1, 500.0, tape, ("@", c), False)) is not None, (tape, c)


def test_volume_less_than_a_tick_above_the_limit_is_counted_and_reported_apart():
    s = run([row(5, 2.0501, 300), row(6, 2.06, 100)], shares=400.0)["as_specified"]
    assert s["fill"] == "full" and s["volume_through"] == 400.0 and s["under_tick"] == 300.0


# --- the run as a whole ----------------------------------------------------------------------------------------------

def test_a_second_pass_over_the_same_quotes_and_prints_gives_identical_fills():
    rows = [row(5, 2.06, 100), row(5, 2.07, 100, conds=("@", "I")), row(40, 2.09, 700), {"t": "garbage", "p": 1, "s": 1}]
    first, second = run(rows), run(list(reversed(rows)))
    assert first == second and first["unreadable_rows"] == 1 and first["as_specified"]["fill"] == "full"


def test_prints_are_read_in_time_order_whatever_order_they_arrive_in():
    rows = [row(40, 2.09, 700), row(5, 2.06, 100)]
    assert run(rows, shares=100.0)["as_specified"]["at"] == SUB + pd.Timedelta(seconds=5)
    assert run(rows)["as_written"]["at"] == SUB + pd.Timedelta(seconds=5)


def test_the_stress_latency_moves_the_submission_and_is_labelled():
    m = run([row(2, 2.10, 500)], latency=sl.STRESS_LATENCY)        # 2 s after the 1 s submission = before the 5 s one
    assert m["latency_s"] == 5.0 and m["submitted_at"] == T0 + pd.Timedelta(seconds=5) and m["as_written"]["fill"] == "none"


@pytest.mark.parametrize("bad", [{"p": 2.1, "s": 100}, {"t": "x", "p": 2.1, "s": 100}, {"t": SUB.isoformat(), "p": -1, "s": 100},
                                 {"t": SUB.isoformat(), "p": True, "s": 100}, {"t": SUB.isoformat(), "p": 2.1, "s": 0}, "junk", None])
def test_an_unreadable_row_is_counted_never_guessed(bad):
    prints, n = sl.parse_prints([bad])
    assert prints == [] and n == 1


def test_zero_shares_is_never_a_fill():
    assert run([row(5, 2.10, 500)], shares=0.0)["as_specified"] == {"fill": "none", "fraction": 0.0, "at": None,
                                                                     "volume_through": 500.0, "under_tick": 0.0}


def test_the_order_can_be_sized_in_dollars_at_the_limit_and_only_one_way():
    m = sl.mechanics(q(), [row(5, 2.06, 100)], T0, usd=410.0)
    assert m["shares"] == pytest.approx(200.0) and m["as_specified"]["fraction"] == pytest.approx(0.5)
    for kw in ({}, {"shares": 1.0, "usd": 1.0}):
        with pytest.raises(ValueError):
            sl.mechanics(q(), [], T0, **kw)


# --- fill accounting (owner 2026-11-30) ------------------------------------------------------------------------------

def test_a_print_delivered_twice_is_counted_once():
    a = row(5, 2.06, 100, i=77, x="V")
    twice = run([a, dict(a), row(6, 2.06, 100, i=78, x="V")], shares=300.0)["as_specified"]
    assert twice["volume_through"] == 200.0 and twice["fill"] == "partial"
    no_id = run([row(5, 2.06, 100), row(5, 2.06, 100)], shares=200.0)["as_specified"]      # two prints, no ids: two prints
    assert no_id["volume_through"] == 200.0 and no_id["fill"] == "full"


def test_only_volume_strictly_above_the_limit_counts_and_never_more_than_the_order():
    s = run([row(5, 2.05, 9_000), row(6, 2.04, 9_000), row(7, 2.06, 100), row(8, 2.20, 50_000)], shares=250.0)["as_specified"]
    assert s["volume_through"] == 50_100.0 and s["fraction"] == 1.0 and s["at"] == SUB + pd.Timedelta(seconds=8)


def test_volume_before_the_submission_and_after_the_cancel_takes_effect_is_never_ours():
    s = run([row(-0.5, 2.10, 5_000), row(0, 2.10, 5_000), row(61.5, 2.10, 5_000), row(30, 2.06, 100)], shares=400.0)["as_specified"]
    assert s["volume_through"] == 100.0 and s["fill"] == "partial" and s["fraction"] == 0.25


def test_the_displayed_offer_is_ahead_of_us_and_is_recorded_not_used_as_our_fill():
    m = run([], quote=q(ask_size=50_000))
    assert m["ask_size"] == 50_000 and m["as_specified"]["fill"] == "none" and m["as_written"]["fill"] == "none"


def test_the_two_models_can_disagree_and_both_are_kept():
    m = run([row(5, 2.06, 10)], shares=100.0)                 # an odd lot through the limit
    assert m["as_written"]["fill"] == "full" and m["as_specified"]["fill"] == "none" and m["dropped"] == {"odd lot": 1}


def test_the_labelled_sensitivity_fills_at_a_trade_at_the_limit_and_never_changes_the_two_models():
    m = run([row(5, 2.05, 100), row(9, 2.06, 500)], shares=100.0)
    assert m["sensitivity_at_or_above"] == {"fill": "full", "at": SUB + pd.Timedelta(seconds=5)}
    assert m["as_written"]["at"] == SUB + pd.Timedelta(seconds=9) and m["as_specified"]["at"] == SUB + pd.Timedelta(seconds=9)
    assert run([row(5, 2.04, 100)])["sensitivity_at_or_above"]["fill"] == "none"
    assert run([row(5, 2.05, 100, conds=("B",), tape="A")])["sensitivity_at_or_above"]["fill"] == "none"   # average price


def test_correction_status_is_unavailable_unless_the_source_marks_corrections():
    plain = run([row(5, 2.06, 500)])
    assert plain["corrections"] == sl.CORRECTIONS_UNAVAILABLE and "not verified clean" in plain["corrections"]
    marked = run([row(5, 2.06, 500), row(6, 2.07, 500, u="canceled")])
    assert marked["corrections"] == sl.CORRECTIONS_MARKED and marked["dropped"] == {"corrected": 1}


def test_the_round_lot_rule_is_named_a_modeling_restriction():
    assert "registered modeling restriction" in sl.ROUND_LOT_NOTE and "not a statement that odd lots cannot execute" in sl.ROUND_LOT_NOTE
