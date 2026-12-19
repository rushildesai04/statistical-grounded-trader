"""The Books page data (owner 2026-12-05): what each book holds, every change of a position, and its timeline.

The fixtures are the cases the owner named: a position held over several days, a renewal with no transaction, an
increase, a reduction, a reversal and a close, a stale position and a missing price; and that position detail,
history and book totals agree."""
from __future__ import annotations

import json
from pathlib import Path
from datetime import datetime, timezone

import pytest

from sgt.fast import fade, long_book
from sgt.ops import books_page, model_trades, positions
from sgt.ops.book import COST_BP, NAV0
from sgt.ops.store import OpsStore

C = COST_BP / 1e4
NOW = datetime(2026, 11, 20, 3, 0, tzinfo=timezone.utc)          # Thu 11-19 22:00 ET: the 11-19 close is booked by now
DAYS = ("2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19")


@pytest.fixture
def env(tmp_path):
    return OpsStore(tmp_path / "ops" / "ops.db"), tmp_path


def order(db, strategy, symbol, target, session, price, status="filled", fill_at=None, source="auto", label=None):
    with db.tx() as c:
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, fill_price, "
                  "created_at, label, fill_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (strategy, symbol, target, session, source, status, price, f"{session}T20:50:00+00:00", label, fill_at))


def decision(root, folder, session, calls, live=True):
    d = root / folder / "decisions"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{session}.json").write_text(json.dumps({
        "date": session, "mode": "realtime" if live else "batch", "model_month": "2026-11",
        "written_at": f"{session}T20:50:20+00:00" if live else f"{session}T23:59:00+00:00",
        "positions": {s: {"position": p} for s, p in calls.items()}}))


def run_book(db, strategy, prices: dict[str, list[float]], orders: dict[str, list[tuple[str, float]]], skip_leg=None):
    """Mark ``strategy`` over DAYS exactly as book.settle does (constant weights, cost on the value before the mark),
    writing its orders, marks and per-symbol rows. ``orders``: session -> [(symbol, target)]."""
    h, nav = {}, NAV0
    for i, d in enumerate(DAYS):
        move = {s: prices[s][i] / prices[s][i - 1] - 1 for s in h} if i else {}
        new = dict(h)
        for s, w in orders.get(d, []):
            order(db, strategy, s, w, d, prices[s][i], label=f"{strategy} {d[5:]}")
            new[s] = w
        new = {s: w for s, w in new.items() if abs(w) > 1e-9}
        turnover = sum(abs(new.get(s, 0) - h.get(s, 0)) for s in set(new) | set(h))
        ret = sum(w * move[s] for s, w in h.items()) - turnover * C
        with db.tx() as c:
            c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                      (strategy, d, nav * (1 + ret), ret, json.dumps(new)))
            for s, w in h.items():
                if (d, s) != skip_leg:
                    c.execute("INSERT INTO book_legs(strategy, session, symbol, weight, usd, close) VALUES (?,?,?,?,?,?)",
                              (strategy, d, s, w, w * nav * move[s], prices[s][i]))
        h, nav = new, nav * (1 + ret)
    return nav


def by(items, **want):
    return [x for x in items if all(x.get(k) == v for k, v in want.items())]


def test_a_held_position_renewed_without_a_transaction_is_one_change_not_a_purchase_each_day(env):
    db, root = env
    nav = run_book(db, "megacap_long", {"WMT": [100.0, 102.0, 101.0, 104.0]}, {"2026-11-16": [("WMT", 0.05)]})
    for d in DAYS:
        decision(root, "megacap_forward", d, {"WMT": 1})
        decision(root, "megacap_ext", d, {"WMT": 1})
        db.set_flag(f"done:megacap_long:{d}", "1")
    got = positions.build(db, NOW, root)
    assert got["errors"] == []
    (ep,) = by(got["episodes"], book="megacap_long")
    events = by(got["events"], ep=ep["id"])
    assert [(e["kind"], e["status"]) for e in events] == [("open", "filled")]            # three more days, no more rows
    assert ep["status"] == "open" and ep["changes"] == 1 and ep["sessions"] == 3 and ep["flags"] == []
    assert [t["state"] for t in ep["timeline"]] == [
        None, *["renewed: that day's decision still called it; no transaction"] * 3]
    assert [bool(t["changes"]) for t in ep["timeline"]] == [True, False, False, False]
    assert ep["timeline"][1]["decision"] == "called long" and ep["timeline"][1]["rule"] == "model month 2026-11"
    assert ep["last_decision"] == "2026-11-19: called long (model month 2026-11)"
    # detail = history = the book's own total; the latest mark is the last booked close, with its time
    (book,) = by(got["books"], key="megacap_long")
    assert ep["result"] == pytest.approx(nav - NAV0) == pytest.approx(book["total"])
    assert sum(t["booked"] or 0 for t in ep["timeline"]) - events[0]["cost"] == pytest.approx(ep["result"])
    assert (ep["mark_px"], ep["mark_at"], ep["entry_px"]) == (104.0, "2026-11-19T16:00:00-05:00", 100.0)
    assert ep["alloc"] == pytest.approx(0.05 * nav) and ep["result_kind"] == "marked to the last booked close"
    assert book["category"] == positions.TRADING and book["stale"] is None and book["unbacked"] is None
    assert "no option contract" in ep["instrument"] and ep["kind_short"] == "stock"


