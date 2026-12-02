"""Prospective contract selection (sgt.options.contracts): deterministic from what is known at the capture second."""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

import pytest

from sgt.options import contracts as oc

DAY = date(2026, 12, 2)


def rec(strike, exp, *, sym=None, kind="call", size="100", root="MSFT", und="MSFT", status="active", tradable=True, **kw):
    return {"symbol": sym or f"{root}{exp.replace('-', '')[2:]}{'C' if kind == 'call' else 'P'}{int(strike * 1000):08d}",
            "underlying_symbol": und, "root_symbol": root, "type": kind, "style": "american", "strike_price": str(strike),
            "expiration_date": exp, "size": size, "status": status, "tradable": tradable, **kw}


def chain(exps=("2026-12-04", "2026-12-09", "2026-12-11", "2026-12-18"), strikes=range(400, 521, 5)):
    return [oc.parse(rec(k, e)) for e in exps for k in strikes]


def test_the_rule_picks_the_nearest_expiration_seven_to_twenty_one_days_out_and_the_highest_strike_under_97_percent():
    got, why = oc.select(chain(), DAY, 475.20)                      # 97% of 475.20 = 460.94
    assert why == oc.SELECTED and (got.expiration, got.strike) == (date(2026, 12, 9), 460.0)
    assert oc.select(chain(), DAY, 474.22)[0].strike == 455.0       # 97% = 459.993: the 460 is one cent too high
    assert oc.select(chain(), DAY, 474.23)[0].strike == 460.0       # 97% = 460.003


def test_the_boundaries_of_the_expiration_window_are_inclusive_and_nothing_outside_it_is_chosen():
    assert oc.select(chain(exps=("2026-12-08",)), DAY, 475)[1] == oc.NO_EXPIRATION        # 6 days
    assert oc.select(chain(exps=("2026-12-09",)), DAY, 475)[0].expiration == date(2026, 12, 9)   # 7 days
    assert oc.select(chain(exps=("2026-12-23",)), DAY, 475)[0].expiration == date(2026, 12, 23)  # 21 days
    assert oc.select(chain(exps=("2026-12-24",)), DAY, 475)[1] == oc.NO_EXPIRATION        # 22 days
    assert oc.select([], DAY, 475) == (None, oc.NO_EXPIRATION)


def test_no_listed_strike_low_enough_is_not_replaced_by_the_next_one():
    assert oc.select(chain(strikes=range(470, 521, 5)), DAY, 475.20) == (None, oc.NO_STRIKE)


def test_puts_adjusted_and_inactive_contracts_are_never_selected():
    odd = [oc.parse(rec(460, "2026-12-09", kind="put")), oc.parse(rec(460, "2026-12-09", size="150")),
           oc.parse(rec(460, "2026-12-09", root="MSFT1")), oc.parse(rec(460, "2026-12-09", status="inactive")),
           oc.parse(rec(460, "2026-12-09", tradable=False))]
    assert all(c is not None and not c.standard for c in odd)
    assert oc.select(odd, DAY, 475.20) == (None, oc.NO_EXPIRATION)
    got, _ = oc.select(odd + chain(), DAY, 475.20)
    assert got.standard and got.strike == 460.0


def test_two_standard_contracts_at_the_same_strike_and_date_select_nothing():
    twice = chain() + [oc.parse(rec(460, "2026-12-09", sym="MSFT261209C00460001"))]
    assert oc.select(twice, DAY, 475.20) == (None, oc.AMBIGUOUS)


def test_the_selection_does_not_depend_on_the_order_of_the_list():
    base = chain()
    want = oc.select(base, DAY, 475.20)[0]
    rng = random.Random(7)
    for _ in range(20):
        mixed = base[:]
        rng.shuffle(mixed)
        assert oc.select(mixed, DAY, 475.20)[0] == want


@pytest.mark.parametrize("bad", [None, [], "x", {}, {"symbol": "A"}, rec(460, "2026-13-09"), rec("abc", "2026-12-09", sym="MSFTX"),
                                 rec(0, "2026-12-09"), rec(460, "2026-12-09", size="lots"),
                                 rec(460, "2026-12-09", sym="X" * 40)])
def test_a_malformed_contract_record_is_not_a_contract(bad):
    assert oc.parse(bad) is None


def test_a_record_is_read_strictly_and_open_interest_may_be_absent():
    c = oc.parse(rec(147, "2026-12-09", root="NVDA", und="NVDA", open_interest="9", open_interest_date="2026-11-30"))
    assert (c.strike, c.size, c.open_interest, c.open_interest_date, c.standard) == (147.0, 100, 9, "2026-11-30", True)
    assert oc.parse(rec(147, "2026-12-09", open_interest=None)).open_interest is None
    assert oc.parse({**rec(147, "2026-12-09"), "tradable": "true"}).tradable is False          # only a real True


def test_an_underlying_quote_is_usable_only_when_two_sided_tight_and_fresh():
    now = datetime(2026, 12, 2, 20, 55, 1, tzinfo=timezone.utc)
    fresh = now - timedelta(seconds=1)
    assert oc.usable_mid(475.20, 475.25, fresh, now) == (pytest.approx(475.225), None)
    assert oc.usable_mid(0, 475.25, fresh, now) == (None, "one-sided")
    assert oc.usable_mid(475.3, 475.2, fresh, now) == (None, "crossed")
    assert oc.usable_mid(675.16, 702.77, fresh, now) == (None, "wide")          # a 4% single-exchange quote (seen 12-02)
    assert oc.usable_mid(475.20, 475.25, now - timedelta(seconds=6), now) == (None, "stale")
    assert oc.usable_mid(475.20, 475.25, None, now) == (None, "no time")
    assert oc.usable_mid(None, "x", fresh, now) == (None, "missing")
    assert oc.usable_mid(100.0, 101.0, fresh, now)[0] == pytest.approx(100.5)   # 0.995%: inside the 1% bound
