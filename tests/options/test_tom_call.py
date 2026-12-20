"""The tom_call strategy and report (sgt.options.tom_call): the turn-of-month window, selection and quote rules at
their boundaries, sizing and the premium cap, idempotent entry/exit, not_closed and forced exit, the expiration-day
path, stale marks, the comparison arithmetic, the report contract, and that nothing hostile raises out of step and no
order-submit module is imported."""
from __future__ import annotations

import importlib.util
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sgt.options import book as bk
from sgt.options import book_report as br
from sgt.options import chain as ch
from sgt.options import tom_call as tc

from options.fixtures import chainfix as cf

UTC = timezone.utc
REPO = Path(__file__).resolve().parents[2]
ENTRY = datetime(2026, 12, 30, 20, 56, tzinfo=UTC)
EXIT = datetime(2027, 1, 6, 20, 56, tzinfo=UTC)
HELD = "SPY   270115C00705000"      # SPY 705 call, 2027-01-15; the contract the default body selects
EVENT = "opt:tom_call:2027-01"


# -- helpers ---------------------------------------------------------------------------------------------------------

def _setup(tmp_path):
    return bk.Book(tmp_path / "book.db"), tmp_path / "book.json", tmp_path / "OFF"


def _fake_fetch(body, received_at, request_at=None):
    chain, why = ch.parse_chain(body, "SPY")
    rq = request_at or received_at

    def fetch(_from, _to, strike=None):
        fetch.strikes.append(strike)
        return ch.Fetched(chain, why, rq, received_at)
    fetch.strikes = []
    return fetch


def _none_fetch(reason, now):
    def fetch(_from, _to, strike=None):
        return ch.Fetched(None, reason, now, now)
    return fetch


def _entry_body(received_at, *, under_bid=719.95, under_ask=720.05, exps=None):
    q = cf.ms(received_at - timedelta(seconds=1))
    u = cf.underlying(bid=under_bid, ask=under_ask, quote_ms=q)
    em = exps if exps is not None else {
        "2027-01-08:2": {700.0: cf.option(700, "2027-01-08", quote_ms=q)},            # before exit+7: excluded
        "2027-01-15:9": {700.0: cf.option(700, "2027-01-15", bid=15.0, ask=15.4, quote_ms=q),
                         705.0: cf.option(705, "2027-01-15", bid=12.0, ask=12.4, bid_size=25, ask_size=30, quote_ms=q),
                         710.0: cf.option(710, "2027-01-15", bid=9.0, ask=9.4, quote_ms=q)},
        "2027-01-22:16": {705.0: cf.option(705, "2027-01-22", quote_ms=q)},
    }
    return cf.body(u, em)


def _exit_body(received_at, *, opt_bid=15.0, opt_ask=15.3, bid_size=20, under_bid=730.0, under_ask=730.1, age=1):
    q = cf.ms(received_at - timedelta(seconds=age))
    u = cf.underlying(bid=under_bid, ask=under_ask, quote_ms=q)
    o = cf.option(705, "2027-01-15", bid=opt_bid, ask=opt_ask, bid_size=bid_size, ask_size=22, quote_ms=q)
    return cf.body(u, {"2027-01-15:9": {705.0: o}})


def _open(tmp_path):
    b, rp, op = _setup(tmp_path)
    tc.step(ENTRY, book=b, fetch=_fake_fetch(_entry_body(ENTRY), ENTRY), report_path=rp, off_path=op)
    assert b.open_position()["contract"] == HELD
    return b, rp, op


def _mkopt(bid, ask, quote_ms, **kw):
    return ch.OptionQuote(symbol="C", strike=705.0, expiration=date(2027, 1, 15), bid=bid, ask=ask,
                          bid_size=kw.get("bid_size", 10), ask_size=kw.get("ask_size", 10), mid=(bid + ask) / 2,
                          quote_at_ms=quote_ms, multiplier=100.0, non_standard=False, exercise_type="A",
                          option_root="SPY", mini=False, deliverable_units=100.0, in_the_money=False,
                          days_to_expiration=9, delta=0.5)


