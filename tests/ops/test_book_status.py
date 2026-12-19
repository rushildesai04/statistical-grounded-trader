"""The Books-page overview registry and its three file- or database-backed sections (owner brief 2026-12-18, W2).

Covers: every daily and alert book has a registry entry; the six groups are in the fixed order; the options and
pilot-paper files degrade on missing / corrupt / oversized / wrong-shaped bytes and parse a good file strictly; the
live-broker section says "no position" with no pilot tables and reads only this system's own positions when they
exist; ``annotate`` assigns each book its group and a realized / unrealized split that adds to the total (or "not
split" when it cannot be derived); the headline-extra block carries the cumulative and the never-summed not-added
books."""
from __future__ import annotations

import json

import pytest

from sgt.ops import book_status, positions
from sgt.ops.store import OpsStore


def test_every_daily_and_alert_book_has_exactly_one_registry_entry():
    keys = set(positions.DAILY) | set(positions.ALERT)
    assert keys - set(book_status.STATUS) == set(), "a book with no status registry entry"
    assert set(book_status.STATUS) == keys, "a registry entry for a book that does not exist"
    for key, reg in book_status.STATUS.items():
        assert set(reg) == {"rank", "status", "evidence", "next", "limits"}, key
        assert isinstance(reg["limits"], list) and reg["status"] and reg["next"]
        assert reg["rank"] is None or isinstance(reg["rank"], int)


def test_the_six_sections_are_in_the_fixed_order():
    assert [g["id"] for g in book_status.GROUPS] == [
        "live_broker", "pilot_paper", "simulated", "options", "research", "yardsticks"]
    assert all(g["title"] and g["desc"] for g in book_status.GROUPS)


OPTIONS_BOOK = {
    "rule": "buy one 30-delta call at entry, sell at exit", "generated_at": "2026-12-18T20:50:00+00:00",
    "strategy": {"key": "tom_call", "name": "Turn-of-month call", "underlying": "SPY",
                 "spec": [["entry", "second-to-last session"], ["exit", "third session"], ["bad", "row", "too", "long"]]},
    "capital": 100000.0, "cash": 98000.0, "value": 100500.0, "state": "open",
    "next": {"entry_session": "2026-12-29", "exit_session": "2027-01-05", "note": "next turn"},
    "positions": [{"contract": "SPY 2027-01-16 C600", "underlying": "SPY", "type": "CALL", "strike": 600.0,
                   "expiration": "2027-01-16", "multiplier": 100, "qty": 3, "entry_price": 6.5,
                   "entry_at": "2026-12-29T21:00:00+00:00", "mark_bid": 6.9, "mark_mid": 7.0,
                   "mark_at": "2026-12-30T21:00:00+00:00", "feed": "opra", "stale": False, "unrealized": 150.0,
                   "days_to_expiration": 17}],
    "orders": [{"id": "o1", "event": "enter 2026-12-29", "contract": "SPY 2027-01-16 C600", "side": "BUY", "qty": 3,
                "status": "priced", "reason": "entry", "decided_at": "2026-12-29T20:55:00+00:00",
                "quote_at": "2026-12-29T20:55:01+00:00", "price": 6.5, "fee": 1.95, "underlying_bid": 599.9,
                "underlying_ask": 600.1}],
    "events": [{"event": "enter 2026-12-29", "entry_session": "2026-12-29", "exit_session": "2027-01-05",
                "contract": "SPY 2027-01-16 C600", "qty": 3, "status": "open", "premium_paid": 1950.0, "fees": 1.95,
                "option_pnl": 150.0, "stock_pnl": 90.0}],
    "marks": [{"session": "2026-12-30", "value": 6.9, "day": "hold", "quote_at": "2026-12-30T21:00:00+00:00",
               "stale": False}],
    "realized": 0.0, "unrealized": 150.0, "fees": 1.95,
    "comparison": {"events_closed": 0, "option_net": 150.0, "stock_net": 90.0, "note": "option ahead so far"},
    "limitations": ["quotes only, no order sent", "<script>not html</script>"], "errors": [],
}