def test_an_increase_a_reduction_a_reversal_and_a_close_are_each_their_own_change_and_add_up_to_the_book(env):
    db, root = env
    px = {"NVDA": [100.0, 110.0, 99.0, 90.0], "AMD": [50.0, 50.0, 55.0, 55.0]}
    nav = run_book(db, "megacap", px, {
        "2026-11-16": [("NVDA", 0.10), ("AMD", 0.20)], "2026-11-17": [("NVDA", 0.20), ("AMD", 0.10)],   # increase, reduce
        "2026-11-18": [("NVDA", -0.10)],                                                                 # reversal
        "2026-11-19": [("NVDA", 0.0), ("AMD", 0.0)]})                                                    # closes
    got = positions.build(db, NOW, root)
    nvda = sorted(by(got["events"], book="megacap", symbol="NVDA"), key=lambda e: (e["date"], e["id"]))
    assert [(e["date"][-2:], e["kind"], e["reversal"], e["side"]) for e in nvda] == [
        ("16", "open", False, "long"), ("17", "increase", False, "long"), ("18", "close", True, "long"),
        ("18", "open", True, "short"), ("19", "close", False, "short")]
    assert [(e["w_from"], e["w_to"]) for e in nvda] == [(0.0, 0.1), (0.1, 0.2), (0.2, 0.0), (0.0, -0.1), (-0.1, 0.0)]
    amd = sorted(by(got["events"], book="megacap", symbol="AMD"), key=lambda e: e["date"])
    assert [e["kind"] for e in amd] == ["open", "reduce", "close"]
    assert all(e["price_kind"] == "official close" and e["status"] == "filled" for e in nvda + amd)
    assert amd[1]["usd"] == pytest.approx(0.10 * NAV0 * (1 - 0.30 * C)) and amd[1]["cost"] == pytest.approx(amd[1]["usd"] * C)
    eps = by(got["episodes"], book="megacap")
    assert sorted((e["symbol"], e["side"], e["status"]) for e in eps) == [
        ("AMD", "long", "closed"), ("NVDA", "long", "closed"), ("NVDA", "short", "closed")]
    # a result is stated once, on the final close of each position, and the three add up to the book's own change
    results = [e["result"] for e in nvda + amd if e["result"] is not None]
    assert len(results) == 3 and sum(results) == pytest.approx(nav - NAV0)
    assert sum(e["result"] for e in eps) == pytest.approx(by(got["books"], key="megacap")[0]["total"])
    assert all(e["result_kind"] == "realized" and e["mark_px"] is None for e in eps)
    assert by(got["books"], key="megacap")[0]["category"] == positions.EXPERIMENT
    # the model-trade reader carries the same list (one source: no second set of accounts)
    assert sum(len(e["changes"]) for e in model_trades.episodes(db)) == 8


def test_a_position_no_valid_decision_backs_is_carried_and_a_stale_book_says_so(env):
    db, root = env
    run_book(db, "megacap_ext", {"JPM": [200.0, 201.0, 202.0, 203.0]}, {"2026-11-16": [("JPM", 0.25)]})
    for d in DAYS[:3]:
        decision(root, "megacap_ext", d, {"JPM": 1})
        db.set_flag(f"done:megacap_ext:{d}", "1")
    decision(root, "megacap_ext", DAYS[3], {"JPM": 1}, live=False)             # written late, in batch mode
    later = datetime(2026, 11, 24, 3, 0, tzinfo=timezone.utc)                  # Mon 11-23 22:00 ET: two closes behind
    got = positions.build(db, later, root)
    (ep,) = by(got["episodes"], book="megacap_ext")
    assert ep["timeline"][-1]["state"] == "carried: no valid live decision that day (not a model call); no transaction"
    assert ep["timeline"][-1]["decision"] == "no valid live decision"
    assert ep["timeline"][2]["state"].startswith("renewed")
    flags = {f["k"]: f["t"] for f in ep["flags"]}
    assert flags["carried"].startswith("no valid live decision on 2026-11-19")
    assert flags["stale"] == "last marked at the 2026-11-19 close; the 2026-11-23 close is not booked yet"
    (book,) = by(got["books"], key="megacap_ext")
    assert book["stale"] == flags["stale"] and book["unbacked"] == "no live decision 11-19"
    assert ep["last_decision"] == "2026-11-19: no valid live decision"
    fresh = positions.build(db, NOW, root)                                      # the same book right after its mark
    assert by(fresh["books"], key="megacap_ext")[0]["stale"] is None