# -- window rule -----------------------------------------------------------------------------------------------------

def test_window_rule_equals_sms_control():
    try:
        spec = importlib.util.spec_from_file_location("sms_control_probe", REPO / "scripts" / "sms_control.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        reference = mod.tom_role
    except Exception:                                    # pragma: no cover - import fallback (documented in report)
        reference = None
    if reference is not None:
        d = date(2026, 11, 1)
        end = date(2027, 12, 31)
        while d <= end:
            assert tc.tom_role(d) == reference(d), d
            d += timedelta(days=1)
    else:                                                # hand table of the 2026-12 .. 2027-03 windows
        assert tc.tom_role(date(2026, 12, 30)) == "entry"
        assert tc.tom_role(date(2027, 1, 6)) == "exit"
        assert tc.tom_role(date(2027, 1, 28)) == "entry"
        assert tc.tom_role(date(2027, 2, 3)) == "exit"
        assert tc.tom_role(date(2027, 2, 25)) == "entry"


def test_exit_month_and_next_window():
    assert tc.exit_month_of_entry(date(2026, 12, 30)) == "2027-01"
    nxt = tc.next_window(date(2026, 12, 18))
    assert nxt["entry_session"] == "2026-12-30" and nxt["exit_session"] == "2027-01-06"


# -- selection -------------------------------------------------------------------------------------------------------

def _chain(body):
    chain, why = ch.parse_chain(body, "SPY")
    assert why == ""
    return chain


def test_expiration_selection_nearest_after_floor():
    chain = _chain(_entry_body(ENTRY))
    # floor = exit(2027-01-06) + 7 = 2027-01-13; nearest listed >= floor is 2027-01-15 (01-08 excluded)
    assert tc.select_expiration(chain, date(2027, 1, 6)) == date(2027, 1, 15)


def test_expiration_none_when_all_too_early():
    body = _entry_body(ENTRY, exps={"2027-01-08:2": {705.0: cf.option(705, "2027-01-08")}})
    assert tc.select_expiration(_chain(body), date(2027, 1, 6)) is None


def test_strike_highest_at_or_below_moneyness():
    chain = _chain(_entry_body(ENTRY))
    opt = tc.select_strike(chain, date(2027, 1, 15), 720.0)   # 98% of 720 = 705.6
    assert opt is not None and opt.strike == 705.0


def test_strike_none_when_all_above_cap():
    chain = _chain(_entry_body(ENTRY))
    assert tc.select_strike(chain, date(2027, 1, 15), 700.0) is None   # 98% of 700 = 686; nothing at/below


# -- quote rules at the boundary -------------------------------------------------------------------------------------

def test_underlying_age_boundary():
    rx = datetime(2027, 1, 6, 20, 56, tzinfo=UTC)
    ok = ch.Underlying(bid=719.95, ask=720.05, bid_size=5, ask_size=5, mid=720.0,
                       quote_at_ms=cf.ms(rx - timedelta(seconds=5.0)), delayed=False)
    bad = ch.Underlying(bid=719.95, ask=720.05, bid_size=5, ask_size=5, mid=720.0,
                        quote_at_ms=cf.ms(rx - timedelta(seconds=5.1)), delayed=False)
    assert tc.underlying_usable(ok, rx)[0] is True
    assert tc.underlying_usable(bad, rx)[0] is False


def test_option_width_boundary():
    rx = datetime(2027, 1, 6, 20, 56, tzinfo=UTC)
    q = cf.ms(rx - timedelta(seconds=1))
    at5 = _mkopt(9.75, 10.25, q, bid_size=5, ask_size=5)       # width exactly 5.0% of mid -> usable
    over5 = _mkopt(9.75, 10.30, q, bid_size=5, ask_size=5)     # width 5.49% -> not usable
    assert tc.option_usable(at5, rx, side="entry")[0] is True
    assert tc.option_usable(over5, rx, side="entry")[0] is False
    # forced exit drops the width rule (bid>0 only)
    assert tc.option_usable(over5, rx, side="exit", forced=True)[0] is True


def test_option_age_boundary():
    rx = datetime(2027, 1, 6, 20, 56, tzinfo=UTC)
    ok = _mkopt(12.0, 12.4, cf.ms(rx - timedelta(seconds=5.0)), bid_size=5, ask_size=5)
    bad = _mkopt(12.0, 12.4, cf.ms(rx - timedelta(seconds=5.1)), bid_size=5, ask_size=5)
    assert tc.option_usable(ok, rx, side="entry")[0] is True
    assert tc.option_usable(bad, rx, side="entry")[0] is False


def test_option_size_gates():
    rx = datetime(2027, 1, 6, 20, 56, tzinfo=UTC)
    q = cf.ms(rx - timedelta(seconds=1))
    assert tc.option_usable(_mkopt(12.0, 12.4, q, ask_size=0), rx, side="entry")[0] is False
    assert tc.option_usable(_mkopt(12.0, 12.4, q, bid_size=0), rx, side="exit")[0] is False


# -- sizing ----------------------------------------------------------------------------------------------------------

def test_size_contracts():
    assert tc.size_contracts(100_000.0, 720.05) == 1
    assert tc.size_contracts(100_000.0, 50.0) == 20
    assert tc.size_contracts(100_000.0, 1500.0) == 0


def test_premium_cap_not_opened(tmp_path):
    b, rp, op = _setup(tmp_path)
    # underlying ~50 -> 20 contracts; option ask 5.0 -> premium 20*100*5 = 10,000 > 5% of 100k
    exps = {"2027-01-15:9": {48.0: cf.option(48, "2027-01-15", bid=4.8, ask=5.0, bid_size=25, ask_size=30,
                                             quote_ms=cf.ms(ENTRY - timedelta(seconds=1)))}}
    body = _entry_body(ENTRY, under_bid=49.98, under_ask=50.02, exps=exps)
    tc.step(ENTRY, book=b, fetch=_fake_fetch(body, ENTRY), report_path=rp, off_path=op)
    assert b.open_position() is None
    assert b.order(f"{EVENT}:entry")["reason"] == "premium above the cap"


def test_capital_below_one_contract(tmp_path):
    b, rp, op = _setup(tmp_path)
    exps = {"2027-01-15:9": {1400.0: cf.option(1400, "2027-01-15", bid=12.0, ask=12.4, bid_size=25, ask_size=30,
                                               quote_ms=cf.ms(ENTRY - timedelta(seconds=1)))}}
    body = _entry_body(ENTRY, under_bid=1499.9, under_ask=1500.1, exps=exps)
    tc.step(ENTRY, book=b, fetch=_fake_fetch(body, ENTRY), report_path=rp, off_path=op)
    assert b.open_position() is None
    assert b.order(f"{EVENT}:entry")["reason"] == "capital below one contract's notional"


# -- entry, idempotency ----------------------------------------------------------------------------------------------

def test_entry_opens_one_contract(tmp_path):
    b, _, _ = _open(tmp_path)
    pos = b.open_position()
    assert pos["qty"] == 1 and pos["strike"] == 705.0 and pos["entry_price"] == 12.4
    assert pos["premium_paid"] == 1240.0 and pos["expiration"] == "2027-01-15"
    ex = b.execution(f"{EVENT}:entry")
    assert ex["price"] == 12.4 and ex["qty"] == 1
    assert ex["execution_delay_s"] is not None


def test_idempotent_same_minute_and_later_minute(tmp_path):
    b, rp, op = _open(tmp_path)
    tc.step(ENTRY, book=b, fetch=_fake_fetch(_entry_body(ENTRY), ENTRY), report_path=rp, off_path=op)          # same minute
    later = ENTRY + timedelta(minutes=2)
    tc.step(later, book=b, fetch=_fake_fetch(_entry_body(later), later), report_path=rp, off_path=op)          # later minute
    entry_orders = [o for o in b.orders() if o["id"] == f"{EVENT}:entry"]
    assert len(entry_orders) == 1 and b.execution(f"{EVENT}:entry")["price"] == 12.4
    assert b.open_position()["qty"] == 1


def test_not_opened_then_opened_in_a_later_minute(tmp_path):
    b, rp, op = _setup(tmp_path)
    m1 = ENTRY
    stale = _entry_body(m1)
    stale["underlying"]["quoteTime"] = cf.ms(m1 - timedelta(seconds=30))     # underlying quote stale -> not opened
    tc.step(m1, book=b, fetch=_fake_fetch(stale, m1), report_path=rp, off_path=op)
    assert b.open_position() is None
    assert b.order(f"{EVENT}:entry")["status"] == "not_opened"
    m2 = ENTRY + timedelta(minutes=1)
    tc.step(m2, book=b, fetch=_fake_fetch(_entry_body(m2), m2), report_path=rp, off_path=op)
    assert b.open_position()["contract"] == HELD
    o = b.order(f"{EVENT}:entry")
    assert o["status"] == "open" and o["attempts"] == 2


# -- exit, retries, forced, expiration -------------------------------------------------------------------------------

def test_exit_at_planned_window_and_comparison(tmp_path):
    b, rp, op = _open(tmp_path)
    tc.step(EXIT, book=b, fetch=_fake_fetch(_exit_body(EXIT, opt_bid=15.0, under_bid=730.0), EXIT),
            report_path=rp, off_path=op)
    ev = b.event(EVENT)
    assert ev["status"] == "closed"
    # option: 1*100*15.0 - 1240 - (0.65+0.65) = 258.70 ; stock: 1*100*(730.00 - 720.05) = 995.00
    assert ev["option_pnl"] == 258.70
    assert ev["stock_pnl"] == 995.00
    assert ev["fees"] == 1.30
    assert b.open_position() is None


def test_not_closed_then_closed_next_session(tmp_path):
    b, rp, op = _open(tmp_path)
    tc.step(EXIT, book=b, fetch=_fake_fetch(_exit_body(EXIT, opt_bid=0.0), EXIT), report_path=rp, off_path=op)
    pos = b.open_position()
    assert pos is not None and pos["status"] == "not_closed"
    assert b.order(f"{EVENT}:exit")["status"] == "not_closed"
    nxt = datetime(2027, 1, 7, 20, 56, tzinfo=UTC)
    tc.step(nxt, book=b, fetch=_fake_fetch(_exit_body(nxt, opt_bid=16.0, opt_ask=16.4, under_bid=731.0), nxt),
            report_path=rp, off_path=op)
    assert b.event(EVENT)["status"] == "closed"
    assert b.open_position() is None


def test_forced_exit_drops_width_near_expiration(tmp_path):
    b, rp, op = _open(tmp_path)
    tc.step(EXIT, book=b, fetch=_fake_fetch(_exit_body(EXIT, opt_bid=0.0), EXIT), report_path=rp, off_path=op)
    assert b.open_position()["status"] == "not_closed"
    d = datetime(2027, 1, 13, 20, 56, tzinfo=UTC)       # 2 calendar days before 2027-01-15 expiration
    wide = _exit_body(d, opt_bid=14.0, opt_ask=30.0, bid_size=0)   # huge width, no bid size: only forced can take it
    tc.step(d, book=b, fetch=_fake_fetch(wide, d), report_path=rp, off_path=op)
    ev = b.event(EVENT)
    assert ev["status"] == "closed" and "forced" in ev["note"]
    assert ev["option_pnl"] == round(1 * 100 * 14.0 - 1240.0 - 1.30, 2)


def test_expiration_day_books_at_max_bid(tmp_path):
    b, rp, op = _open(tmp_path)
    tc.step(EXIT, book=b, fetch=_fake_fetch(_exit_body(EXIT, opt_bid=0.0), EXIT), report_path=rp, off_path=op)
    d = datetime(2027, 1, 15, 20, 59, 30, tzinfo=UTC)    # expiration day, last snapshot minute
    body = _exit_body(d, opt_bid=0.0, under_bid=711.9, under_ask=712.1)   # no bid; underlying mid 712 > strike 705
    tc.step(d, book=b, fetch=_fake_fetch(body, d), report_path=rp, off_path=op)
    ev = b.event(EVENT)
    assert ev["status"] == "closed" and ev["note"] == "expired in the book"
    assert ev["option_pnl"] == round(0.0 - 1240.0 - 1.30, 2)             # booked at max(bid, 0) = 0
    assert ev["intrinsic"] == round((712.0 - 705.0) * 100, 2)            # shown as information only


def test_mark_carried_stale_when_no_usable_quote(tmp_path):
    b, rp, op = _open(tmp_path)                           # entry-day mark is a fresh 12.0 bid
    hold = datetime(2027, 1, 4, 20, 56, tzinfo=UTC)       # a holding session before the exit
    empty = cf.body(cf.underlying(quote_ms=cf.ms(hold - timedelta(seconds=1))), {"2027-01-15:9": {}})
    tc.step(hold, book=b, fetch=_fake_fetch(empty, hold), report_path=rp, off_path=op)
    marks = {m["session"]: m for m in b.marks()}
    assert marks["2027-01-04"]["stale"] == 1 and marks["2027-01-04"]["value"] == 12.0
    assert b.open_position()["mark_stale"] == 1


def test_a_held_contract_is_asked_for_by_its_own_strike(tmp_path):
    """Review 2026-12-18: the strikeCount window is centred on the money, so after a large move the held strike could
    fall outside it. With a position open the fetch names the held strike; at the entry it names none."""
    b, rp, op = _setup(tmp_path)
    f1 = _fake_fetch(_entry_body(ENTRY), ENTRY)
    tc.step(ENTRY, book=b, fetch=f1, report_path=rp, off_path=op)
    assert f1.strikes == [None]
    f2 = _fake_fetch(_exit_body(EXIT), EXIT)
    tc.step(EXIT, book=b, fetch=f2, report_path=rp, off_path=op)
    assert f2.strikes == [705.0]


def test_the_strike_filter_replaces_the_strike_count_in_the_request():
    seen = []

    class Http:
        def get(self, path, *, headers=None, params=None):
            seen.append(dict(params))
            return 500, None

    clock = lambda: datetime(2027, 1, 6, 20, 55, tzinfo=UTC)  # noqa: E731
    ch.fetch_chain(Http(), "tok", "SPY", date(2027, 1, 15), date(2027, 1, 15), clock=clock, sleep=lambda _s: None,
                   strike=705.0)
    ch.fetch_chain(Http(), "tok", "SPY", date(2027, 1, 13), date(2027, 1, 27), clock=clock, sleep=lambda _s: None)
    assert seen[0]["strike"] == 705.0 and "strikeCount" not in seen[0]
    assert seen[-1]["strikeCount"] == ch.STRIKE_COUNT and "strike" not in seen[-1]


def test_a_position_past_its_expiration_is_booked_at_the_lower_bound_and_frees_the_book(tmp_path):
    """Review 2026-12-18: a contract that reached its expiration with no usable quote must not stay "held" for ever
    (it would block every later entry). Any session after the expiration books it at 0 and says so."""
    b, rp, op = _open(tmp_path)
    late = datetime(2027, 1, 19, 20, 55, 30, tzinfo=UTC)          # the first session after the 2027-01-15 expiration
    line = tc.step(late, book=b, fetch=_none_fetch("chain request did not succeed (status 400)", late),
                   report_path=rp, off_path=op)
    ev = b.event(EVENT)
    assert ev["status"] == "closed" and "lower bound" in ev["note"] and "lower bound" in line
    assert ev["option_pnl"] == round(0.0 - 1240.0 - 1.30, 2) and ev["stock_pnl"] is None and ev["intrinsic"] is None
    assert b.open_position() is None
    assert b.execution(f"{EVENT}:exit")["price"] == 0.0


def test_an_entry_while_an_earlier_contract_is_still_held_is_stored_as_not_opened(tmp_path):
    b, rp, op = _setup(tmp_path)
    b.open_the_position({"event": "opt:tom_call:2027-01", "contract": "SPY   270219C00705000", "underlying": "SPY",
                         "type": "CALL", "strike": 705.0, "expiration": "2027-02-19", "multiplier": 100.0, "qty": 1,
                         "entry_price": 12.4, "entry_at": "2026-12-30T20:56:00.000+00:00", "entry_fee": 0.65,
                         "premium_paid": 1240.0, "underlying_entry_ask": 720.05, "entry_session": "2026-12-30",
                         "exit_session": "2027-01-06", "status": "not_closed", "days_to_expiration": 51})
    d = datetime(2027, 1, 28, 20, 56, tzinfo=UTC)                 # the entry session of the 2027-02 event
    assert tc.tom_role(d.date()) == "entry"
    tc.step(d, book=b, fetch=_fake_fetch(_exit_body(d, opt_bid=0.0), d), report_path=rp, off_path=op)
    ev, o = b.event("opt:tom_call:2027-02"), b.order("opt:tom_call:2027-02:entry")
    assert ev["status"] == "not_opened" and "still held" in ev["reason"]
    assert o["status"] == "not_opened" and o["attempts"] == 1
    tc.step(d + timedelta(minutes=1), book=b, fetch=_fake_fetch(_exit_body(d, opt_bid=0.0), d), report_path=rp,
            off_path=op)
    assert b.order("opt:tom_call:2027-02:entry")["attempts"] == 1    # stored once, not once a minute
    assert b.execution("opt:tom_call:2027-02:entry") is None


# -- report contract -------------------------------------------------------------------------------------------------

def test_report_contract_keys_and_types(tmp_path):
    b, rp, op = _open(tmp_path)
    tc.step(EXIT, book=b, fetch=_fake_fetch(_exit_body(EXIT, opt_bid=15.0), EXIT), report_path=rp, off_path=op)
    rep = br.build_report(b, EXIT)
    assert set(rep) == {"rule", "kind", "generated_at", "strategy", "capital", "cash", "value", "state", "next",
                        "positions", "orders", "events", "marks", "realized", "unrealized", "fees", "comparison",
                        "checks", "limitations", "errors"}
    assert rep["rule"] == tc.RULE and rep["kind"] == "book"
    assert set(rep["strategy"]) == {"key", "name", "underlying", "spec"}
    assert isinstance(rep["strategy"]["spec"], list) and all(len(r) == 2 for r in rep["strategy"]["spec"])
    assert rep["state"] == "flat" and rep["capital"] == 100_000.0
    assert set(rep["next"]) == {"entry_session", "exit_session", "note"}
    for e in rep["events"]:
        assert set(e) == {"event", "entry_session", "exit_session", "contract", "qty", "status", "premium_paid",
                          "entry_fee", "fees", "option_pnl", "stock_pnl", "return_on_premium", "return_on_exposure",
                          "option_capital", "option_max_loss", "stock_capital", "stock_max_loss", "underlying_exposure",
                          "broker_delta", "entry_spread", "exit_spread", "underlying_entry_ask", "underlying_exit_bid"}
    for o in rep["orders"]:
        assert set(o) == {"id", "event", "contract", "side", "qty", "status", "reason", "decided_at", "quote_at",
                          "price", "fee", "underlying_bid", "underlying_ask"}
    for m in rep["marks"]:
        assert set(m) == {"session", "value", "day", "quote_at", "stale"}
    assert set(rep["comparison"]) == {"events_closed", "option_net", "stock_net", "premium_capital",
                                      "underlying_exposure", "return_on_premium", "return_on_exposure",
                                      "option_max_loss", "stock_capital", "note"}
    assert rep["comparison"]["events_closed"] == 1 and rep["comparison"]["option_net"] == 258.70
    assert "leverage, not selection" in rep["comparison"]["note"]
    # two bases: return on premium capital (premium 1240 + entry fee 0.65) and on underlying exposure (1 x 100 x 720.05)
    ev = rep["events"][0]
    assert ev["return_on_premium"] == round(258.70 / (1240.0 + 0.65), 4)
    assert ev["return_on_exposure"] == round(258.70 / (100 * 720.05), 4)
    assert ev["option_max_loss"] == round(1240.0 + 1.30, 2) and ev["stock_capital"] == round(100 * 720.05, 2)
    assert ev["entry_spread"] == round((12.4 - 12.2) * 100, 2) and ev["exit_spread"] is not None
    assert ev["broker_delta"] == 0.52            # broker-reported, kept as a labelled vendor figure, never a rule
    assert len(rep["limitations"]) == 6 and "no order sent" in rep["limitations"][0]
    assert any("not evidence that the call earns" in lm for lm in rep["limitations"])


def test_the_site_reader_accepts_every_word_the_report_writes(tmp_path):
    """Review 2026-12-18: the ledger's own words ("buy", "open", "closed") were written straight into the report and
    the site's strict reader turned them into blanks. The report's file is read back through the site's reader here:
    every order shows its side and status, and no simulated leg is called filled."""
    from sgt.ops import book_status

    b, _rp, op = _open(tmp_path)
    rp = tmp_path / "options_book" / "book.json"
    tc.step(EXIT, book=b, fetch=_fake_fetch(_exit_body(EXIT, opt_bid=0.0), EXIT), report_path=rp, off_path=op)
    got = book_status.options_section(tmp_path)
    assert got["present"] and [o["status"] for o in got["orders"]] and all(o["side"] for o in got["orders"])
    assert {(o["side"], o["status"]) for o in got["orders"]} == {("BUY", "priced"), ("SELL", "not_closed")}
    nxt = datetime(2027, 1, 7, 20, 56, tzinfo=UTC)
    tc.step(nxt, book=b, fetch=_fake_fetch(_exit_body(nxt), nxt), report_path=rp, off_path=op)
    got = book_status.options_section(tmp_path)
    assert {(o["side"], o["status"]) for o in got["orders"]} == {("BUY", "priced"), ("SELL", "priced")}
    assert [e["status"] for e in got["events"]] == ["closed"] and got["comparison"]["events_closed"] == 1
    assert "filled" not in rp.read_text()


def test_the_note_for_the_job_names_the_next_acting_session(tmp_path):
    """2026-12-18: flat = the next entry session; a contract held = every session; written beside the report."""
    b, rp, op = _setup(tmp_path)
    quiet = datetime(2026, 12, 18, 20, 56, tzinfo=UTC)
    tc.step(quiet, book=b, fetch=_none_fetch("unused", quiet), report_path=rp, off_path=op)
    assert (tmp_path / "step_on").read_text() == "2026-12-30\n"
    tc.step(ENTRY, book=b, fetch=_fake_fetch(_entry_body(ENTRY), ENTRY), report_path=rp, off_path=op)
    assert (tmp_path / "step_on").read_text() == "daily\n"
    tc.step(EXIT, book=b, fetch=_fake_fetch(_exit_body(EXIT), EXIT), report_path=rp, off_path=op)
    assert b.open_position() is None and (tmp_path / "step_on").read_text() == "2027-01-28\n"
    assert br.step_on(b, ENTRY) == "2026-12-30"          # an entry session not yet acted on is today: the step runs


def test_report_open_state_and_positions(tmp_path):
    b, rp, op = _open(tmp_path)
    rep = br.build_report(b, ENTRY)
    assert rep["state"] in ("open", "stale")
    assert len(rep["positions"]) == 1
    p = rep["positions"][0]
    assert set(p) == {"contract", "underlying", "type", "strike", "expiration", "multiplier", "qty", "entry_price",
                      "entry_at", "mark_bid", "mark_mid", "mark_at", "feed", "stale", "unrealized",
                      "days_to_expiration", "broker_delta", "underlying_exposure", "underlying_entry_ask"}
    assert p["type"] == "CALL" and p["contract"] == HELD


# -- robustness ------------------------------------------------------------------------------------------------------

def test_off_file_takes_no_action_but_writes_report(tmp_path):
    b, rp, op = _setup(tmp_path)
    op.write_text("")
    line = tc.step(ENTRY, book=b, fetch=_fake_fetch(_entry_body(ENTRY), ENTRY), report_path=rp, off_path=op)
    assert "switched off" in line
    assert b.open_position() is None and rp.exists()


def test_hostile_chain_never_raises_recorded_as_reason(tmp_path):
    b, rp, op = _setup(tmp_path)
    line = tc.step(ENTRY, book=b, fetch=_none_fetch("delayed quotes: not usable", ENTRY), report_path=rp, off_path=op)
    assert b.open_position() is None
    assert b.order(f"{EVENT}:entry")["reason"] == "data unavailable: delayed quotes: not usable"
    assert "not opened" in line


def test_step_catches_an_unexpected_error(tmp_path):
    b, rp, op = _setup(tmp_path)

    def boom(_from, _to, strike=None):
        raise ValueError("vendor went sideways")
    line = tc.step(ENTRY, book=b, fetch=boom, report_path=rp, off_path=op)
    assert "step error" in line
    # the error is recorded on the report the failing step wrote, not swallowed
    written = json.loads(rp.read_text())
    assert any("vendor went sideways" in e for e in written["errors"])


def test_nothing_to_do_outside_window_or_off_session(tmp_path):
    b, rp, op = _setup(tmp_path)
    off_hours = datetime(2026, 12, 30, 15, 0, tzinfo=UTC)        # before the snapshot window
    assert "outside the snapshot window" in tc.step(off_hours, book=b, fetch=_none_fetch("x", off_hours),
                                                    report_path=rp, off_path=op)
    weekend = datetime(2027, 1, 2, 20, 56, tzinfo=UTC)          # Saturday
    assert "not a session" in tc.step(weekend, book=b, fetch=_none_fetch("x", weekend), report_path=rp, off_path=op)


def test_no_order_submit_module_imported():
    import re
    for mod in (ch, bk, tc, br):
        src = Path(mod.__file__).read_text()
        code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith(("#", '"""', "- ", "  ")))
        assert "sgt.pilot" not in src
        for verb in (".post(", ".put(", ".patch(", ".delete(", "place_order", "submit_order", "/orders", "/v1/orders"):
            assert verb not in code, (mod.__name__, verb)
        # no broker package is imported by the core strategy / ledger / chain modules (prose mentions are allowed)
        assert not re.search(r"^\s*(?:from|import)\s+sgt\.brokers", src, flags=re.M), mod.__name__