def test_options_section_degrades_then_parses_a_good_file_strictly(tmp_path):
    assert book_status.options_section(tmp_path) == {
        "present": False, "missing": "no options book file yet",
        "drill": {"present": False, "missing": "no drill has run yet"}}
    d = tmp_path / "options_book"          # the root handed in IS the reports folder
    d.mkdir(parents=True)
    f = d / "book.json"
    for bad in ("{not json", json.dumps([1, 2]), json.dumps("x")):
        f.write_text(bad)
        got = book_status.options_section(tmp_path)
        assert got["present"] is False and got["error"] == "could not be read", bad
        assert got["drill"] == {"present": False, "missing": "no drill has run yet"}      # the drill is a sub-block
    f.write_text("x" * (book_status.MAX_BYTES + 1))
    assert book_status.options_section(tmp_path)["error"] == "could not be read"
    f.write_text(json.dumps(OPTIONS_BOOK))
    got = book_status.options_section(tmp_path)
    assert got["present"] and got["label"] == book_status.OPTIONS_LABEL and got["state"] == "open"
    assert got["strategy"]["spec"] == [["entry", "second-to-last session"], ["exit", "third session"]]  # the 3-col row dropped
    p = got["positions"][0]
    assert (p["contract"], p["type"], p["strike"], p["qty"], p["mark_mid"], p["days_to_expiration"]) == \
        ("SPY 2027-01-16 C600", "CALL", 600.0, 3, 7.0, 17)
    assert got["comparison"]["events_closed"] == 0 and got["comparison"]["option_net"] == 150.0
    assert got["comparison"]["stock_net"] == 90.0 and got["comparison"]["note"] == "option ahead so far"
    # the two-basis keys are present (None when the fixture omits them), never a crash
    assert set(got["comparison"]) == {"events_closed", "option_net", "stock_net", "premium_capital",
                                      "underlying_exposure", "return_on_premium", "return_on_exposure",
                                      "option_max_loss", "stock_capital", "note"}
    assert got["limitations"] == ["quotes only, no order sent", "<script>not html</script>"]       # kept as plain text
    # a wrong type for a scalar field becomes None, never a crash
    f.write_text(json.dumps({**OPTIONS_BOOK, "capital": "lots", "state": "weird", "positions": "nope"}))
    bad = book_status.options_section(tmp_path)
    assert bad["present"] and bad["capital"] is None and bad["state"] is None and bad["positions"] == []


PILOT_STATE = {
    "rule": "mirror the fade book at a paper venue", "generated_at": "2026-12-18T20:50:00+00:00",
    "venue": "alpaca-paper", "strategy": "fade", "cap": 4000.0,
    "positions": [{"symbol": "AAA", "qty": -10, "cost": 9.5, "mark": 9.2, "value": -92.0}],
    "orders": [{"client_order_id": "c1", "symbol": "AAA", "side": "SELL_SHORT", "qty": 10, "limit_price": 9.5,
                "status": "filled", "filled_qty": 10, "avg_price": 9.5, "created_at": "2026-12-18T15:00:00+00:00",
                "updated_at": "2026-12-18T15:00:05+00:00", "reason": None}],
    "reconcile": {"at": "2026-12-18T21:00:00+00:00", "ok": True, "problems": []},
    "check": {"at": "2026-12-18T21:00:00+00:00", "cases": [{"name": "caps", "ok": True, "detail": "ok"}],
              "passed": 1, "total": 1},
    "kill": False, "limitations": ["paper fills, not real"], "errors": [],
}


def test_pilot_paper_section_degrades_then_parses_a_good_file(tmp_path):
    assert book_status.pilot_paper_section(tmp_path) == {"present": False, "missing": "not running yet"}
    d = tmp_path / "pilot_paper"
    d.mkdir(parents=True)
    f = d / "state.json"
    f.write_text("{not json")
    assert book_status.pilot_paper_section(tmp_path) == {"present": False, "error": "could not be read"}
    f.write_text("x" * (book_status.MAX_BYTES + 1))
    assert book_status.pilot_paper_section(tmp_path)["error"] == "could not be read"
    f.write_text(json.dumps(PILOT_STATE))
    got = book_status.pilot_paper_section(tmp_path)
    assert got["present"] and got["label"] == book_status.PILOT_PAPER_LABEL and got["venue"] == "alpaca-paper"
    assert got["positions"][0] == {"symbol": "AAA", "qty": -10, "cost": 9.5, "mark": 9.2, "value": -92.0}
    assert got["orders"][0]["status"] == "filled" and got["check"]["passed"] == 1 and got["reconcile"]["ok"] is True