def test_a_missing_per_symbol_row_is_flagged_as_an_estimate_and_nothing_is_made_up(env):
    db, root = env
    run_book(db, "etf:B_6040", {"SPY": [700.0, 707.0, 714.0, 700.0]}, {"2026-11-16": [("SPY", 0.6)]},
             skip_leg=("2026-11-18", "SPY"))
    got = positions.build(db, NOW, root)
    (ep,) = by(got["episodes"], book="etf:B_6040")
    assert [f["k"] for f in ep["flags"]] == ["missing data"]
    assert [t["booked"] is None for t in ep["timeline"]] == [True, False, True, False]     # 11-18: blank, not a guess
    assert [t["state"] for t in ep["timeline"]][1:] == ["held; no transaction"] * 3 and ep["timeline"][1]["decision"] is None
    assert by(got["books"], key="etf:B_6040")[0]["category"] == positions.YARDSTICK


def test_an_order_waiting_for_its_fill_and_a_refused_order_are_never_shown_as_changes_the_book_made(env):
    db, root = env
    run_book(db, "megacap_overlay", {"MSFT": [400.0, 404.0, 408.0, 412.0]}, {"2026-11-16": [("MSFT", 0.25)]})
    order(db, "megacap_overlay", "MSFT", 0.0, "2026-11-20", None, status="scheduled")              # the 15:50 exit, not filled
    order(db, "megacap_overlay", "AAPL", -0.2, "2026-11-20", None, status="scheduled")             # a new short, not filled
    order(db, "megacap_overlay", "META", 0.1, "2026-11-17", None, status="void")
    got = positions.build(db, NOW, root)
    msft = by(got["episodes"], book="megacap_overlay", symbol="MSFT")[0]
    assert msft["status"] == "open" and [f["k"] for f in msft["flags"]] == ["waiting"]
    waiting = by(got["events"], status="waiting")
    assert sorted((e["symbol"], e["kind"], e["price"], e["usd"], e["cost"], e["price_kind"]) for e in waiting) == [
        ("AAPL", "open", None, None, None, "not booked yet"), ("MSFT", "close", None, None, None, "not booked yet")]
    aapl = by(got["episodes"], symbol="AAPL")[0]
    assert aapl["status"] == "waiting" and aapl["result"] is None and aapl["entry_px"] is None and aapl["alloc"] is None
    assert aapl["waiting_note"] == "fills at the 2026-11-20 close" and msft["waiting_note"] is None
    (void,) = by(got["events"], status="void")
    assert (void["symbol"], void["kind"], void["ep"], void["price"]) == ("META", "void", None, None)
    assert by(got["episodes"], symbol="META") == []                                        # a refused order held nothing


def test_an_exit_at_the_open_is_labelled_as_an_assumed_fill_at_the_opening_print(env):
    db, root = env
    run_book(db, "megacap", {"LLY": [900.0, 910.0, 905.0, 905.0]}, {"2026-11-16": [("LLY", 0.2)]})
    with db.tx() as c:                                    # replace the story: the holding was closed at the 11-18 open
        c.execute("DELETE FROM book_nav WHERE strategy='megacap' AND session='2026-11-19'")
        c.execute("DELETE FROM book_legs WHERE strategy='megacap' AND session='2026-11-19'")
    order(db, "megacap", "LLY", 0.0, "2026-11-18", 908.0, fill_at="open", source="recovery")
    got = positions.build(db, NOW, root)
    close = by(got["events"], book="megacap", kind="close")[0]
    assert close["price_kind"] == "opening-auction print (assumed fill)" and close["ts"] == "2026-11-18T09:30:00-05:00"
    assert close["source"] == "recovery" and close["price"] == 908.0
    ep = by(got["episodes"], book="megacap")[0]
    assert ep["closed_at"] == "2026-11-18T09:30:00-05:00" and "opening-auction print" in ep["provenance"][-1]


def fade_row(db, sid, symbol, session, status, entry, cover, net, est=(None, None), settled_at=None, weight=0.05):
    with db.tx() as c:
        c.execute("INSERT INTO fade_trades(id, symbol, session, alert_type, posted_at, channel, message_id, status, reason, "
                  "weight, est_entry, est_entry_at, est_exit, est_exit_at, entry_ts, entry, cover, cost_rt, gross, net, "
                  "settled_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sid, symbol, session, "new_high", f"{session}T15:00:00+00:00", "x", sid, status, "60 min", weight,
                   est[0], f"{session}T15:00:20+00:00", est[1], f"{session}T16:00:25+00:00",
                   f"{session} 15:00:00+00:00" if entry else None, entry, cover, 0.004 if entry else None,
                   (entry - cover) / entry if entry else None, net, settled_at, f"{session}T15:00:00+00:00"))