def test_a_failed_sign_in_is_recorded_as_unavailable_data_and_graded_a_problem(tmp_path):
    """Owner brief #71 (2026-12-19): a failed Schwab sign-in must give an explicit unavailable-data result. It used to
    be stored as an ordinary 'not opened' reason and graded verified, so the night report stayed silent."""
    b, rp, op = _setup(tmp_path)
    why = "Schwab link not usable: refused (no usable sign-in)"
    line = tc.step(ENTRY, book=b, fetch=_none_fetch(why, ENTRY), report_path=rp, off_path=op)
    o = b.order(f"{EVENT}:entry")
    assert o["status"] == "not_opened" and o["reason"] == "data unavailable: " + why
    assert "data unavailable" in line and b.open_position() is None
    after_close = datetime(2026, 12, 30, 21, 30, tzinfo=UTC)
    rep = br.build_report(b, after_close)
    chk = [c for c in rep["checks"] if c["session"] == "2026-12-30" and c["role"] == "entry"]
    assert chk and chk[0]["state"] == "problem" and "data unavailable" in chk[0]["detail"]
    assert any("data unavailable" in e for e in rep["errors"])


def test_a_strategy_refusal_stays_verified_and_an_exit_without_data_is_a_problem(tmp_path):
    b, rp, op = _open(tmp_path)
    tc.step(EXIT, book=b, fetch=_none_fetch("Schwab link not usable: refused (no usable sign-in)", EXIT),
            report_path=rp, off_path=op)
    o = b.order(f"{EVENT}:exit")
    assert o["status"] == "not_closed" and o["reason"].startswith("data unavailable: ")
    rep = br.build_report(b, datetime(2027, 1, 6, 21, 30, tzinfo=UTC))
    chk = [c for c in rep["checks"] if c["session"] == "2027-01-06" and c["role"] == "exit"]
    assert chk and chk[0]["state"] == "problem" and "data unavailable" in chk[0]["detail"]
    assert br._entry_verdict({"status": "not_opened", "reason": "no strike"}, True)[0] == "verified"
