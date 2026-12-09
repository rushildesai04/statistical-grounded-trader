"""The live estimate of a long priced from the offer is not charged the entry spread twice (owner 2026-12-09).

"Trace each live-P&L cost component. Offer-based entry already incorporates buying at the ask; do not deduct the same
modeled entry spread again. Preserve legitimate exit costs and fees. Implement a versioned correction with arithmetic
tests, keeping historical estimates and registered replay reproducible. Label replay headline dollars separately from
offer-priced live estimates."

The scenario is the base break of tests/fast/test_long_base.py: signal 10.60 at 10:13 ET (the first hour), offer 10.64,
stop 10.25, target 11.30. The model for a $5-20 stock in the first hour: half-spread 0.279% x 1.38 = 0.38502%."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from sgt.brokers.costs import GAPPER_COST_MODEL, GAPPER_OPEN_HOUR_MULT, GAPPER_REST_MULT
from sgt.fast import est_costs, long_book as lb
from sgt.ops import summary
from sgt.ops.store import OpsStore

from tests.fast import test_long_base as tb
from tests.fast.test_long_offer_entry import NOW, quote, run

HALF = 0.00279 * 1.38                                      # one side of the modeled spread, as a share of the entry
AT = datetime(2026, 11, 9, 15, 13, tzinfo=timezone.utc)    # 10:13 ET


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def test_the_model_is_two_halves_of_a_spread_plus_the_locate_fee_and_nothing_else():
    assert (GAPPER_COST_MODEL.half_spread_pct(10.64), GAPPER_OPEN_HOUR_MULT) == (0.00279, 1.38)
    p = est_costs.parts("long", "ABCD", AT, 10.64)
    assert p == {"entry": pytest.approx(HALF), "exit": pytest.approx(HALF), "locate": 0.0}
    assert est_costs.cost("long", "ABCD", AT, 10.64) == pytest.approx(2 * HALF) == pytest.approx(0.0077004)
    s = est_costs.parts("short", "ABCD", AT, 10.64)
    assert s["locate"] == est_costs.LOCATE and est_costs.cost("short", "ABCD", AT, 10.64) == pytest.approx(2 * HALF + 0.005)
    # after the first hour the same stock costs less: the time-of-day multiplier is part of both halves
    later = est_costs.parts("long", "ABCD", AT.replace(hour=17), 10.64)
    assert later["entry"] == later["exit"] == pytest.approx(0.00279 * GAPPER_REST_MULT)
    assert est_costs.parts("long", "ABCD", AT, 0) is None and est_costs.cost("long", "ABCD", AT, None, est_costs.OFFER_RULE) is None


def test_an_offer_priced_entry_is_charged_the_exit_half_only():
    rule = est_costs.OFFER_RULE
    assert rule.startswith("long-offer-cost-v1 ") and est_costs.entry_paid(rule) and est_costs.entry_paid("long-offer-cost-v1")
    assert not est_costs.entry_paid(None) and not est_costs.entry_paid("") and not est_costs.entry_paid("long-offer-cost-v2 x")
    assert est_costs.cost("long", "ABCD", AT, 10.64, rule) == pytest.approx(HALF) == pytest.approx(0.0038502)
    # bought at the offer 10.64, sold at the target 11.30: +6.2030% before the sale's cost, +5.8180% after it
    gross = 11.30 / 10.64 - 1
    assert est_costs.net("long", "ABCD", AT, 10.64, 11.30, rule) == pytest.approx(gross - HALF) == pytest.approx(0.0581799, abs=1e-6)
    # the same prices under the round trip (a row booked before the correction): the entry half is taken off as well
    assert est_costs.net("long", "ABCD", AT, 10.64, 11.30) == pytest.approx(gross - 2 * HALF)
    assert est_costs.net("long", "ABCD", AT, 10.64, 11.30) == pytest.approx(est_costs.net("long", "ABCD", AT, 10.64, 11.30, rule) - HALF)
    # a stop: -3.6654% on the price, -4.0504% after the sale's cost. The loss is never made smaller than the price move
    stopped = est_costs.net("long", "ABCD", AT, 10.64, 10.25, rule)
    assert stopped == pytest.approx(10.25 / 10.64 - 1 - HALF) and stopped < 10.25 / 10.64 - 1


def test_the_rule_is_written_on_the_row_at_the_booking_and_every_figure_reads_it_from_there(db):
    run(db, quote())
    (t,) = tb.trades(db)
    assert t["cost_rule"] == est_costs.OFFER_RULE and json.loads(t["priced"])["cost_rule"] == est_costs.OFFER_RULE
    assert json.loads(t["entry_ref"])["cost_rule"] == est_costs.OFFER_RULE
    sent = []
    lb.tick(db, tb.feed(tb.DAY), sent.append, now=tb.at(15, 5), venue_quote=lambda s: quote(), price_from_offer=True)
    (t,) = tb.trades(db)
    assert (t["status"], t["est_exit"]) == ("est_closed", pytest.approx(11.3))
    net = 11.3 / 10.64 - 1 - HALF
    usd = t["weight"] * lb.nav(db) * net
    assert f"${usd:,.0f}" in sent[0].replace("+", "") and f"{net:.1%}" in sent[0]          # the texted result
    # the text names tonight's figure for what it is, in the place of "Final figures come in tonight's report."
    assert lb.OFFER_FINAL in sent[0] and "Final figures come in tonight's report." not in sent[0]
    assert lb._day(db, t["session"]) == (1, pytest.approx(usd))                             # the card's day line
    day = summary.long_day(db, pd.Timestamp(t["session"]).date())
    assert day["usd"] == pytest.approx(usd, rel=1e-6) and day["trades"][0]["offer"] is True  # the midnight text
    assert "(live estimate priced at the offer)" in lb.today_line(db, t["session"])


def test_a_row_without_the_rule_keeps_the_round_trip_so_what_was_texted_can_be_recomputed(db):
    """The longs priced from the offer on 2026-12-09 before this correction (NUS, long 163) carry no rule: their
    estimate is the figure their texts showed. Nothing rewrites it; the settled replay replaces it as always."""
    run(db, quote())
    with db.tx() as c:
        c.execute("UPDATE long_trades SET cost_rule=NULL")                  # as booked by the version before this one
    sent = []
    lb.tick(db, tb.feed(tb.DAY), sent.append, now=tb.at(15, 5), venue_quote=lambda s: quote(), price_from_offer=True)
    (t,) = tb.trades(db)
    net = 11.3 / 10.64 - 1 - 2 * HALF
    assert lb._day(db, t["session"])[1] == pytest.approx(t["weight"] * lb.nav(db) * net)
    assert f"{net:.1%}" in sent[0] and lb.OFFER_FINAL in sent[0]            # still priced at the offer, and said so


def test_a_long_booked_at_its_signal_price_and_every_gate_keep_the_round_trip(db):
    tb.alert_row(db)
    lb.tick(db, tb.feed(tb.DAY), [].append, now=NOW)                      # no offer pricing: the replay of the loop
    (t,) = tb.trades(db)
    assert (t["cost_rule"], t["ref_entry"], t["est_entry"]) == (None, None, 10.6)
    # the cost cap and the no-win gate are rules about the SETUP at its signal price: they read the round trip
    s, tr = lb.pt.Setup, lb.pt.Trade
    cheap = tr("L8", "long", pd.Timestamp(AT), 4.0, pd.Timestamp(AT), 4.0, "", 0.0)       # $1-5, first hour: 1.25%
    assert est_costs.cost("long", "X", AT, 4.0) > lb.COST_CAP > est_costs.cost("long", "X", AT, 4.0, est_costs.OFFER_RULE)
    assert lb.costly("X", cheap) is True
    assert s is not None


def test_the_settled_replay_never_reads_the_rule(db, tmp_path):
    other = OpsStore(tmp_path / "other.db")
    run(db, quote())
    tb.alert_row(other)
    lb.tick(other, tb.feed(tb.DAY), [].append, now=NOW)
    for d in (db, other):
        lb.tick(d, tb.feed(tb.DAY), [].append, now=tb.at(15, 5), venue_quote=lambda s: quote(), price_from_offer=d is db)
        lb.settle(d, tb.sip({"ABCD": tb.DAY}), tb.cost, now=tb.NIGHT)
    (a,), (b,) = tb.trades(db), tb.trades(other)
    assert (a["cost_rule"], b["cost_rule"]) == (est_costs.OFFER_RULE, None)
    assert (a["entry"], a["exit"], a["net"]) == (b["entry"], b["exit"], b["net"]) and a["net"] is not None
    line = lb.today_line(db, a["session"])
    assert "(rule replay from the signal price; live estimate priced at the offer " in line