def test_live_broker_says_no_position_without_pilot_tables_and_reads_only_its_own_when_present(tmp_path):
    db = OpsStore(tmp_path / "ops" / "ops.db")
    assert book_status.live_broker_section(db) == {"none": True, "message": book_status.NO_REAL_POSITION}
    import sqlite3

    from sgt.pilot import ledger
    conn = sqlite3.connect(db.path)                                       # executescript manages its own commit
    conn.executescript(ledger.SCHEMA)
    conn.close()
    assert book_status.live_broker_section(db)["none"] is True            # tables exist but empty: still no position
    with db.tx() as c:
        c.execute("INSERT INTO pilot_positions(strategy, symbol, qty, cost, updated_at) VALUES "
                  "('fade','AAA',-10,9.5,'2026-12-18T15:00:00+00:00')")
    got = book_status.live_broker_section(db)
    assert got["none"] is False and got["positions"] == [{"strategy": "fade", "symbol": "AAA", "qty": -10}]
    assert got["orders"] == 0 and "balance" not in got and "cost" not in json.dumps(got)   # no balance / cost shown


def _books():
    return [
        {"key": "tom", "category": positions.TRADING, "headline": True, "total": 600.0, "day": 10.0, "value": 100600.0,
         "mark_at": "2026-11-19T16:00:00-05:00", "last_mark": "2026-11-19"},
        {"key": "megacap_long", "category": positions.TRADING, "headline": True, "total": -100.0, "day": -5.0,
         "value": 99900.0, "mark_at": None, "last_mark": "2026-11-19"},
        {"key": "megacap", "category": positions.EXPERIMENT, "headline": False, "total": 300.0, "day": 20.0},
        {"key": "etf:B_6040", "category": positions.YARDSTICK, "headline": False, "total": 50.0, "day": 1.0},
        {"key": "scan", "category": positions.EXPERIMENT, "headline": False, "error": "unreadable"},
    ]


def test_annotate_assigns_groups_and_splits_realized_and_unrealized_that_add_to_the_total():
    books = _books()
    episodes = [{"book": "tom", "status": "open", "result": 250.0},        # open: unrealized
                {"book": "tom", "status": "closed", "result": 350.0},      # closed: realized
                {"book": "megacap_long", "status": "closed", "result": -100.0}]
    book_status.annotate(books, episodes)
    by = {b["key"]: b for b in books}
    assert by["tom"]["group"] == "simulated" and by["megacap"]["group"] == "research" and by["etf:B_6040"]["group"] == "yardsticks"
    assert by["tom"]["rank"] == 1 and by["tom"]["registry"]["status"].startswith("advance")
    # realized + unrealized = total where split
    for key in ("tom", "megacap_long", "megacap", "etf:B_6040"):
        b = by[key]
        assert b["split"] is True and b["realized"] + b["unrealized"] == pytest.approx(b["total"])
    assert by["tom"]["unrealized"] == pytest.approx(250.0) and by["tom"]["realized"] == pytest.approx(350.0)
    assert by["megacap_long"]["unrealized"] == pytest.approx(0.0)         # nothing open: all realized
    # an unreadable book cannot be split: never a guess
    assert by["scan"]["split"] is False and by["scan"]["realized"] is None and by["scan"]["unrealized"] is None


def test_headline_extra_carries_cumulative_and_the_never_summed_not_added_books():
    books = _books()
    book_status.annotate(books, [])
    ex = book_status.headline_extra(books)
    assert ex["cumulative"] == {"tom": 600.0, "megacap_long": -100.0}     # only headline books, their own totals
    na = {b["key"]: b for b in ex["not_added"]}
    assert set(na) == {"megacap", "etf:B_6040"}                           # research + yardsticks, never the error book
    assert na["megacap"]["day"] == 20.0 and na["megacap"]["total"] == 300.0 and na["megacap"]["group"] == "research"
    # the block is a list of per-book figures; nothing in it is a sum
    assert all(set(b) == {"key", "name", "group", "day", "total"} for b in ex["not_added"])