def test_alert_trades_are_an_open_and_a_close_each_with_the_books_own_dollars_and_the_live_estimate_beside(env):
    db, root = env
    fade_row(db, 1, "AAA", "2026-11-17", "settled", 10.0, 9.0, 0.091, est=(10.1, 9.2), settled_at="2026-11-18T01:40:00+00:00")
    fade_row(db, 2, "BBB", "2026-11-18", "settled", 5.0, 6.0, -0.209, est=(5.0, 5.9), settled_at="2026-11-19T01:40:00+00:00")
    fade_row(db, 3, "CCC", "2026-11-19", "est_closed", None, None, None, est=(4.0, 3.8))
    fade_row(db, 4, "EEE", "2026-11-19", "pending", None, None, None)                     # alerted, no entry yet
    db.decide("short", 2, "BBB", "pending", "open", "entered")
    with db.tx() as c:
        c.execute("INSERT INTO long_trades(id, fade_id, symbol, session, kind, status, weight, entry_ts, est_entry, est_exit, "
                  "net, created_at, entry, fill_ts, exit, exit_ts, exit_reason, gross, cost_rt, rules) VALUES "
                  "(1,2,'DDD','2026-11-18','L8','settled',0.1,'2026-11-18T16:00:00+00:00',2.0,2.2,0.09,"
                  "'2026-11-18T16:00:00+00:00',2.0,'2026-11-18T16:00:00+00:00',2.2,'2026-11-18T16:20:00+00:00','target',0.1,0.01,'B1')")
    got = positions.build(db, NOW, root)
    f = {b["key"]: b for b in got["books"]}
    assert f["fade"]["value"] == pytest.approx(fade.nav(db)) and f["long"]["value"] == pytest.approx(long_book.nav(db))
    assert f["fade"]["category"] == f["long"]["category"] == positions.TRADING and f["scan"]["category"] == positions.EXPERIMENT
    eps = {e["id"]: e for e in got["episodes"]}
    a, b, c3 = eps["fade:1"], eps["fade:2"], eps["fade:3"]
    assert a["result"] == pytest.approx(NAV0 * 0.05 * 0.091) and b["result"] == pytest.approx((NAV0 + a["result"]) * 0.05 * -0.209)
    assert a["result"] + b["result"] == pytest.approx(f["fade"]["total"])                 # along the book, as fade.nav
    assert a["result_kind"] == "realized (official)" and (a["entry_px"], a["exit_px"]) == (10.0, 9.0)
    assert a["live"]["entry"] == 10.1 and a["live"]["exit"] == 9.2                         # the estimate, shown beside
    assert c3["result_kind"] == "live estimate" and [x["k"] for x in c3["flags"]] == ["estimate"] and c3["status"] == "closed"
    assert [e["status"] for e in by(got["events"], ep="fade:3")] == ["estimate", "estimate"]
    # owner 2026-12-07: a paper entry is a reference price and a live exit an estimate; neither is worded as a fill
    assert [e["price_kind"] for e in sorted(by(got["events"], ep="fade:3"), key=lambda e: e["id"])][0] == \
        "paper short reference (live estimate)"
    assert [e["price_kind"] for e in sorted(by(got["events"], ep="fade:3"), key=lambda e: e["id"])][1].startswith(
        "estimated cover (live estimate)")
    wait = eps["fade:4"]                                   # review 2026-12-05: not a held position with blank numbers
    assert wait["status"] == "waiting" and wait["result"] is None and wait["alloc"] is None and wait["entry_px"] is None
    assert [(e["status"], e["price"], e["usd"]) for e in by(got["events"], ep="fade:4")] == [("waiting", None, None)]
    assert wait["waiting_note"].startswith("waiting for its entry") and [x["k"] for x in wait["flags"]] == ["waiting"]
    assert [(e["kind"], e["price"], e["price_kind"]) for e in sorted(by(got["events"], ep="fade:1"), key=lambda e: e["id"])] == [
        ("open", 10.0, "settled replay (official bars)"), ("close", 9.0, "settled replay (official bars); 60 min")]
    assert b["timeline"] and b["timeline"][0]["text"] == "pending -> open: entered" and a["timeline"] == []
    d = eps["long:1"]
    assert d["side"] == "long" and d["result"] == pytest.approx(NAV0 * 0.1 * 0.09) and "rules: B1" in d["provenance"]
    assert got["events"][0]["date"] >= got["events"][-1]["date"]                           # newest first


