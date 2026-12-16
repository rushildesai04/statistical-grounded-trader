"""evidence-collector-v1 (owner 2026-12-15: "Use an event-triggered collector or bounded queue ... Reuse existing
observations ... Never silently backfill an earlier evidence pack ... Store collected evidence, not generated
explanations or future outcomes ... Test delayed messages, duplicate alerts, stale quotes, unavailable sources,
restart recovery, queue overload, and evidence arriving after the cutoff.").

The collector reads the ops database read-only and writes lines stamped with when IT first saw each observation."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from sgt.evidence import collector as ec
from sgt.fast import fade
from sgt.ops import approvals as ap
from sgt.ops.store import OpsStore

T0 = datetime(2026, 12, 16, 15, 0, 0, tzinfo=timezone.utc)      # 10:00 ET of a session: an alert's receipt
HEADLINE = "ABC prices $5M registered direct offering"


def at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


class Clock:
    def __init__(self):
        self.now = at(-60)

    def __call__(self):
        return self.now


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(ec, "LOOK_GAP_S", 10.0**9)        # these tests step the clock in jumps; the gap rule has its own
    db = OpsStore(tmp_path / "reports" / "ops" / "ops.db")
    ap.arm(db, T0)
    clock = Clock()
    root = tmp_path / "reports" / "evidence"
    c = ec.Collector(root, db.path, clock)
    c.poll()                                              # the first start ever: the record begins here
    return db, c, clock, root


def alert(db, sym, msg, received=0.0, posted=None, kind="volume_spike"):
    posted = at(received - 6) if posted is None else posted
    return fade.on_alert(db, fade.LiveAlert(sym, kind, posted, "-100123", msg, None, via="push"), now=at(received))


def step(c, clock, s):
    clock.now = at(s)
    c.poll()


def setcols(db, sym, **cols):
    with db.tx() as k:
        k.execute(f"UPDATE fade_trades SET {', '.join(f'{x}=?' for x in cols)} WHERE symbol=?", (*cols.values(), sym))


def record(root):
    return ec.lines(root)


def kinds(root, kind, **match):
    return [x for x in record(root) if x["kind"] == kind and all(x.get(k) == v for k, v in match.items())]


def test_the_record_begins_at_the_first_start_and_never_reaches_back(tmp_path):
    db = OpsStore(tmp_path / "reports" / "ops" / "ops.db")
    ap.arm(db, T0)
    alert(db, "OLD", 1, received=-300)                    # handled before the collector ever ran
    clock, root = Clock(), tmp_path / "reports" / "evidence"
    c = ec.Collector(root, db.path, clock)
    c.poll()
    step(c, clock, 5)
    assert kinds(root, "event") == [] and kinds(root, "obs") == []
    note, = kinds(root, "note")
    assert "the record starts here" in note["note"] and note["after_rowid"] == 1 and c.cursor == 1


def test_an_alert_is_seen_within_a_poll_and_each_observation_is_stamped_when_it_first_appeared(world):
    db, c, clock, root = world
    alert(db, "ABC", 7)
    step(c, clock, 0.8)
    ev, = kinds(root, "event")
    assert ev["event"] == "7:ABC:volume_spike" and ev["watch"] == ec.WATCHED and ev["intake_status"] == "pending"
    assert (ev["received_at"], ev["receipt_delay_s"], ev["seen_after_receipt_s"]) == (at(0).isoformat(), 6.0, 0.8)
    assert "channel" not in ev and "-100123" not in json.dumps(record(root))      # the channel is never copied
    base = kinds(root, "obs")
    assert {x["source"] for x in base} == {"book_decision", "feed"} and all(x["baseline"] for x in base)
    # the borrow list is stamped by the book 4 s after the alert; the context read lands at 14 s
    setcols(db, "ABC", ib_avail=150000, ib_fee=85.9, ib_snap="2026-12-16", ib_read_at=at(3.9).isoformat())
    step(c, clock, 4.5)
    setcols(db, "ABC", ctx_at=at(14.2).isoformat(), ctx_note="read: news, filings; no answer: social, reddit",
            ctx_news_own=1, ctx_news_earn=0, ctx_head=HEADLINE, news_kind="OFFERING", filing_dilution=1, filing_form="424B5",
            ctx_meta=json.dumps({"rule": "ctx-meta-v1 2026-12-15", "asked_at": at(12).isoformat(), "sources": {
                "news": {"answered": True, "seconds": 0.21, "news": {"items": [{"created_at": at(-900).isoformat()}]}}}}))
    step(c, clock, 14.9)
    borrow, = kinds(root, "obs", source="borrow")
    ctx, = kinds(root, "obs", source="context")
    assert (borrow["at"], borrow["after_receipt_s"], borrow["baseline"], borrow["system_at"]) == \
        (at(4.5).isoformat(), 4.5, False, at(3.9).isoformat())
    assert (ctx["after_receipt_s"], ctx["system_at"]) == (14.9, at(14.2).isoformat())
    assert ctx["values"]["ctx_head"] == {"chars": len(HEADLINE), "sha256_16": ctx["values"]["ctx_head"]["sha256_16"]}
    assert ctx["values"]["ctx_meta"]["sources"]["news"]["news"]["items"][0]["created_at"] == at(-900).isoformat()
    assert "no answer: social, reddit" in ctx["values"]["ctx_note"]                # an unavailable source is on the record
    assert HEADLINE not in (root / "obs.2026-12-16.jsonl").read_text()             # vendor text is not copied
    step(c, clock, 16)                                    # nothing changed: nothing is written
    assert len(kinds(root, "obs")) == 4


def test_a_pack_holds_only_what_had_been_seen_by_its_deadline_and_is_never_stored(world):
    db, c, clock, root = world
    alert(db, "ABC", 7)
    step(c, clock, 1)
    setcols(db, "ABC", beta=1.2)
    step(c, clock, 9)
    setcols(db, "ABC", news_own=1, news_earn=0, news_head=HEADLINE)       # the story is found 45 s after the alert
    step(c, clock, 45)
    early = ec.pack(record(root), "7:ABC:volume_spike", at(20))
    assert set(early["available"]) == {"book_decision", "feed", "beta"}
    assert early["not_available_at_the_deadline"] == ["borrow", "context", "news_gate", "quote"]   # one list: whether
    assert "first_seen_after_the_deadline" not in early and early["usable"] is True      # one turned up later is not said
    late = ec.pack(record(root), "7:ABC:volume_spike", at(60))
    assert "news_gate" in late["available"] and late["available"]["news_gate"]["after_receipt_s"] == 45.0
    assert sorted(p.name for p in root.iterdir()) == ["cursor.json", "obs.2026-12-16.jsonl", "status.json"]   # no pack file


def test_the_watch_ends_and_what_arrives_after_it_is_not_in_the_record(world):
    db, c, clock, root = world
    alert(db, "ABC", 7)
    step(c, clock, 1)
    step(c, clock, ec.WATCH_S + 1)
    close, = kinds(root, "close")
    assert close["why"] == "the watch window ended" and close["sources_seen"] == ["book_decision", "feed"]
    assert set(close["never_seen"]) == {"beta", "borrow", "context", "news_gate", "quote"} and c.active == {}
    n = len(record(root))
    setcols(db, "ABC", beta=2.0, ctx_at=at(900).isoformat())
    step(c, clock, ec.WATCH_S + 30)
    assert len(record(root)) == n


def test_no_outcome_is_ever_recorded(world):
    db, c, clock, root = world
    alert(db, "ABC", 7)
    step(c, clock, 1)
    setcols(db, "ABC", status="open", est_entry=10.0, est_entry_at=at(64).isoformat(), est_print_at=at(61).isoformat(),
            entry_look=json.dumps({"rule": "entry-look-v2 2026-12-15", "decided_after_start_s": 2.1}))
    step(c, clock, 65)
    setcols(db, "ABC", status="est_closed", reason="stop", est_last=12.5, est_exit=12.5, est_exit_at=at(300).isoformat(),
            net=-0.26, gross=-0.25, stop_look="{}")
    step(c, clock, 301)
    text = (root / "obs.2026-12-16.jsonl").read_text()
    for word in ("est_exit", "est_last", '"net"', "gross", "stop_look", "12.5", "-0.26", "est_closed", '"stop"'):
        assert word not in text                           # a short stopped inside the watch: how it ended is not written
    assert kinds(root, "close") == [] and len(c.active) == 1          # no line, and no early close, marks the stop
    assert [x["values"]["status"] for x in kinds(root, "obs", source="book_decision")] == ["pending", "open"]
    setcols(db, "ABC", beta=9.9, status="settled", reason="settled by the replay")
    step(c, clock, 400)                                   # a source that lands late is still recorded, as for an open trade
    assert [x["values"]["beta"] for x in kinds(root, "obs", source="beta")] == [9.9]
    assert len(kinds(root, "obs", source="book_decision")) == 2 and "settled" not in (root / "obs.2026-12-16.jsonl").read_text()
    step(c, clock, ec.WATCH_S + 1)
    close, = kinds(root, "close")                         # the ordinary close, at the ordinary time
    assert (close["why"], close["watched_s"]) == ("the watch window ended", ec.WATCH_S)
    stopped = json.dumps(close, sort_keys=True)
    # the same alert on a second book that never stopped out closes with the very same line
    assert "closed" not in stopped and "stop" not in stopped
    banned = ("exit", "net", "gross", "settle", "est_last", "stop_look", "weight", "pnl", "official")
    assert not [col for cols in ec.GROUPS.values() for col in cols if any(b in col for b in banned)]
    quote, = kinds(root, "obs", source="quote")           # the print the entry used, its time and the decision's
    assert quote["values"]["est_print_at"] == at(61).isoformat() and quote["system_at"] == at(64).isoformat()
    assert quote["values"]["entry_look"]["decided_after_start_s"] == 2.1


def test_a_delayed_message_and_a_duplicate_alert_are_recorded_with_the_books_own_reason(world):
    db, c, clock, root = world
    alert(db, "LATE", 1, received=0, posted=at(-400))     # reached us 400 s after it was posted
    alert(db, "ABC", 2, received=1)
    alert(db, "ABC", 3, received=2, kind="new_high")      # a second alert of the same stock that day
    alert(db, "ABC", 2, received=3)                       # the very same alert delivered again
    alert(db, "ZZZ", 4, received=3, kind="not_a_tested_kind")
    step(c, clock, 3.5)
    ev = {x["event"]: x for x in kinds(root, "event")}
    assert len(ev) == 4                                   # one line per alert on record: the redelivery adds none
    assert (ev["1:LATE:volume_spike"]["intake_status"], ev["1:LATE:volume_spike"]["intake_reason"]) == ("skipped", "alert received late")
    assert ev["1:LATE:volume_spike"]["receipt_delay_s"] == 400.0 and ev["1:LATE:volume_spike"]["watch"] == ec.WATCHED
    assert ev["3:ABC:new_high"]["intake_status"] == "duplicate" and ev["3:ABC:new_high"]["watch"] == ec.NO_ROW
    assert ev["4:ZZZ:not_a_tested_kind"]["watch"] == ec.NO_ROW and ev["4:ZZZ:not_a_tested_kind"]["intake_status"] == "none"
    step(c, clock, 5)
    assert len(kinds(root, "event")) == 4 and c.today["alerts"] == 4 and c.today["watched"] == 2 and c.today["no_row"] == 2


def test_a_restart_never_collects_what_it_missed_and_says_so(world, tmp_path):
    db, c, clock, root = world
    alert(db, "ONE", 1)
    step(c, clock, 1)
    c.write_status()
    # the process is gone from 1 s to 1000 s; two alerts arrive, one long before it is back and one just before
    alert(db, "GONE", 2, received=100)
    setcols(db, "GONE", beta=1.1)
    alert(db, "JUST", 3, received=990)
    setcols(db, "JUST", beta=2.2)
    clock.now = at(1000)
    again = ec.Collector(root, db.path, clock)
    assert again.cursor == c.cursor and again.today["alerts"] == 1        # its place and the day's counts are the file's
    again.poll()
    ev = {x["event"]: x for x in kinds(root, "event")}
    assert ev["2:GONE:volume_spike"]["watch"] == ec.MISSED and not kinds(root, "obs", event="2:GONE:volume_spike")
    assert ev["3:JUST:volume_spike"]["watch"] == ec.LATE and ev["3:JUST:volume_spike"]["seen_after_receipt_s"] == 10.0
    beta, = kinds(root, "obs", event="3:JUST:volume_spike", source="beta")
    assert beta["baseline"] is True and beta["after_receipt_s"] == 10.0   # stamped when WE saw it, never earlier
    assert len(kinds(root, "event")) == 3 and again.today["not_collected"] == 1
    assert "1:ONE:volume_spike" not in again.active                         # its watch was lost with the process...
    cut, = kinds(root, "close", event="1:ONE:volume_spike")                 # ...and the record says so
    assert cut["why"] == ec.CUT_SHORT and kinds(root, "note")[-1]["watches_cut_short"] == 1
    assert ec.report(record(root))["watches_cut_short"] == 1
    third = ec.Collector(root, db.path, clock)                              # a second restart closes JUST, not ONE again
    assert len(kinds(root, "close", event="1:ONE:volume_spike")) == 1 and third.today["not_collected"] == 1
    assert len(kinds(root, "close", event="3:JUST:volume_spike")) == 1


def test_a_long_absence_is_one_gap_line_not_a_replay(world, monkeypatch):
    db, c, clock, root = world
    monkeypatch.setattr(ec, "MAX_CATCH_UP", 3)
    for i in range(6):
        alert(db, f"S{i}", 10 + i, received=10 + i)
    alert(db, "NOW", 99, received=5000)
    step(c, clock, 5001)
    gap, = kinds(root, "gap")
    assert (gap["alerts"], gap["reason"]) == (6, ec.MISSED) and c.today["not_collected"] == 6
    assert [x["event"] for x in kinds(root, "event")] == ["99:NOW:volume_spike"]
    c.write_status()
    again = ec.Collector(root, db.path, clock)            # a restart keeps the count: it is rebuilt from the file
    assert again.today["not_collected"] == 6
    again.write_status()
    line, = ec.report_line(root, clock.now)
    assert line.startswith("⚠️") and "6 not collected" in line and "1 watches cut short by a restart" in line


def test_at_capacity_an_alert_is_recorded_as_not_watched_and_the_watched_ones_are_untouched(world, monkeypatch):
    db, c, clock, root = world
    monkeypatch.setattr(ec, "MAX_ACTIVE", 2)
    for i in range(4):
        alert(db, f"S{i}", 10 + i)
    step(c, clock, 1)
    assert [x["watch"] for x in kinds(root, "event")] == [ec.WATCHED, ec.WATCHED, ec.FULL, ec.FULL]
    assert len(c.active) == 2 and c.today["at_capacity"] == 2
    setcols(db, "S3", beta=1.0)
    setcols(db, "S0", beta=1.0)
    step(c, clock, 3)
    assert [x["event"] for x in kinds(root, "obs", source="beta")] == ["10:S0:volume_spike"]


def test_off_reads_nothing_and_what_arrived_meanwhile_is_never_collected(world):
    db, c, clock, root = world
    alert(db, "ONE", 1)
    step(c, clock, 1)
    (root / ec.OFF_NAME).write_text("")
    polls = c.polls
    c.db_path = root / "nowhere.db"                       # prove nothing is read while off: this path would fail
    alert(db, "TWO", 2, received=5)
    for s in (2, 3, 4, 6):
        step(c, clock, s)
    assert c.poll_errors == 0 and c.polls == polls + 4 and c.active == {} and c.status()["state"] == "off"
    assert kinds(root, "close")[0]["why"] == "the collector was switched off"
    (root / ec.OFF_NAME).unlink()
    c.db_path = db.path
    step(c, clock, 8)                                     # TWO is 3 s old and inside its window, and still not collected
    alert(db, "THREE", 3, received=9)
    step(c, clock, 9.5)
    gap, = kinds(root, "gap")
    assert gap["alerts"] == 1 and [x["event"] for x in kinds(root, "event")] == ["1:ONE:volume_spike", "3:THREE:volume_spike"]
    assert [x["note"] for x in kinds(root, "note")][-2:] == [
        "switched off: nothing is read until the OFF file is removed", "switched on again"]


def test_a_storage_bound_stops_the_writing_and_is_said(world, monkeypatch):
    db, c, clock, root = world
    monkeypatch.setattr(ec, "DAY_BYTES", 1200)
    for i in range(6):
        alert(db, f"S{i}", 10 + i)
    step(c, clock, 1)
    size = (root / "obs.2026-12-16.jsonl").stat().st_size
    assert size <= 1200 and c.dropped > 0 and "reached 1,200 bytes" in c.stopped_writing[1]
    step(c, clock, 2)
    assert (root / "obs.2026-12-16.jsonl").stat().st_size == size
    c.write_status()
    line, = ec.report_line(root, clock.now)
    assert line.startswith("⚠️") and "writing stopped" in line
    monkeypatch.setattr(ec, "DAY_BYTES", 10**9)
    monkeypatch.setattr(ec, "TOTAL_BYTES", 10)
    c.stopped_writing = None
    assert c._write(clock.now, {"kind": "note", "note": "x"}) is False and "in all" in c.stopped_writing[1]
    monkeypatch.setattr(ec, "TOTAL_BYTES", 10**9)         # the day's bound ends with the day; the total's does not
    c.stopped_writing = ("day", "the day's file reached its bound")
    assert c._write(clock.now + timedelta(days=1), {"kind": "note", "note": "a new day"}) is True and c.stopped_writing is None


def test_a_database_that_cannot_be_read_is_counted_and_the_next_poll_goes_on(world, tmp_path):
    db, c, clock, root = world
    good, c.db_path = c.db_path, tmp_path / "missing.db"
    for s in (1, 2):
        step(c, clock, s)
    assert c.poll_errors == 2 and c.status()["last_error"] == "OperationalError"
    c.db_path = good
    alert(db, "ABC", 7, received=3)
    step(c, clock, 3.5)
    assert [x["event"] for x in kinds(root, "event")] == ["7:ABC:volume_spike"]


def test_the_collector_cannot_write_to_the_trading_database(world):
    db, c, clock, root = world
    k = c._open()
    with pytest.raises(sqlite3.OperationalError):
        k.execute("UPDATE fade_trades SET status='x'")
    with pytest.raises(sqlite3.OperationalError):
        k.execute("INSERT INTO flags(key, value, updated_at) VALUES ('a','b','c')")
    k.close()
    opened = []
    real = c._open
    c._open = lambda: opened.append(real()) or opened[-1]
    alert(db, "ABC", 7)
    step(c, clock, 1)
    with pytest.raises(sqlite3.ProgrammingError):         # the poll's connection is closed at its end: none is kept open
        opened[0].execute("SELECT 1")


def test_the_loop_survives_a_poll_that_raises_and_leaves_a_status(world, monkeypatch):
    db, c, clock, root = world
    calls = []

    def poll():
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("boom")
    monkeypatch.setattr(c, "poll", poll)
    ec.run(c, sleep=lambda s: None, turns=4)
    assert len(calls) == 4 and c.poll_errors == 1
    s = json.loads((root / ec.STATUS_NAME).read_text())
    assert s["rule"] == ec.RULE and s["vendor_requests"] == 0 and s["limits"]["active"] == ec.MAX_ACTIVE


def test_the_report_counts_every_alert_by_its_selection_reason_and_times_each_source(world):
    db, c, clock, root = world
    alert(db, "AAA", 1)
    alert(db, "BBB", 2, received=0, posted=at(-400))      # refused by the book at intake: still collected
    alert(db, "CCC", 3, received=0, kind="not_a_tested_kind")
    step(c, clock, 1)
    setcols(db, "AAA", beta=1.2)
    step(c, clock, 8)
    setcols(db, "BBB", beta=0.9)
    step(c, clock, 30)
    r = ec.report(record(root))
    assert (r["alerts"], r["watched"]) == (3, 2) and r["by_watch"] == {ec.WATCHED: 2, ec.NO_ROW: 1}
    assert r["by_intake"] == {"pending": 1, "skipped: alert received late": 1, "none: not a cell": 1}
    # 2026-12-15: the median of two values (8 s and 30 s) is their middle, 19 s; it used to be given as the upper one
    assert r["sources"]["beta"] == {"alerts_with_it": 2, "median_s": 19.0, "max_s": 30.0, "within_20s": 1,
                                    "within_60s": 2, "within_120s": 2}
    assert r["sources"]["context"]["alerts_with_it"] == 0 and r["alert_seen_after_receipt_s"] == {"median": 1.0, "max": 1.0}


def test_the_nightly_line_says_on_stale_off_or_absent(world, tmp_path):
    db, c, clock, root = world
    assert ec.report_line(tmp_path / "no_such_folder") == []
    alert(db, "ABC", 7)
    step(c, clock, 1)
    c.write_status()
    line, = ec.report_line(root, clock.now)
    assert line == ("evidence record (record only; no model, no vendor request), last 24 h: 1 alerts, 1 watched, "
                    "2 observations")
    stale, = ec.report_line(root, clock.now + timedelta(minutes=6))
    assert stale.startswith("⚠️") and "has not reported since" in stale
    (root / ec.OFF_NAME).write_text("")
    c.write_status()
    assert "OFF now" in ec.report_line(root, clock.now)[0] and ec.report_line(root, clock.now)[0].startswith("⚠️")
    (root / ec.STATUS_NAME).write_text("{not json")
    assert "no readable status" in ec.report_line(root, clock.now)[0]


def test_an_alert_is_written_once_even_when_the_process_died_before_its_place_was_saved(world):
    db, c, clock, root = world
    alert(db, "ABC", 7)
    step(c, clock, 1)
    (root / ec.CURSOR_NAME).write_text(json.dumps({"rowid": c.cursor - 1}))      # as if it died just before the save
    clock.now = at(3)
    again = ec.Collector(root, db.path, clock)
    again.poll()
    assert len(kinds(root, "event")) == 1 and again.cursor == c.cursor and again.today["alerts"] == 1


def test_a_watch_that_runs_past_midnight_utc_goes_on_in_the_next_days_file_and_the_report_counts_both(world):
    db, c, clock, root = world
    late = datetime(2026, 12, 16, 23, 59, 50, tzinfo=timezone.utc)
    fade.on_alert(db, fade.LiveAlert("ABC", "volume_spike", late - timedelta(seconds=5), "-100123", 7, None, via="push"), now=late)
    clock.now = late + timedelta(seconds=1)
    c.poll()
    setcols(db, "ABC", beta=1.4)
    clock.now = late + timedelta(seconds=30)              # 00:00:20 of the next UTC day
    c.poll()
    assert sorted(p.name for p in root.glob("obs.*.jsonl")) == ["obs.2026-12-16.jsonl", "obs.2026-12-17.jsonl"]
    beta, = kinds(root, "obs", source="beta")
    assert beta["after_receipt_s"] == 30.0 and c.day == "2026-12-17" and c.today["observations"] == 1
    c.write_status()
    line, = ec.report_line(root, clock.now)               # the evening's alert is still on that night's line
    assert "1 alerts, 1 watched" in line and not line.startswith("⚠️")
    assert ec.pack(record(root), "7:ABC:volume_spike", late + timedelta(seconds=60))["available"]["beta"]["values"]["beta"] == 1.4


def test_columns_the_database_does_not_have_yet_are_named_and_picked_up_when_they_appear(tmp_path):
    raw = sqlite3.connect(tmp_path / "old.db")
    raw.executescript("CREATE TABLE alert_events(channel TEXT, message_id INTEGER, symbol TEXT, alert_type TEXT, posted_at "
                      "TEXT, received_at TEXT, via TEXT, recovered_at TEXT, status TEXT, reason TEXT, fade_id INTEGER);"
                      "CREATE TABLE fade_trades(id INTEGER PRIMARY KEY, status TEXT, reason TEXT, beta REAL);")
    raw.commit()
    clock = Clock()
    c = ec.Collector(tmp_path / "evidence", tmp_path / "old.db", clock)
    c.poll()
    assert "ctx_meta" in c.missing_cols and c._cols == ("status", "reason", "beta") and c.poll_errors == 0
    raw.execute("ALTER TABLE fade_trades ADD COLUMN ctx_meta TEXT")
    raw.commit()
    for _ in range(ec.COLUMNS_EVERY):
        c.poll()
    assert "ctx_meta" in c._cols and "ctx_meta" not in c.missing_cols


def test_a_source_that_lands_after_a_trade_closed_is_recorded_exactly_as_for_an_open_trade(world):
    """Review round 2 (C): a frozen row used to drop the late context read, so a pack told a stopped trade from an open
    one by what was missing."""
    db, c, clock, root = world
    alert(db, "STOP", 1)
    alert(db, "OPEN", 2)
    step(c, clock, 1)
    for sym in ("STOP", "OPEN"):
        setcols(db, sym, status="open", est_entry=10.0, est_entry_at=at(64).isoformat(), est_print_at=at(61).isoformat())
    step(c, clock, 65)
    setcols(db, "STOP", status="est_closed", reason="stop")
    step(c, clock, 90)
    for sym in ("STOP", "OPEN"):
        setcols(db, sym, ctx_at=at(100).isoformat(), ctx_note="read: news", ctx_news_own=0)
    step(c, clock, 101)
    step(c, clock, ec.WATCH_S + 5)

    def shape(ev):
        return [(x["kind"], x.get("source"), x.get("after_receipt_s"), x.get("why"), x.get("watched_s"),
                 tuple(x.get("sources_seen") or ())) for x in record(root) if x.get("event") == ev]
    assert shape("1:STOP:volume_spike") == shape("2:OPEN:volume_spike")
    a, b = (ec.pack(record(root), e, at(200)) for e in ("1:STOP:volume_spike", "2:OPEN:volume_spike"))
    assert sorted(a["available"]) == sorted(b["available"]) and a["not_available_at_the_deadline"] == b["not_available_at_the_deadline"]


def test_a_gap_in_looking_is_written_on_every_watch_it_crossed_whatever_became_of_the_trade(world, monkeypatch, tmp_path):
    """Review round 2 (A, B): what a stretch without looks can hide is bounded by saying where the stretches were."""
    db, c, clock, root = world
    monkeypatch.setattr(ec, "LOOK_GAP_S", 5.0)
    alert(db, "STOP", 1)
    alert(db, "OPEN", 2)
    step(c, clock, 1)
    good, c.db_path = c.db_path, tmp_path / "missing.db"  # the database cannot be read for a minute and a half
    for s in (2, 3, 60, 90):
        step(c, clock, s)
    setcols(db, "STOP", status="est_closed", reason="stop", est_entry=10.0)       # entered and stopped inside the gap
    setcols(db, "OPEN", status="open", est_entry=10.0)
    c.db_path = good
    alert(db, "NEW", 3, received=94)
    step(c, clock, 95)
    gaps = kinds(root, "look_gap")
    assert sorted(x["event"] for x in gaps) == ["1:STOP:volume_spike", "2:OPEN:volume_spike"]      # both, and not NEW
    assert {x["seconds"] for x in gaps} == {94.0} and {x["after_receipt_s"] for x in gaps} == {95.0}
    for ev in ("1:STOP:volume_spike", "2:OPEN:volume_spike"):
        p = ec.pack(record(root), ev, at(120))
        assert p["usable"] is False and "gap(s) in looking" in p["not_usable_because"][0]
        assert ec.pack(record(root), ev, at(50))["usable"] is True                 # before the gap the record is whole
    assert ec.pack(record(root), "3:NEW:volume_spike", at(120))["usable"] is True
    assert ec.report(record(root))["watches_with_a_gap_in_looking"] == 2
    step(c, clock, 96)                                    # looking again: no further gap line
    assert len(kinds(root, "look_gap")) == 2
    c.write_status()
    assert "2 watches with a gap in looking over 5 s" in ec.report_line(root, clock.now)[0]


def test_a_watch_that_started_late_is_marked_at_its_start_and_is_not_usable_for_an_evaluation(world):
    db, c, clock, root = world
    alert(db, "ABC", 7)
    setcols(db, "ABC", status="est_closed", reason="stop", est_entry=10.0)        # over before the collector's first look
    step(c, clock, 300)
    ev, = kinds(root, "event")
    assert ev["watch"] == ec.LATE and kinds(root, "obs", source="book_decision") == []
    p = ec.pack(record(root), "7:ABC:volume_spike", at(400))
    assert p["usable"] is False and "watched from a late start" in p["not_usable_because"][0]
    assert "est_closed" not in (root / "obs.2026-12-16.jsonl").read_text()