def test_a_section_file_time_is_shown_in_new_york_time_or_not_at_all(tmp_path):
    """2026-12-18, seen on the deployed page: the section files stamp UTC and the page printed "22:59 ET" for a file
    written at 17:59 ET. Every time read from a section file is converted; a time with no zone is dropped rather
    than labelled."""
    from sgt.ops import book_status as bs

    assert bs._t("2026-12-18T22:59:21+00:00") == "2026-12-18T17:59:21-05:00"
    assert bs._t("2026-07-01T19:55:00.250+00:00") == "2026-07-01T15:55:00-04:00"        # daylight time
    assert bs._t("2026-12-18T17:59:21-05:00") == "2026-12-18T17:59:21-05:00"
    for bad in ("2026-12-18T22:59:21", "yesterday", "", None, 5, "2026-12-18T22:59:21+00:00" + "x" * 40):
        assert bs._t(bad) is None, bad
    (tmp_path / "options_book").mkdir()
    (tmp_path / "pilot_paper").mkdir()
    (tmp_path / "options_book" / "book.json").write_text(json.dumps({
        "rule": "r", "generated_at": "2026-12-30T20:56:02+00:00", "state": "open",
        "positions": [{"contract": "SPY   270108C00711000", "type": "CALL", "multiplier": 100.0, "qty": 1,
                       "entry_at": "2026-12-30T20:56:00.000+00:00", "mark_at": "2026-12-30T20:56:01.120+00:00"}],
        "orders": [{"id": "o", "side": "BUY", "status": "priced", "decided_at": "2026-12-30T20:56:00.000+00:00",
                    "quote_at": "2026-12-30T20:55:59.400+00:00"}],
        "marks": [{"session": "2026-12-30", "value": 21.4, "day": "entry", "quote_at": "2026-12-30T20:56:01+00:00",
                   "stale": False}]}))
    (tmp_path / "pilot_paper" / "state.json").write_text(json.dumps({
        "rule": "r", "generated_at": "2026-12-18T22:59:25.138798+00:00",
        "reconcile": {"at": "2026-12-18T22:59:24+00:00", "ok": True, "problems": []},
        "check": {"at": "2026-12-18T16:19:52+00:00", "cases": [], "passed": 8, "total": 8},
        "orders": [{"client_order_id": "c", "created_at": "2026-12-18T16:19:41+00:00",
                    "updated_at": "2026-12-18T16:19:43+00:00"}]}))
    o, p = bs.options_section(tmp_path), bs.pilot_paper_section(tmp_path)
    assert o["generated_at"].startswith("2026-12-30T15:56") and o["positions"][0]["entry_at"].startswith("2026-12-30T15:56")
    assert o["positions"][0]["mark_at"].startswith("2026-12-30T15:56") and o["positions"][0]["multiplier"] == 100.0
    assert o["orders"][0]["decided_at"].startswith("2026-12-30T15:56") and o["orders"][0]["quote_at"].startswith("2026-12-30T15:55")
    assert o["marks"][0]["day"] == "entry" and o["marks"][0]["quote_at"].startswith("2026-12-30T15:56")
    assert p["generated_at"].startswith("2026-12-18T17:59") and p["reconcile"]["at"].startswith("2026-12-18T17:59")
    assert p["check"]["at"].startswith("2026-12-18T11:19") and p["orders"][0]["created_at"].startswith("2026-12-18T11:19")


def test_the_cumulative_headline_line_lists_every_headline_book_not_only_those_in_the_listed_sessions():
    """2026-12-18, seen on the deployed page: the turn-of-month book (in the headline, +$1,390 since its start) was
    missing from the cumulative line because it had no figure in the eight sessions listed. The line is built from
    the cumulative block itself, in the page's book order."""
    from pathlib import Path

    html = (Path(__file__).resolve().parents[2] / "src/sgt/ops/templates/books.html").read_text()
    fn = html[html.index("function renderHeadlineExtra"):html.index("function renderHeadlineExtra") + 700]
    assert "(DATA.books || []).map(b => b.key).filter(k => num(cum[k]))" in fn
    assert "keys.filter(k => num(cum[k]))" not in fn
    assert "Daily marks (per contract, at the bid)" in html


def test_a_planned_drill_is_named_with_its_dates_before_its_first_report(tmp_path):
    d = tmp_path / "options_book" / "drill"
    d.mkdir(parents=True)
    assert book_status.options_section(tmp_path)["drill"]["missing"] == "no drill has run yet"
    (d / "plan.json").write_text(json.dumps({"kind": "drill", "entry": "2026-12-21", "exit": "2026-12-23"}))
    got = book_status.options_section(tmp_path)["drill"]
    assert got["present"] is False and "entry 2026-12-21, exit 2026-12-23" in got["missing"]
    (d / "done").write_text("")
    assert book_status.options_section(tmp_path)["drill"]["missing"] == "no drill has run yet"
