"""Variant short-ssr-limit-v1: the frozen fade from a fill, on SYNTHETIC tapes only (the forward cohort is sealed)."""
import pandas as pd
import pytest

from sgt.fast import ssr_limit as sl

FILL_AT = pd.Timestamp("2026-11-24T15:00:10Z")
CLOSE = pd.Timestamp("2026-11-24T21:00:00Z")


def pr(after_s, px, size=200, conds=("@",), tape="C"):
    return sl.Print((FILL_AT + pd.Timedelta(seconds=after_s)).value, px, float(size), tape, tuple(conds), False)


def market(prints, highs=None, ask=None, close=CLOSE, quotes=True):
    """Bars: one per minute from 15:00 UTC with the given highs (default: the highest official print of that minute)."""
    start = FILL_AT.floor("min")
    n = int((close - start) / pd.Timedelta(minutes=1))
    hi = [0.0] * n
    for p in prints:
        i = int((p.ns - start.value) // 60_000_000_000)
        if 0 <= i < n and sl.official(p):
            hi[i] = max(hi[i], p.px)
    for i, v in (highs or {}).items():
        hi[i] = v
    bars = pd.DataFrame({"ts": [start + pd.Timedelta(minutes=i) for i in range(n)], "high": hi, "close": [2.0] * n})
    bars = bars[bars.high > 0].reset_index(drop=True)

    def quote(at):
        if not quotes:
            return None
        last = [p for p in prints if p.ns <= at.value]
        a = ask if ask is not None else (last[-1].px + 0.01 if last else 2.01)
        return {"bid": a - 0.02, "ask": a, "t": at.isoformat()}

    def window(a, z):
        return [p for p in prints if a.value <= p.ns < z.value]
    return sl.Market(quote, window, bars, close)


def test_no_stop_covers_at_the_offer_sixty_minutes_after_the_fill():
    m = market([pr(5, 2.00), pr(3600 + 0.5, 1.80), pr(3600 + 30, 1.81)])       # the offer stands a cent above the last print
    o = sl.outcome(m, 2.00, FILL_AT)
    assert o["status"] == "ok" and o["reason"] == "60 min" and o["exit_how"] == "quote" and o["triggered_by"] is None
    assert o["exit_at"] == FILL_AT + pd.Timedelta(minutes=60, seconds=1) and o["exit"] == pytest.approx(1.81)
    assert o["gross"] == pytest.approx((2.00 - 1.81) / 2.00) and o["stop_level"] == pytest.approx(2.40)


def test_the_stop_is_triggered_by_the_first_official_print_at_or_above_it_and_never_fills_better_than_the_level():
    m = market([pr(100, 2.39), pr(200, 2.40), pr(201.5, 2.38), pr(230, 2.38)], ask=2.39)
    o = sl.outcome(m, 2.00, FILL_AT)
    assert o["reason"] == "stop" and o["triggered_by"]["px"] == 2.40 and o["exit"] == pytest.approx(2.40)   # the offer was 2.39
    assert o["exit_at"] == FILL_AT + pd.Timedelta(seconds=201) and o["gross"] == pytest.approx(-0.20)
    worse = sl.outcome(market([pr(200, 2.40), pr(205, 2.70)], ask=2.75), 2.00, FILL_AT)
    assert worse["exit"] == pytest.approx(2.75) and worse["gross"] == pytest.approx(-0.375)                  # a gap is paid


@pytest.mark.parametrize("conds, tape", [(("B",), "A"), (("B",), "B"), (("@", "W"), "C"), (("@", "I"), "C"), (("@", "Z"), "C")])
def test_an_average_price_or_other_unofficial_print_cannot_trigger_the_stop(conds, tape):
    """Even inside a minute whose official bar reached the level: the later official print triggers, not this one."""
    m = market([pr(100, 2.90, conds=conds, tape=tape), pr(140, 2.41), pr(142, 2.41), pr(3700, 1.9)], ask=2.42)
    o = sl.outcome(m, 2.00, FILL_AT)
    assert o["reason"] == "stop" and o["triggered_by"]["at"] == FILL_AT + pd.Timedelta(seconds=140)
    alone = market([pr(100, 2.90, conds=conds, tape=tape), pr(3600 + 2, 1.90), pr(3600 + 9, 1.90)], highs={1: 2.90})
    assert sl.outcome(alone, 2.00, FILL_AT)["reason"] == "60 min"       # the bar said 2.90: still no official crossing


def test_a_bunched_trade_on_tape_c_is_official_and_does_trigger():
    o = sl.outcome(market([pr(100, 2.45, conds=("B",), tape="C"), pr(102, 2.45)], ask=2.46), 2.00, FILL_AT)
    assert o["reason"] == "stop" and o["triggered_by"]["conds"] == "B"


def test_a_print_at_the_instant_of_the_fill_does_not_trigger_the_stop():
    m = market([pr(0, 2.50), pr(3600 + 2, 1.9), pr(3600 + 5, 1.9)])
    assert sl.outcome(m, 2.00, FILL_AT)["reason"] == "60 min"


def test_near_the_close_the_exit_is_sixty_seconds_before_it():
    close = FILL_AT + pd.Timedelta(minutes=20)
    m = market([pr(5, 2.0), pr(19 * 60 + 2, 1.95), pr(19 * 60 + 20, 1.95)], close=close)
    o = sl.outcome(m, 2.00, FILL_AT)
    assert o["reason"] == "close" and o["exit_at"] == close - pd.Timedelta(seconds=59)
    late = sl.outcome(m, 2.00, close - pd.Timedelta(seconds=30))
    assert late == {"status": "unresolved", "why": "filled at or after the last exit time"}


def test_no_usable_quote_at_the_cover_takes_the_next_official_print_and_a_dead_tape_is_unresolved():
    m = market([pr(3600 + 3, 1.70, conds=("@", "I")), pr(3600 + 8, 1.75)], quotes=False)
    o = sl.outcome(m, 2.00, FILL_AT)
    assert o["exit"] == 1.75 and o["exit_how"] == "next print (no usable quote)"
    halted = sl.outcome(market([pr(5, 2.0), pr(3600 + 200, 1.6)]), 2.00, FILL_AT)        # nothing for a minute, then a print
    assert halted["exit"] == 1.6 and halted["exit_how"] == "next print (halt)"
    dead = sl.outcome(market([pr(5, 2.0)]), 2.00, FILL_AT)
    assert dead["status"] == "unresolved" and dead["why"] == "nothing traded after the cover order"


def test_a_failed_request_is_raised_not_swallowed():
    def broken(a, z):
        raise sl.NoData("prints")
    m = market([pr(5, 2.0)])
    with pytest.raises(sl.NoData):
        sl.outcome(sl.Market(m.quote, broken, m.bars, m.close), 2.00, FILL_AT)


def test_the_result_is_gross_the_locate_is_never_folded_in():
    o = sl.outcome(market([pr(3600 + 2, 2.0), pr(3600 + 9, 2.0)], ask=2.00), 2.00, FILL_AT)
    assert o["gross"] == 0.0 and "net" not in o and "locate" not in o
