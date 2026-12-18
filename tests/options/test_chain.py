"""Strict parsing of a Schwab option chain (sgt.options.chain): good shape, delayed refusal, non-standard counting,
and hostile bytes that must never raise."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from sgt.options import chain as ch

from options.fixtures import chainfix as cf

RX = cf.ms(datetime(2027, 1, 6, 20, 55, 1, tzinfo=timezone.utc))
FIX = Path(__file__).resolve().parent / "fixtures" / "spy_chain.json"


def _good_body():
    u = cf.underlying(quote_ms=RX)
    em = {"2027-01-15:9": {700.0: cf.option(700, "2027-01-15", bid=15.0, ask=15.4, quote_ms=RX),
                           705.0: cf.option(705, "2027-01-15", bid=12.0, ask=12.4, quote_ms=RX)}}
    return cf.body(u, em)


def test_parse_good_chain():
    chain, why = ch.parse_chain(_good_body(), "SPY")
    assert why == "" and chain is not None
    assert chain.underlying.bid == 719.95 and chain.underlying.ask == 720.05
    assert chain.underlying.mid == 720.0
    assert len(chain.options) == 2
    o = next(o for o in chain.options if o.strike == 705.0)
    assert o.expiration.isoformat() == "2027-01-15"
    assert o.standard("SPY") and o.multiplier == 100.0 and o.delta == 0.52
    assert chain.non_standard_count == 0


def test_parse_static_json_fixture():
    chain, why = ch.parse_chain(json.loads(FIX.read_text()), "SPY")
    assert why == "" and chain is not None
    assert {o.strike for o in chain.options if o.expiration.isoformat() == "2027-01-15"} == {700.0, 705.0, 710.0}


def test_delayed_chain_refused():
    chain, why = ch.parse_chain(cf.body(cf.underlying(quote_ms=RX), {"2027-01-15": {705.0: cf.option(705, "2027-01-15")}},
                                        is_delayed=True), "SPY")
    assert chain is None and "delayed" in why


def test_delayed_underlying_refused():
    chain, why = ch.parse_chain(cf.body(cf.underlying(quote_ms=RX, delayed=True),
                                        {"2027-01-15": {705.0: cf.option(705, "2027-01-15")}}), "SPY")
    assert chain is None and "delayed" in why


def test_status_failed_refused():
    chain, why = ch.parse_chain(cf.body(cf.underlying(), {"2027-01-15": {705.0: cf.option(705, "2027-01-15")}},
                                        status="FAILED"), "SPY")
    assert chain is None and "FAILED" in why


def test_non_standard_contracts_counted_and_excluded():
    exp = "2027-01-15"
    strikes = {
        700.0: cf.option(700, exp),                                   # standard
        701.0: cf.option(701, exp, mini=True),                        # mini
        702.0: cf.option(702, exp, multiplier=10.0),                  # odd multiplier
        703.0: cf.option(703, exp, root="SPYW"),                      # weekly/adjusted root
        704.0: cf.option(704, exp, exercise="E"),                     # European
        705.0: cf.option(705, exp, non_standard=True),                # flagged non-standard
        706.0: cf.option(706, exp, deliverable=50.0),                 # adjusted deliverable
    }
    chain, why = ch.parse_chain(cf.body(cf.underlying(), {exp: strikes}), "SPY")
    assert why == "" and chain is not None
    assert [o.strike for o in chain.options] == [700.0]
    assert chain.non_standard_count == 6


def test_hostile_bodies_never_raise():
    import math
    nan = float("nan")
    hostile = [
        None, [], "not a chain", 42,
        {"status": "SUCCESS"},                                        # no underlying
        {"underlying": {"bid": "x", "ask": 1.0}, "callExpDateMap": {}},
        cf.body({"bid": nan, "ask": 1.0}, {"2027-01-15": {700.0: cf.option(700, "2027-01-15")}}),
        cf.body(cf.underlying(), {"not-a-date": {700.0: cf.option(700, "2027-01-15")}}),
        {"underlying": cf.underlying(), "callExpDateMap": {f"2027-01-{d:02d}:1": {} for d in range(1, 45)}},  # >40 exp
        {"underlying": cf.underlying(), "callExpDateMap": {"2027-01-15:9": {str(float(s)): [cf.option(s, "2027-01-15")]
                                                                            for s in range(1, 420)}}},        # >400 strikes
    ]
    for b in hostile:
        chain, why = ch.parse_chain(b, "SPY")
        assert chain is None and isinstance(why, str) and why, b


def test_bad_option_records_dropped_not_fatal():
    exp = "2027-01-15"
    strikes = {
        700.0: [{"symbol": "SPY", "bid": "oops", "ask": 1.0, "multiplier": 100.0}],   # bad bid: dropped
        705.0: [cf.option(705, exp)],                                                  # good
        710.0: [{"not": "an option"}, 7, None],                                        # junk: dropped
    }
    chain, why = ch.parse_chain(cf.body(cf.underlying(), {exp: strikes}), "SPY")
    assert why == "" and chain is not None
    assert [o.strike for o in chain.options] == [705.0]


def test_negative_price_rejected_at_parse():
    exp = "2027-01-15"
    # a negative bid makes the record unparseable (bid is required and must be non-negative)
    strikes = {700.0: [cf.option(700, exp, bid=-1.0)]}
    chain, why = ch.parse_chain(cf.body(cf.underlying(), {exp: strikes}), "SPY")
    assert why == "" and chain is not None and chain.options == ()


def test_fetch_retries_once_then_reports(monkeypatch):
    from datetime import date

    calls = {"n": 0}
    sleeps: list[float] = []

    class Http:
        def get(self, path, *, headers=None, params=None):
            calls["n"] += 1
            return 500, None

    f = ch.fetch_chain(Http(), "tok", "SPY", date(2027, 1, 13), date(2027, 1, 27),
                       clock=lambda: datetime(2027, 1, 6, 20, 55, tzinfo=timezone.utc), sleep=sleeps.append)
    assert calls["n"] == 2 and sleeps == [1.0]
    assert f.chain is None and "status 500" in f.reason and "http" not in f.reason.lower()


def test_fetch_success_parses(monkeypatch):
    from datetime import date

    class Http:
        def get(self, path, *, headers=None, params=None):
            assert headers["Authorization"].startswith("Bearer ")
            assert params["contractType"] == "CALL" and params["symbol"] == "SPY"
            return 200, _good_body()

    f = ch.fetch_chain(Http(), "tok", "SPY", date(2027, 1, 13), date(2027, 1, 27),
                       clock=lambda: datetime(2027, 1, 6, 20, 55, 1, tzinfo=timezone.utc))
    assert f.chain is not None and len(f.chain.options) == 2
