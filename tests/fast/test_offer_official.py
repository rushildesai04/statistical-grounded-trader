"""The full market's quote at a long's booking, read after the session (``sgt.fast.offer_official``, 2026-12-10).

BNAI 2026-12-09: the one exchange the live book reads showed 14.24 x 19.04 at the booking and the setup was recorded,
not opened ("the offer was at or above the target"); the consolidated quote at the same instant was 16.60 x 16.66,
inside the setup. The nightly pass writes that quote beside the pricing record. It is a measurement: nothing else on
the row may move, it is written once, and a quote that is not sane or not current is never used."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from sgt.fast import long_book as lb, long_quote as lq, offer_official as oo
from sgt.ops.store import OpsStore

from tests.fast import test_long_offer_entry as tl

BOOKED = datetime(2026, 12, 9, 15, 51, 3, 20869, tzinfo=timezone.utc)        # 10:51:03 ET
NIGHT = datetime(2026, 12, 10, 1, 40, tzinfo=timezone.utc)                   # the 20:40 ET settle


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def q(seconds_before, bid, ask, bid_size=300.0, ask_size=200.0, at=BOOKED):
    return SimpleNamespace(ts=at - timedelta(seconds=seconds_before), bid=bid, ask=ask, bid_size=bid_size,
                           ask_size=ask_size)


def bnai(db, symbol="BNAI", booked=BOOKED, stop=16.22, target=18.17, priced=None, session="2026-12-09", n=[0]):
    n[0] += 1                                               # one long row per alert row (``long_trades.fade_id``)
    priced = priced if priced is not None else json.dumps(
        {"rule": lq.PRICE_RULE, "reference": 16.87, "booked_at": booked.isoformat(), "px": 19.04, "size": 100.0,
         "bid": 14.24, "class": lb.EXPIRED, "cause": "the offer at the booking ($19.04) was at or above the target"})
    why = json.dumps({"version": lq.PRICE_RULE.split()[0], "class": lb.EXPIRED, "cause": "offer above the target"})
    with db.tx() as c:
        return c.execute("INSERT INTO long_trades(fade_id, symbol, session, status, stop, target, est_entry, net, priced, "
                         "not_opened, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (n[0], symbol, session, lb.OVER, stop, target, 16.87, -0.0315, priced, why,
                          booked.isoformat())).lastrowid


def row(db, rid):
    with db.read() as c:
        return dict(c.execute("SELECT * FROM long_trades WHERE id=?", (rid,)).fetchone())


def test_the_quote_standing_at_the_booking_is_the_last_one_before_it_and_never_a_later_or_an_old_one():
    quotes = [q(75, 16.0, 16.1), q(30, 16.5, 16.7), q(1.65, 16.60, 16.66), q(-0.5, 17.0, 17.2)]
    got = oo.standing(quotes, BOOKED)
    assert (got["bid"], got["ask"], got["bid_size"], got["ask_size"]) == (16.60, 16.66, 300.0, 200.0)
    assert got["at"] == BOOKED - timedelta(seconds=1.65)
    assert oo.standing([q(75, 16.0, 16.1), q(-0.5, 17.0, 17.2)], BOOKED) is None       # older than 60 s, or after it
    assert oo.standing([q(0, 16.6, 16.66)], BOOKED)["ask"] == 16.66                    # stamped at the booking instant


def test_a_row_that_is_not_a_sane_quote_is_never_the_standing_quote():
    bad = [SimpleNamespace(ts=datetime(2026, 12, 9, 15, 51, 2), bid=16.6, ask=16.66, bid_size=1, ask_size=1),   # no zone
           q(2, 17.0, 16.9),                                                           # bid above its offer
           q(2, 16.6, 0.0), q(2, 16.6, float("nan")), q(2, 16.6, "x"),                 # no usable offer
           SimpleNamespace(ts="not a time", bid=1.0, ask=1.1, bid_size=1, ask_size=1), object()]
    assert oo.standing(bad, BOOKED) is None
    assert oo.standing([*bad, q(5, None, 16.7)], BOOKED)["ask"] == 16.7                # a missing bid is not a reason


def test_the_offer_is_placed_against_the_setups_own_limits_with_the_offer_checks_comparisons():
    assert oo.where(16.66, 16.22, 18.17) == oo.INSIDE
    assert oo.where(16.22, 16.22, 18.17) == oo.AT_STOP and oo.where(16.0, 16.22, 18.17) == oo.AT_STOP
    assert oo.where(18.17, 16.22, 18.17) == oo.AT_TARGET and oo.where(19.04, 16.22, 18.17) == oo.AT_TARGET
    assert oo.where(16.66, None, 18.17) is None and oo.where(16.66, 16.22, None) is None


def test_bnai_the_full_markets_offer_was_inside_the_setup_and_nothing_else_on_the_row_moves(db):
    rid = bnai(db)
    before = row(db, rid)
    asked = []

    def fetch(symbol, start, end):
        asked.append((symbol, start, end))
        return SimpleNamespace(quotes=[q(30, 16.5, 16.7), q(1.65, 16.60, 16.66)], crossed=0, locked=16)
    assert oo.run(db, fetch, NIGHT) == [f"BNAI {oo.INSIDE}"]
    assert asked == [("BNAI", BOOKED - oo.STANDING, BOOKED + timedelta(microseconds=1))]      # one bounded request
    after = row(db, rid)
    rec = json.loads(after.pop("priced_official"))
    before.pop("priced_official")
    assert after == before                                  # status, class, entry, result, pricing record: untouched
    assert rec["rule"] == oo.RULE and rec["where"] == oo.INSIDE and rec["source"] == oo.SOURCE
    assert (rec["bid"], rec["ask"], rec["bid_size"], rec["ask_size"], rec["age_s"]) == (16.6, 16.66, 300.0, 200.0, 1.6)
    assert rec["seen_ask"] == 19.04 and rec["ask_vs_seen"] == pytest.approx(16.66 / 19.04 - 1, abs=1e-5)
    assert rec["left_out"] == {"locked": 16}                # what the reader excluded from that minute is on the record


def test_it_is_written_once_and_a_later_pass_never_replaces_it(db):
    rid = bnai(db)
    oo.run(db, lambda *a: [q(1, 16.60, 16.66)], NIGHT)
    first = row(db, rid)["priced_official"]
    calls = []
    assert oo.run(db, lambda *a: calls.append(a) or [q(1, 20.0, 20.5)], NIGHT + timedelta(days=1)) == []
    assert calls == [] and row(db, rid)["priced_official"] == first


def test_quotes_that_cannot_be_read_leave_the_row_for_the_next_night_and_never_stop_the_others(db):
    a, b = bnai(db, "FAIL"), bnai(db, "GOOD")

    def fetch(symbol, start, end):
        if symbol == "FAIL":
            raise RuntimeError("vendor down")
        return [q(1, 16.60, 16.66)]
    assert oo.run(db, fetch, NIGHT) == [f"GOOD {oo.INSIDE}"]
    assert row(db, a)["priced_official"] is None             # unknown stays unknown: retried
    assert oo.run(db, fetch, NIGHT + timedelta(days=4)) == ["FAIL not measured"]       # stale: said, with the reason
    rec = json.loads(row(db, a)["priced_official"])
    assert rec == {"rule": oo.RULE, "why": "official quotes could not be read (RuntimeError)"}
    assert oo.read(row(db, b)["priced_official"])["where"] == oo.INSIDE


def test_a_booking_too_recent_for_the_official_quotes_is_not_asked_for_yet(db):
    rid = bnai(db)
    calls = []
    assert oo.run(db, lambda *a: calls.append(a) or [], BOOKED + timedelta(minutes=10)) == []
    assert calls == [] and row(db, rid)["priced_official"] is None


def test_no_standing_quote_and_no_booking_time_are_not_measured_and_say_why(db):
    a = bnai(db, "QUIET")
    b = bnai(db, "NOTIME", priced=json.dumps({"rule": lq.PRICE_RULE, "why": "quote read failed (ValueError)"}))
    c = bnai(db, "JUNK", priced="{not json")
    assert oo.run(db, lambda *x: [q(90, 16.6, 16.66)], NIGHT) == ["QUIET not measured", "NOTIME not measured",
                                                                  "JUNK not measured"]
    assert json.loads(row(db, a)["priced_official"]) == {"rule": oo.RULE, "why": oo.NO_QUOTE}
    assert json.loads(row(db, b)["priced_official"]) == {"rule": oo.RULE, "why": oo.NO_TIME}
    assert json.loads(row(db, c)["priced_official"]) == {"rule": oo.RULE, "why": oo.NO_TIME}


def test_a_row_booked_at_its_signal_price_has_no_pricing_record_and_is_never_read(db):
    with db.tx() as c:
        c.execute("INSERT INTO long_trades(fade_id, symbol, session, status, created_at) VALUES (901,'OLD',"
                  "'2026-12-08','settled','2026-12-08T15:00:00+00:00')")
    calls = []
    assert oo.run(db, lambda *a: calls.append(a) or [], NIGHT) == [] and calls == []


def test_the_nightly_long_entry_check_states_the_population_then_what_was_read_and_what_is_missing(db):
    """The real path. The offer check records one setup because the one exchange's offer is above the target. The
    nightly line says how many offer-check decisions there are, how many have a consolidated quote and how many are
    missing and why, BEFORE any "inside" count (owner 2026-12-10: "so '1 of 1 measured' cannot be mistaken for a
    complete opportunity count"). The class and the funnel sentence are unchanged."""
    tl.run(db, tl.quote(ask=11.40, bid=11.30))
    (t,) = tl.tb.trades(db)
    assert t["status"] == lb.OVER and t["priced_official"] is None
    line = lb.over_check_line(db)
    assert ("1 with the offer already at or beyond the stop or the target. Each stays in this count and is replayed "
            "nightly; the registered sample is made of trades that were opened. Consolidated quote at the offer "
            "check's bookings (official, readable only after the session; offer-official-v1): 1 offer-check decisions "
            "(0 opened, 1 recorded only); consolidated quote read for 0 of 1; missing 1 (not read yet 1). Recorded "
            "only and measured 0: 0 had a consolidated offer inside their stop and target (quote-source rejections: "
            "the one exchange we read differed from the market; not a demonstrated protection, and not proof the "
            "trade would have made money). Opened and measured 0: 0 with the consolidated offer inside the setup. "
            "Outside this count: 0 setups that never reached the offer check (no booking quote exists for them). A "
            "measurement of the feed, not a fill") in line
    booked = datetime.fromisoformat(json.loads(t["priced"])["booked_at"])
    assert oo.run(db, lambda *a: [q(2, 10.58, 10.64, at=booked)], booked + timedelta(hours=10)) == [f"ABCD {oo.INSIDE}"]
    line = lb.over_check_line(db)
    assert "1 expired, 0 invalidated" in line and "1 with the offer already at or beyond the stop or the target" in line
    assert ("consolidated quote read for 1 of 1; missing 0. Recorded only and measured 1: 1 had a consolidated offer "
            "inside their stop and target (quote-source rejections") in line
    (after,) = tl.tb.trades(db)
    assert (after["status"], after["not_opened"], after["net"]) == (t["status"], t["not_opened"], t["net"])


def test_the_count_names_opened_and_recorded_apart_each_missing_reason_and_the_setups_outside_it():
    rec = lambda **k: json.dumps({"rule": oo.RULE, **k})        # noqa: E731
    decisions = [{"opened": True, "official": rec(where=oo.INSIDE)},              # NUS: the same offer on both
                 {"opened": False, "official": rec(where=oo.INSIDE)},             # BNAI: a quote-source rejection
                 {"opened": False, "official": rec(where=oo.AT_TARGET)},          # the market's offer was beyond it too
                 {"opened": False, "official": rec(why=oo.NO_QUOTE)},
                 {"opened": False, "official": rec(why="official quotes could not be read (RuntimeError)")},
                 {"opened": True, "official": None},
                 {"opened": False, "official": "{junk"},
                 {"opened": False, "official": json.dumps({"rule": "other-v9", "where": oo.INSIDE})}]
    text = oo.clause(decisions, outside=5)
    assert "8 offer-check decisions (2 opened, 6 recorded only); consolidated quote read for 3 of 8; missing 5 " \
           "(no standing quote 1, not read yet 1, quotes could not be read 1, unreadable record 2)." in text
    assert "Recorded only and measured 2: 1 had a consolidated offer inside their stop and target" in text
    assert "Opened and measured 1: 1 with the consolidated offer inside the setup." in text
    assert "Outside this count: 5 setups that never reached the offer check" in text
    assert "not a demonstrated protection, and not proof the trade would have made money" in text
    assert oo.clause([]) == ""


def test_setups_that_never_reached_the_offer_check_are_counted_outside_the_measurement(db):
    tl.run(db, tl.quote(ask=11.40, bid=11.30))
    with db.tx() as c:                                          # the same day: one over the cost cap, one with no setup
        c.execute("INSERT INTO long_trades(fade_id, symbol, session, status, created_at) VALUES (801,'CAP','2026-11-09',"
                  "'costly','2026-11-09T16:00:00+00:00'), (802,'NONE','2026-11-09','none','2026-11-09T16:00:00+00:00')")
    assert "Outside this count: 1 setups that never reached the offer check" in lb.over_check_line(db)


def test_a_slow_vendor_uses_only_the_time_budget_and_the_rows_not_reached_stay_unread(db):
    a, b, c = bnai(db, "ONE"), bnai(db, "TWO"), bnai(db, "LATE")
    ticks = iter([0.0, 10.0, oo.BUDGET_S + 11.0, oo.BUDGET_S + 12.0])       # the start, then before each row
    assert oo.run(db, lambda *x: [q(1, 16.60, 16.66)], NIGHT, clock=lambda: next(ticks)) == [f"ONE {oo.INSIDE}"]
    assert row(db, b)["priced_official"] is None and row(db, c)["priced_official"] is None
    assert oo.run(db, lambda *x: [q(1, 16.60, 16.66)], NIGHT) == [f"TWO {oo.INSIDE}", f"LATE {oo.INSIDE}"]   # next pass