def test_one_unreadable_section_is_named_on_the_page_and_the_rest_still_builds(env, monkeypatch):
    db, root = env
    run_book(db, "tom", {"SPY": [700.0, 707.0, 714.0, 721.0]}, {"2026-11-16": [("SPY", 1.0)], "2026-11-19": [("SPY", 0.0)]})
    monkeypatch.setattr(positions, "alerts", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    got = positions.build(db, NOW, root)
    assert got["errors"] == ["the alert books could not be read for this build"]
    (tom,) = got["books"]
    assert tom["name"] == "Turn-of-month SPY" and tom["category"] == positions.TRADING and tom["holdings"] == {}
    assert [e["kind"] for e in sorted(got["events"], key=lambda e: e["date"])] == ["open", "close"]
    html = books_page.render(got)
    assert "the alert books could not be read for this build" in html and html.startswith("<!doctype html>")


def test_an_empty_ledger_builds_an_empty_page(env):
    db, root = env
    got = positions.build(db, NOW, root)
    assert got["errors"] == [] and got["episodes"] == [] and got["events"] == []
    assert [b["key"] for b in got["books"]] == ["fade", "long", "scan"] and all(b["value"] == NAV0 for b in got["books"])


def test_the_execution_models_line_is_shown_beside_the_settled_result_and_a_bad_ledger_is_just_no_line(env):
    """Owner 2026-12-05: reconcile live estimates, the settled replay and the execution model. Each trade carries the
    model's own line; nothing is replaced, pooled or chosen, and hostile or broken ledger bytes are skipped."""
    db, root = env
    fade_row(db, 1, "AAA", "2026-11-17", "settled", 10.0, 9.0, 0.091, est=(10.1, 9.2), settled_at="2026-11-18T01:40:00+00:00")
    fade_row(db, 2, "BBB", "2026-11-18", "settled", 5.0, 6.0, -0.209, est=(5.0, 5.9), settled_at="2026-11-19T01:40:00+00:00")
    fade_row(db, 3, "CCC", "2026-11-19", "est_closed", None, None, None, est=(4.0, 3.8))
    led = root / "exec_model"
    led.mkdir()
    good = {"book": "short", "id": 1, "label": "MODELED", "flags": ["thin"], "written_at": "2026-11-18T02:25:00+00:00",
            "model": {"status": "ok", "net": 0.07, "gross": 0.08, "entry": 9.95, "exit": 9.1,
                      "entry_at": "2026-11-17T15:00:21+00:00", "exit_at": "2026-11-17T16:00:21+00:00"}}
    (led / "ledger.jsonl").write_text("\n".join([
        json.dumps({**good, "label": "UNRESOLVED", "model": {**good["model"], "net": 0.01}}),     # an older line: replaced
        json.dumps(good), "{not json", json.dumps([1, 2]), json.dumps({"book": "short", "id": 2}),
        json.dumps({**good, "id": 2, "label": "<b>EVIL</b>"}), json.dumps({**good, "id": True}),
        json.dumps({**good, "book": "long", "id": 3, "model": "x"}),
        json.dumps({**good, "id": 3, "label": "NO TRADE", "model": {"status": "no_trade", "net": float("nan")}})]))
    got = positions.build(db, NOW, root)
    eps = {e["id"]: e for e in got["episodes"]}
    m = eps["fade:1"]["model"]
    assert (m["label"], m["net"], m["entry"], m["exit"], m["flags"]) == ("MODELED", 0.07, 9.95, 9.1, ["thin"])
    assert m["entry_at"] == "2026-11-17T10:00:21-05:00" and "an estimate" in m["means"]
    assert eps["fade:1"]["result"] == pytest.approx(NAV0 * 0.05 * 0.091)             # the booked result is untouched
    assert eps["fade:2"]["model"] is None                                            # only unusable lines: no line
    assert eps["fade:3"]["model"] is None                                            # not settled: never modeled here
    assert positions.exec_model(root / "nowhere") == {}
    (led / "ledger.jsonl").write_text("x" * (positions.MAX_LEDGER_BYTES + 1))
    assert positions.exec_model(root) == {} and positions.build(db, NOW, root)["errors"] == []


def test_a_trade_booked_late_keeps_the_dollars_the_book_booked_and_says_both_amounts(env):
    """Owner 2026-12-05: the Fade Tape card and the book differed by about $43 on 2026-11-05. The source: one short of
    that day (NTCL) was restated on 11-20, so the book booked its loss on its value THEN, while the card used the
    book's value before 11-05. One function now gives both pages the booked figure, and a late booking says so."""
    db, root = env
    fade_row(db, 1, "AAA", "2026-11-04", "settled", 10.0, 9.0, 0.10, settled_at="2026-11-05T01:40:00+00:00")
    fade_row(db, 3, "CCC", "2026-11-06", "settled", 10.0, 12.0, -0.20, settled_at="2026-11-07T01:40:00+00:00")
    fade_row(db, 2, "NTCL", "2026-11-05", "settled", 10.0, 12.1, -0.21, settled_at="2026-11-20T01:40:00+00:00")   # restated
    got = positions.booked(db, "fade_trades")
    v1 = NAV0 * (1 + 0.05 * 0.10)
    v3 = v1 * (1 + 0.05 * -0.20)
    assert [got[i]["late"] for i in (1, 3, 2)] == [False, False, True] and got[1]["note"] is None
    assert got[2]["base"] == pytest.approx(v3) and got[2]["usd"] == pytest.approx(v3 * 0.05 * -0.21)   # on the value then
    on_its_day = v1 * 0.05 * -0.21
    assert got[2]["note"] == (f"booked late (2026-11-19 20:40 ET), after trades of later sessions: -${-got[2]['usd']:,.2f} on the "
                              f"book's value then (${v3:,.2f}). On the book's value before its own day (${v1:,.2f}) the same "
                              f"result is -${-on_its_day:,.2f}, ${abs(got[2]['usd'] - on_its_day):,.2f} apart")
    assert NAV0 + sum(x["usd"] for x in got.values()) == pytest.approx(fade.nav(db))       # adds up to the book, exactly
    page = positions.build(db, NOW, root)
    ep = {e["id"]: e for e in page["episodes"]}["fade:2"]
    assert ep["result"] == pytest.approx(got[2]["usd"]) and [f["k"] for f in ep["flags"]] == ["booked late"]
    assert got[2]["note"] in ep["provenance"]
    # 2026-12-05 (owner): the detail tells apart the trade date, the booking time, the booked dollars and the
    # reconstructed comparison; a trade booked in its own order has no comparison and nothing is made up for it
    bk = ep["booking"]
    assert bk["session"] == "2026-11-05" and bk["booked_at"] == "2026-11-19T20:40:00-05:00" and bk["late"] is True
    assert bk["usd"] == pytest.approx(got[2]["usd"]) and bk["base"] == pytest.approx(v3) and bk["weight"] == 0.05
    assert bk["alt_base"] == pytest.approx(v1) and bk["alt_usd"] == pytest.approx(on_its_day)
    first = {e["id"]: e for e in page["episodes"]}["fade:1"]["booking"]
    assert first["late"] is False and first["alt_usd"] is None and first["alt_base"] is None
    assert first["session"] == "2026-11-04" and first["booked_at"] == "2026-11-04T20:40:00-05:00"
    # the Fade Tape card takes the same figure (it used the book's value before the trade's day)
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import trade_charts

    row = {"id": 2, "status": "settled", "session": "2026-11-05", "weight": 0.05, "net": -0.21, "symbol": "NTCL"}
    assert trade_charts.dollars(row, db, got) == pytest.approx(got[2]["usd"])
    assert trade_charts.dollars(row, db) == pytest.approx(on_its_day)                      # the old figure, for the record
    assert trade_charts.dollars({**row, "status": "est_closed", "id": 9}, db, got) == pytest.approx(on_its_day)   # an estimate: as before


def test_the_headline_table_lists_each_counted_book_on_its_own_and_never_a_measured_one(env):
    db, root = env
    run_book(db, "tom", {"SPY": [700.0, 707.0, 714.0, 721.0]}, {"2026-11-16": [("SPY", 1.0)]})
    run_book(db, "megacap_long", {"WMT": [100.0, 102.0, 101.0, 104.0]}, {"2026-11-17": [("WMT", 0.05)]})
    run_book(db, "megacap", {"NVDA": [100.0, 110.0, 99.0, 90.0]}, {"2026-11-16": [("NVDA", 0.2)]})
    run_book(db, "etf:B_6040", {"SPY": [700.0, 707.0, 714.0, 721.0]}, {"2026-11-16": [("SPY", 0.6)]})
    fade_row(db, 1, "AAA", "2026-11-18", "settled", 10.0, 9.0, 0.10, settled_at="2026-11-19T01:40:00+00:00")
    got = positions.build(db, NOW, root)
    books = {b["key"]: b for b in got["books"]}
    assert [books[k]["headline"] for k in ("tom", "megacap_long", "fade", "megacap", "etf:B_6040")] == [True, True, True, False, False]
    assert books["tom"]["category"] == positions.TRADING and [s[0] for s in books["tom"]["series"]] == list(DAYS)
    assert books["tom"]["series"][-1][1] == pytest.approx(books["tom"]["value"])
    rows = {r["session"]: r for r in got["headline"]}
    assert list(rows) == list(DAYS)
    assert set(rows["2026-11-18"]["parts"]) == {"tom", "megacap_long", "fade"}             # never megacap or the ETF book
    assert rows["2026-11-18"]["parts"]["fade"] == pytest.approx(NAV0 * 0.05 * 0.10)
    assert rows["2026-11-18"]["parts"]["tom"] == pytest.approx(books["tom"]["series"][2][2])
    assert all(r["total"] == pytest.approx(sum(r["parts"].values())) for r in got["headline"])
    assert "fade" not in rows["2026-11-17"]["parts"]                                       # no figure that day: absent, not zero


def test_the_overview_groups_the_books_in_the_fixed_order_and_ranks_the_simulated_strategies(env):
    """Owner brief 2026-12-18 (W2): the page is the overview of the whole system. The six sections are in a fixed
    order, each book carries its section group and status registry, and the simulated strategies are ordered by
    their registry rank (tom, megacap_long, fade, long), not alphabetically."""
    db, root = env
    run_book(db, "tom", {"SPY": [700.0, 707.0, 714.0, 721.0]}, {"2026-11-16": [("SPY", 1.0)]})
    run_book(db, "megacap_long", {"WMT": [100.0, 102.0, 101.0, 104.0]}, {"2026-11-16": [("WMT", 0.05)]})
    run_book(db, "megacap", {"NVDA": [100.0, 110.0, 99.0, 90.0]}, {"2026-11-16": [("NVDA", 0.2)]})
    run_book(db, "etf:B_6040", {"SPY": [700.0, 707.0, 714.0, 721.0]}, {"2026-11-16": [("SPY", 0.6)]})
    fade_row(db, 1, "AAA", "2026-11-18", "settled", 10.0, 9.0, 0.10, settled_at="2026-11-19T01:40:00+00:00")
    got = positions.build(db, NOW, root)
    assert [g["id"] for g in got["groups"]] == [
        "live_broker", "pilot_paper", "simulated", "options", "research", "yardsticks"]
    groups = {b["key"]: b["group"] for b in got["books"]}
    assert groups["tom"] == groups["megacap_long"] == groups["fade"] == groups["long"] == "simulated"
    assert groups["megacap"] == groups["scan"] == "research" and groups["etf:B_6040"] == "yardsticks"
    simulated = [b["key"] for b in got["books"] if b["group"] == "simulated"]
    assert simulated == ["tom", "megacap_long", "fade", "long"]                 # by registry rank, not by name
    # the three file- / database-backed sections are present and, with nothing written, degrade in words
    # 2026-12-19 (owner brief #69): the machinery drill is its own sub-block, read from its own file
    assert got["options"] == {"present": False, "missing": "no options book file yet",
                              "drill": {"present": False, "missing": "no drill has run yet"}}
    assert got["pilot_paper"] == {"present": False, "missing": "not running yet"}
    assert got["live_broker"]["none"] is True and "Real order submission is switched off" in got["live_broker"]["message"]
    # every book carries its status registry and a realized / unrealized split that adds to the book's total
    for b in got["books"]:
        assert b["registry"] and set(b["registry"]) == {"rank", "status", "evidence", "next", "limits"}
        if b["split"]:
            assert b["realized"] + b["unrealized"] == pytest.approx(b["total"])


def test_the_headline_total_is_the_sum_of_parts_and_the_not_added_block_is_never_summed(env):
    db, root = env
    run_book(db, "tom", {"SPY": [700.0, 707.0, 714.0, 721.0]}, {"2026-11-16": [("SPY", 1.0)]})
    run_book(db, "megacap", {"NVDA": [100.0, 110.0, 99.0, 90.0]}, {"2026-11-16": [("NVDA", 0.2)]})
    run_book(db, "etf:B_6040", {"SPY": [700.0, 707.0, 714.0, 721.0]}, {"2026-11-16": [("SPY", 0.6)]})
    got = positions.build(db, NOW, root)
    for r in got["headline"]:
        assert r["total"] == pytest.approx(sum(r["parts"].values()))            # total is the sum of its parts, nothing else
    ex = got["headline_extra"]
    assert "tom" in ex["cumulative"] and "megacap" not in ex["cumulative"]       # cumulative: only headline books
    na = {b["key"] for b in ex["not_added"]}
    assert na == {"megacap", "etf:B_6040"}                                       # measurement + yardstick, never summed
    assert all(set(b) == {"key", "name", "group", "day", "total"} for b in ex["not_added"])


def test_the_renamed_megacap_book_never_says_long_calls_anywhere_user_facing(env):
    db, root = env
    run_book(db, "megacap_long", {"WMT": [100.0, 102.0, 101.0, 104.0]}, {"2026-11-16": [("WMT", 0.05)]})
    got = positions.build(db, NOW, root)
    (book,) = by(got["books"], key="megacap_long")
    assert book["name"] == "Megacap long stock picks (21 names)" and "no option contract is involved" in book["instrument"]
    html = books_page.render(got)
    # the words "long calls" appear nowhere on the page (2026-12-18: the registry's motivation clause said "its long
    # calls averaged"; on a page with an Options section that reads as option contracts, so it says "long picks").
    assert "Megacap long calls" not in html and "megacap long calls" not in html
    assert "Megacap long stock picks (21 names)" in html
    assert "long calls" not in html.lower() and "its long picks averaged" in html
    from sgt.ops import digest
    assert digest.name("megacap_long") == "megacap long stock picks" and digest.TRADING == "long stock picks"


def test_an_order_label_stored_under_the_old_name_is_shown_under_the_new_one_and_the_stored_row_is_untouched(env):
    """2026-12-18, seen on the deployed page: history rows carried the STORED order label "megacap long calls 12-17" (written
    before the rename). The page says what the book holds; the stored row stays as written."""
    db, root = env
    run_book(db, "megacap_long", {"WMT": [100.0, 102.0, 101.0, 104.0]}, {"2026-11-16": [("WMT", 0.05)], "2026-11-18": [("WMT", 0.0)]})
    with db.tx() as c:
        c.execute("UPDATE book_orders SET label = 'megacap long calls ' || substr(fill_session, 6) WHERE strategy = 'megacap_long'")
    got = positions.build(db, NOW, root)
    labels = {e["label"] for e in got["events"] if e["book"] == "megacap_long"}
    assert labels == {"megacap long stock picks 11-16", "megacap long stock picks 11-18"}
    assert "long calls" not in books_page.render(got).lower()
    with db.read() as c:
        stored = {r[0] for r in c.execute("SELECT label FROM book_orders WHERE strategy = 'megacap_long'")}
    assert stored == {"megacap long calls 11-16", "megacap long calls 11-18"}                 # the record is not rewritten
    assert positions._shown_label("megacap 11-16") == "megacap 11-16" and positions._shown_label(None) is None


def test_every_book_shows_its_own_simulated_capital_its_return_on_it_and_no_combined_account(env):
    """Owner 2026-12-05: "show each book's allocated capital alongside its dollar P&L and percentage return. Make clear
    that the combined headline sums separate simulated books" and "for turn-of-month SPY, display the current $100,000
    simulated allocation and distinguish the $2,000 pilot design. Do not silently resize it"."""
    db, root = env
    with db.tx() as c:                               # marks only: holdings as the book wrote them, no order needed here
        for strat, d, v, r, h in (("tom", "2026-11-16", 100_000.0, 0.0, {"SPY": 1.0}), ("tom", "2026-11-17", 100_600.0, 0.006, {"SPY": 1.0}),
                                  ("tom", "2026-11-18", 100_600.0, 0.0, {}),
                                  ("megacap_long", "2026-11-18", 99_900.0, -0.001, {"AAPL": 0.048, "MSFT": 0.25})):
            c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)", (strat, d, v, r, json.dumps(h)))
    fade_row(db, 1, "AAA", "2026-11-04", "settled", 10.0, 9.0, 0.10, settled_at="2026-11-05T01:40:00+00:00")
    fade_row(db, 2, "BBB", "2026-11-05", "settled", 10.0, 9.0, 0.10, settled_at="2026-11-06T01:40:00+00:00", weight=0.0125)
    page = positions.build(db, NOW, root)
    books = {b["key"]: b for b in page["books"]}
    assert {b["capital"] for b in books.values()} == {NAV0}                         # each its own; nothing is resized
    for b in books.values():                                                        # return = its dollars on its own capital
        assert b["ret"] == pytest.approx(b["total"] / b["capital"]) and b["value"] == pytest.approx(b["capital"] + b["total"])
    tom = books["tom"]
    assert tom["total"] == pytest.approx(600.0) and tom["ret"] == pytest.approx(0.006)
    assert tom["pilot"]["usd"] == 2000.0 and "not enabled" in tom["pilot"]["note"] and "never resized" in tom["pilot"]["note"]
    assert tom["use"] == {"kind": "holdings", "now": 0.0, "peak": 1.0, "largest": 1.0}   # read from its marks
    assert books["megacap_long"]["pilot"] is None
    assert books["megacap_long"]["use"] == {"kind": "holdings", "now": pytest.approx(0.298), "peak": pytest.approx(0.298),
                                            "largest": 0.25}
    assert books["fade"]["use"] == {"kind": "per trade", "n": 2, "low": 0.0125, "high": 0.05, "last": 0.0125}
    assert books["long"]["use"] == {"kind": "per trade", "n": 0, "low": None, "high": None, "last": None}
    cap = page["capital"]
    assert cap["each"] == NAV0 and cap["combined_account"] is False
    assert "not the return of one shared account" in cap["note"] and "no combined percentage" in cap["note"]
    assert not any(k in page for k in ("combined", "total_capital", "combined_return"))   # nothing pooled is computed
