"""Live paper longs are priced from the contemporaneous offer (owner 2026-12-09, ``long_quote.PRICE_RULE``).

"Price new live-paper long entries from the contemporaneous offer. Preserve the signal/reference price separately.
Record quote source, timestamp, age, and displayed size. Recalculate intended quantity and estimated risk/reward from
the available entry price using the existing risk budget. Do not assume the full order fills at the best offer when
size is insufficient. Missing, stale, or unusable quotes need an explicit unpriceable status. Do not substitute the
old candle close. Reject an entry already outside its valid stop/target conditions. Keep registered replay
calculations unchanged. Label the effective implementation version and preserve historical records. Do not add an
arbitrary new minimum risk/reward threshold."

The scenario is the base break of tests/fast/test_long_base.py: break candle 15:13 closes 10.60 (the signal price),
stop 10.25, target 11.30 (2R from the signal), seen five seconds after that candle closed."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from sgt.fast import long_book as lb, long_quote as lq
from sgt.fast import patterns as pt
from sgt.ops import alert_feed
from sgt.ops.store import OpsStore

from tests.fast import test_long_base as tb

NOW = tb.at(13, 5)                                         # five seconds after the break candle closed


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def quote(ask=10.64, size=300, bid=10.58, age=3.0, **over):
    q = {"bid": bid, "ask": ask, "bid_size": 200, "ask_size": size,
         "at": (pd.Timestamp(NOW) - pd.Timedelta(seconds=age)).isoformat()}
    q.update(over)
    return q


class Book:
    """A quote reader that counts its calls and how many longs existed when it was asked."""
    def __init__(self, db, answer):
        self.db, self.answer, self.calls = db, answer, []

    def __call__(self, symbol):
        self.calls.append(len(tb.trades(self.db)))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def run(db, answer, now=NOW, **kw):
    tb.alert_row(db)
    book, sent = (Book(db, answer) if answer is not None else None), []
    n = lb.tick(db, tb.feed(tb.DAY), sent.append, now=now, venue_quote=book, price_from_offer=True, **kw)
    return n, sent, book


def test_the_long_is_priced_from_the_offer_and_the_signal_price_is_kept_apart(db):
    n, sent, book = run(db, quote())
    (t,) = tb.trades(db)
    assert n == 1 and book.calls == [0]                    # read once, BEFORE the booking: it is the booking's price
    assert (t["status"], t["est_entry"], t["ref_entry"], t["stop"]) == ("open", 10.64, 10.6, 10.25)
    assert t["target"] == pytest.approx(11.3)              # the setup's own target: 2R from the SIGNAL price
    v = lb.nav(db)
    full = (lb.PROBE_USD / v) * lb.risk_weight(10.64, 10.25)          # the same risk budget, measured from the offer
    assert t["weight"] == pytest.approx(full) and full < (lb.PROBE_USD / v) * lb.risk_weight(10.6, 10.25)
    p = json.loads(t["priced"])
    assert (p["rule"], p["source"], p["px"], p["size"], p["age_s"], p["reference"]) == (
        lq.PRICE_RULE, lq.SOURCE, 10.64, 300.0, 3.0, 10.6)
    assert p["at"] == (pd.Timestamp(NOW) - pd.Timedelta(seconds=3)).isoformat() and p["partial"] is False
    assert p["intended_shares"] == p["priced_shares"] == round(full * v / 10.64, 2)
    assert (p["risk"], p["reward"]) == (round(0.39 / 10.64, 5), round((11.3 - 10.64) / 10.64, 5))
    assert p["rr"] == round(p["reward"] / p["risk"], 3) < pt.RR       # less than 2R, and still opened: no new floor
    ref = json.loads(t["entry_ref"])
    assert (ref["booked"], ref["priced"], ref["price_rule"], ref["priced_size"]) == (10.6, 10.64, lq.PRICE_RULE, 300.0)
    assert ref["age_s"] == 5.0 and ref["priced_age_s"] == 3.0          # the reference's age and the quote's, apart
    (text,) = sent
    assert "Priced at the offer we can see: $10.64, 300 shares shown, quote 3 s old (one exchange; not a fill)." in text
    assert "Signal price $10.60: the break candle's close." in text
    assert "stop $10.25 (3.7% below), target $11.30 (6.2% above)" in text
    assert "Reference price" not in text and "less room" not in text  # 0.4% above the signal: no warning
    (line,) = [d for d in _decisions(db) if d["state_to"] == "open"]
    assert json.loads(line["facts"])["priced"]["px"] == 10.64 and "long-offer-entry-v1" in line["config"]


def _decisions(db):
    with db.read() as c:
        return [dict(r) for r in c.execute("SELECT * FROM decisions WHERE book='long' ORDER BY id")]


def test_shares_beyond_the_displayed_size_are_not_priced(db):
    n, sent, _ = run(db, quote(size=10))
    (t,) = tb.trades(db)
    p, v = json.loads(t["priced"]), lb.nav(db)
    assert n == 1 and p["partial"] is True and p["priced_shares"] == 10.0 and p["intended_shares"] > 30
    assert t["weight"] == pytest.approx(10 * 10.64 / v)    # the paper long IS the ten shares shown, nothing more
    assert p["weight_before_size"] == pytest.approx((lb.PROBE_USD / v) * lb.risk_weight(10.64, 10.25))
    assert f"The offer showed 10 shares; the size rule wanted {p['intended_shares']:,.0f}. Only the shares shown are priced." in sent[0]
    assert "about $106" in sent[0]


def test_an_offer_far_above_the_signal_is_said_and_no_minimum_reward_to_risk_is_applied(db):
    n, sent, _ = run(db, quote(ask=11.29, bid=11.2))       # one cent under the target
    (t,) = tb.trades(db)
    p = json.loads(t["priced"])
    assert n == 1 and t["est_entry"] == 11.29 and p["rr"] < 0.02
    assert "The offer was 6.5% above the signal price, so there is less room to the target." in sent[0]


@pytest.mark.parametrize("answer, why", [
    (None, "no quote reader"),
    (RuntimeError("boom"), "quote read failed (RuntimeError)"),
    ({"why": "the quote request failed (HTTP 500)"}, "the quote request failed (HTTP 500)"),
    ("not a dict", "no quote to read"),
    (quote(ask=None), "the exchange shows no offer"),
    (quote(ask=float("nan")), "the exchange shows no offer"),
    (quote(size=0), "the offer shows no shares"),
    (quote(size=None), "the offer shows no shares"),
    (quote(bid=10.7), "crossed quote (bid above the offer)"),
    (quote(age=61), "the quote was 61 s old (interim limit 60 s)"),
    (quote(age=75), "the quote was 75 s old (interim limit 60 s)"),      # inside the 90 s it replaced: refused now
    (quote(age=-30), "the quote's time is 30 s after the booking (clock disagreement)"),
    (quote(at="yesterday-ish"), "the quote carries no time"),
    (quote(at="2026-11-09T15:14:02"), "the quote carries no time"),
])
def test_no_usable_offer_is_recorded_unpriceable_never_the_candle_close_and_never_retried(db, answer, why):
    n, sent, book = run(db, answer)
    (t,) = tb.trades(db)
    assert n == 0 and sent == [] and t["status"] == lb.OVER
    w = lb.not_opened(t["not_opened"])
    assert (w["class"], w["cause"], w["version"]) == (lb.UNPRICEABLE, f"no usable offer at the booking: {why}", "long-offer-entry-v1")
    assert t["reason"] == w["cause"] and t["ref_entry"] is None and json.loads(t["priced"])["class"] == lb.UNPRICEABLE
    assert alert_feed.NOT_OPENED[-1] == lb.UNPRICEABLE
    # decided once: a good quote a moment later opens nothing, and the reader is not asked again
    good = Book(db, quote())
    assert lb.tick(db, tb.feed(tb.DAY), sent.append, now=tb.at(13, 15), venue_quote=good, price_from_offer=True) == 0
    assert good.calls == [] and sent == [] and [r["status"] for r in tb.trades(db)] == [lb.OVER]
    assert f"{lb.UNPRICEABLE} 1: ABCD" in lb.over_line(db, "2026-11-09")
    assert f"1 {lb.UNPRICEABLE}" in lb.over_check_line(db)


@pytest.mark.parametrize("ask, bid, cls, cause", [
    (10.25, 10.2, lb.INVALIDATED, "the offer at the booking ($10.25) was at or under the stop ($10.25)"),
    (10.1, 10.0, lb.INVALIDATED, "the offer at the booking ($10.10) was at or under the stop ($10.25)"),
    (11.3, 11.2, lb.EXPIRED, "the offer at the booking ($11.30) was at or above the target ($11.30)"),
    (12.0, 11.9, lb.EXPIRED, "the offer at the booking ($12.00) was at or above the target ($11.30)"),
])
def test_an_offer_already_outside_the_stop_or_the_target_is_rejected(db, ask, bid, cls, cause):
    n, sent, _ = run(db, quote(ask=ask, bid=bid))
    (t,) = tb.trades(db)
    w = lb.not_opened(t["not_opened"])
    assert n == 0 and sent == [] and (t["status"], w["class"], w["cause"]) == (lb.OVER, cls, cause)
    assert json.loads(t["priced"])["px"] == ask and t["est_entry"] == 10.6      # the record keeps the offer it saw


def test_the_exit_rules_keep_their_levels_and_the_estimate_is_measured_from_the_priced_entry(db):
    run(db, quote())
    sent = []
    lb.tick(db, tb.feed(tb.DAY), sent.append, now=tb.at(15, 5), venue_quote=Book(db, quote()), price_from_offer=True)
    (t,) = tb.trades(db)                                   # the 15:15 candle ran through the target
    assert (t["status"], t["reason"], t["est_exit"]) == ("est_closed", "target", pytest.approx(11.3))
    assert t["est_entry"] == 10.64 and "$10.64" in sent[0]


def test_the_red_candle_rule_compares_with_the_signal_price_not_the_priced_entry():
    """A trigger setup (rules A2): its fill candle closed at 10.60, above the 10.55 signal and under the 10.64 the
    paper long was priced at. The rule says "closed under the entry" of the setup: not red."""
    f = tb.bars([(10.5, 10.7, 10.45, 10.6, 300), (10.6, 10.65, 10.55, 10.62, 100)])
    row = {"kind": "L5v2", "rules": lb.RULES, "trigger": 10.55, "stop": 10.2, "target": 11.25, "est_entry": 10.64}
    t = lb._exit(f, {**row, "ref_entry": 10.55}, tb.T1)
    assert t.reason == "time" and t.entry == 10.64 and t.gross == pytest.approx(10.62 / 10.64 - 1)
    assert lb._red_pending(f, {**row, "ref_entry": 10.55}, tb.T1) is False
    old = {**row, "est_entry": 10.64, "ref_entry": None}   # a row from before this version: one number, as it was
    assert lb._exit(f, old, tb.T1).reason == "red" and lb._red_pending(f, old, tb.T1) is True


def test_without_the_flag_the_tick_loop_books_at_the_signal_price_as_before_and_the_settled_replay_is_the_same(db, tmp_path):
    """Replays of the tick loop (scripts/long_bot_replay.py) and every row made before this version are untouched, and
    the nightly settle (the registered replay on official candles) gives one result whichever way the live paper
    long was priced."""
    tb.alert_row(db)
    sent = []
    assert lb.tick(db, tb.feed(tb.DAY), sent.append, now=NOW, venue_quote=Book(db, quote())) == 1
    (old,) = tb.trades(db)
    assert (old["est_entry"], old["priced"], old["ref_entry"]) == (10.6, None, None) and "Reference price $10.60" in sent[0]
    other = OpsStore(tmp_path / "priced.db")
    run(other, quote())
    for d in (db, other):
        lb.tick(d, tb.feed(tb.DAY), [].append, now=tb.at(15, 5))
        lb.settle(d, tb.sip({"ABCD": tb.DAY}), tb.cost, now=tb.NIGHT)
    (a,), (b,) = tb.trades(db), tb.trades(other)
    assert (a["status"], b["status"]) == ("settled", "settled")
    assert (a["entry"], a["exit"], a["net"], a["exit_reason"]) == (b["entry"], b["exit"], b["net"], b["exit_reason"])
    assert b["est_entry"] == 10.64 and b["entry"] != 10.64            # the estimate and the replay stay two records


def test_the_quote_is_aged_at_its_read_not_at_the_start_of_the_pass(db, monkeypatch):
    """A live pass reads its clock once, then spends seconds on bar requests before it reaches a booking. A quote
    stamped inside that time is fresh at the read; measured against the pass's start it would look like a quote from
    the future and the long would be refused as unpriceable."""
    clock = iter([NOW])
    late = (pd.Timestamp(NOW) + pd.Timedelta(seconds=20)).to_pydatetime()
    monkeypatch.setattr(lb, "utcnow", lambda: next(clock, late))        # the pass began at NOW; every later read: +20 s
    tb.alert_row(db)
    stamp = (pd.Timestamp(NOW) + pd.Timedelta(seconds=18)).isoformat()   # the exchange stamped it 18 s into the pass
    n = lb.tick(db, tb.feed(tb.DAY), [].append, venue_quote=lambda s: quote(at=stamp), price_from_offer=True)
    (t,) = tb.trades(db)
    p = json.loads(t["priced"])
    assert n == 1 and (t["status"], t["est_entry"]) == ("open", 10.64)
    assert (p["age_s"], p["at"]) == (2.0, stamp) and pd.Timestamp(p["booked_at"]) == pd.Timestamp(late)


def test_the_offer_is_usable_only_by_the_named_criteria():
    ok = lq.offer(lambda s: quote(), "ABCD", NOW)
    assert ok == {"px": 10.64, "size": 300.0, "at": quote()["at"], "age_s": 3.0, "bid": 10.58, "bid_size": 200.0,
                  "source": lq.SOURCE}
    assert lq.offer(lambda s: quote(age=60), "ABCD", NOW)["px"] == 10.64          # at the bound: usable
    assert lq.offer(lambda s: quote(age=-4), "ABCD", NOW)["age_s"] == 0.0          # inside the clock slack
    assert lq.offer(lambda s: quote(bid=None), "ABCD", NOW)["px"] == 10.64         # no bid is not a crossed quote
    stale = lq.offer(lambda s: quote(age=400), "ABCD", NOW)
    assert "px" not in stale and (stale["ask"], stale["age_s"]) == (10.64, 400.0)  # what was read stays on the record
    # owner 2026-12-09 (decision D1): 60 s, interim; the rule label of the pricing is unchanged
    assert (lq.MAX_AGE_S, lq.PRICE_RULE.split()[0]) == (60.0, "long-offer-entry-v1")


def test_every_pricing_record_says_which_quote_age_limit_was_in_force(db):
    """Owner 2026-12-09 (decision D1): the limit changed from 90 s to 60 s without a new rule label, so the record
    itself carries the limit, on a priced long and on a refused one alike."""
    run(db, quote(age=75))
    (t,) = tb.trades(db)
    p = json.loads(t["priced"])
    assert (p["age_limit_s"], p["class"], p["age_s"]) == (60.0, lb.UNPRICEABLE, 75.0) and t["status"] != "open"


def test_a_priced_long_records_the_limit_too(db):
    run(db, quote(age=59))
    (t,) = tb.trades(db)
    assert json.loads(t["priced"])["age_limit_s"] == 60.0 and t["status"] == "open"


def test_once_asks_the_reader_one_time_per_symbol():
    calls = []

    def read(symbol):
        calls.append(symbol)
        return quote()
    book = lq.once(read)
    assert book("A") == book("A") == quote() and book("B") and calls == ["A", "B"] and lq.once(None) is None

    def bad(symbol):
        raise ValueError("x")
    assert lq.once(bad)("A") == {"why": "quote read failed (ValueError)"}


def test_the_site_says_why_an_unpriceable_long_was_not_opened(db):
    run(db, quote(size=0))
    (t,) = tb.trades(db)
    assert alert_feed.long_words(t["status"], t["net"], t["not_opened"]).startswith(
        "long not opened (unpriceable): no usable offer at the booking: the offer shows no shares")


def test_the_nightly_count_names_what_the_offer_check_recorded_so_the_funnel_keeps_every_setup(db):
    """Owner 2026-12-09: "An event that never opened may legitimately be outside a taken-trade cohort; it must still
    remain in the opportunity funnel." A setup the offer check did not open is counted apart from one that was
    already over when found, every night."""
    run(db, quote(ask=11.40, bid=11.30))                    # the offer is already above the target
    (t,) = tb.trades(db)
    assert t["status"] == lb.OVER and json.loads(t["not_opened"])["version"] == "long-offer-entry-v1"
    line = lb.over_check_line(db)
    assert "0 opened, 1 recorded only (1 expired, 0 invalidated, 0 insufficient data, 0 unpriceable)" in line
    assert ("Of the recorded, 1 by the offer check (long-offer-entry-v1): 0 with no usable offer, 1 with the offer "
            "already at or beyond the stop or the target. Each stays in this count and is replayed nightly; the "
            "registered sample is made of trades that were opened") in line
    assert lb.candidates(db, NOW) == []                      # decided once: the alert is not offered to the book again
