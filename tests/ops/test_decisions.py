"""The decision record (audit 2026-11-22): what each book decided, when, on what facts; never at the cost of a trade."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from sgt.fast import fade
from sgt.ops import approvals as ap
from sgt.ops.store import OpsStore

ET = ZoneInfo("America/New_York")
T10 = datetime(2026, 11, 2, 10, 0, tzinfo=ET).astimezone(timezone.utc)


@pytest.fixture()
def db(tmp_path):
    d = OpsStore(tmp_path / "ops.db")
    ap.arm(d, T10)
    return d


def alert(sym="ABCD", kind="volume_spike", mid=1, at=T10 - timedelta(seconds=10)):
    return fade.LiveAlert(sym, kind, at, "-1", mid, True if kind == "news" else None)


def log(db, book="short"):
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM decisions WHERE book=? ORDER BY id", (book,))]


def test_a_short_leaves_one_line_per_decision_with_the_facts_of_that_moment(db):
    fade.on_alert(db, alert(), now=T10)
    fade.monitor(db, [].append, lambda s, **k: 4.0, now=T10 + timedelta(seconds=20))
    fade.monitor(db, [].append, lambda s, **k: 4.1, now=T10 + timedelta(minutes=5))              # a price mark only
    fade.monitor(db, [].append, lambda s, **k: 4.9, now=T10 + timedelta(minutes=6))              # through the 20% stop
    rows = log(db)
    assert [(r["state_from"], r["state_to"], r["reason"]) for r in rows] == [
        (None, "pending", None), ("pending", "open", None), ("open", "est_closed", "stop")]
    first, opened, closed = (json.loads(r["facts"]) for r in rows)
    assert first["alert_type"] == "volume_spike" and first["received_after_s"] == 10.0 and first["posted_at"] < first["received_at"]
    assert opened["est_entry"] == 4.0 and "est_entry_at" in opened and closed["est_exit"] == 4.9      # booked at the print that crossed, never better than the level
    assert all(r["config"] == fade.RULE_VERSION and r["ref"] == rows[0]["ref"] for r in rows)
    assert db.decisions("short", rows[0]["ref"]) == rows


def test_a_blocked_alert_and_a_duplicate_are_on_the_record_with_their_reason(db):
    fade.on_alert(db, alert("NEWS", "news", 1), now=T10)                                          # the news rule
    fade.on_alert(db, alert("ABCD", mid=2), now=T10)
    fade.on_alert(db, alert("ABCD", "new_high", 3), now=T10 + timedelta(seconds=5))               # same stock again
    got = [(r["symbol"], r["state_to"], r["reason"]) for r in log(db)]
    assert got == [("NEWS", "filtered", fade.NEWS_REASON), ("ABCD", "pending", None),
                   ("ABCD", "duplicate", "the stock already has a live alert today")]
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM fade_trades").fetchone()[0] == 2                   # no row for the duplicate


def test_a_gate_at_the_entry_is_recorded_with_what_it_read(db):
    fade.on_alert(db, alert(), now=T10)
    fade.monitor(db, [].append, lambda s, **k: 4.0, now=T10 + timedelta(seconds=20), beta=lambda sym, at: 3.4)
    last = log(db)[-1]
    assert (last["state_from"], last["state_to"], last["reason"]) == ("pending", "filtered", fade.BETA_REASON)
    assert json.loads(last["facts"]) == {"beta": 3.4, "live_feed": "iex-v0"}      # 2026-12-10: feed provenance


def test_the_record_can_never_cost_a_trade(db):
    with db.tx() as c:
        c.execute("DROP TABLE decisions")                                                          # the record is broken
    assert fade.on_alert(db, alert(), now=T10).startswith("pending")
    fade.monitor(db, [].append, lambda s, **k: 4.0, now=T10 + timedelta(seconds=20))
    with db.tx() as c:
        assert c.execute("SELECT status FROM fade_trades").fetchone()[0] == "open"
    db.decide("short", 1, "X", None, "y", facts_that_do_not_serialise=object())                    # never raises


def test_facts_and_reasons_are_bounded(db):
    db.decide("long", 7, "ZZZ", "open", "est_closed", "r" * 5000, "cfg", note="n" * 9000, none=None)
    (r,) = log(db, "long")
    assert len(r["reason"]) == 300 and len(r["facts"]) <= 2000 and "none" not in r["facts"]


# --- failure behaviour (audit 2026-11-22, phase 3b): never block, never raise, never silent -------------------------

import logging  # noqa: E402
import sqlite3  # noqa: E402
import time  # noqa: E402

from sgt.ops import decision_health, store  # noqa: E402


def count(db):
    with db.tx() as c:
        return c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]


def test_a_locked_database_costs_the_trading_loop_half_a_second_and_no_line(db, caplog):
    held = sqlite3.connect(db.path, timeout=1, isolation_level=None)
    held.execute("BEGIN IMMEDIATE")                                  # another process is writing
    t0 = time.monotonic()
    with caplog.at_level(logging.WARNING):
        db.decide("short", 7, "ABCD", "open", "est_closed", "stop", "cfg", est_exit=4.9)
    waited = time.monotonic() - t0
    held.execute("ROLLBACK")
    held.close()
    assert waited < store.DECIDE_TIMEOUT_S + 1.0                     # bounded: the 30 s wait of other writes is not used
    assert db.spooled() == 1 and "kept in the spool" in caplog.text  # not silent, not lost
    assert count(db) == 0
    assert db.decide_replay() == 1 and db.spooled() == 0
    r = db.decisions("short", 7)[0]
    assert (r["state_to"], r["reason"], json.loads(r["facts"])) == ("est_closed", "stop", {"est_exit": 4.9,
                                                                                        "live_feed": "iex-v0"})
    assert db.decide_replay() == 0 and count(db) == 1                # nothing left, nothing doubled


def test_a_missing_table_is_spooled_and_the_replay_rebuilds_it(db):
    with db.tx() as c:
        c.execute("DROP TABLE decisions")
    db.decide("long", 3, "WXYZ", None, "open", None, "cfg", stop=1.0)
    assert db.spooled() == 1
    got = decision_health.line(db, "2026-11-02")                     # the nightly check replays first
    assert "cannot be read" not in got and "1 late lines put back" in got
    assert db.spooled() == 0 and [r["ref"] for r in db.decisions("long", 3)] == [3]


def test_a_replay_that_died_after_its_commit_does_not_double_a_line(db):
    held = sqlite3.connect(db.path, timeout=1, isolation_level=None)
    held.execute("BEGIN IMMEDIATE")
    db.decide("short", 1, "ABCD", None, "pending")
    held.execute("ROLLBACK")
    held.close()
    kept = db.spool_path.read_text()
    assert db.decide_replay() == 1
    db.spool_path.with_suffix(".replaying").write_text(kept)         # the unlink never happened
    assert db.decide_replay() == 0 and count(db) == 1 and db.spooled() == 0


def test_a_dead_disk_loses_the_line_loudly_and_still_does_not_raise(db, monkeypatch, caplog):
    def no_db(self, lines, timeout):
        raise sqlite3.OperationalError("disk I/O error")

    def no_file(self, line, err, real=OpsStore._decide_spool):
        monkeypatch.setattr(OpsStore, "spool_path", property(lambda s: s.path.parent / "no" / "such" / "dir" / "x"))
        return real(self, line, err)

    monkeypatch.setattr(OpsStore, "_decide_write", no_db)
    monkeypatch.setattr(OpsStore, "_decide_spool", no_file)
    with caplog.at_level(logging.ERROR):
        db.decide("short", 9, "ABCD", "open", "est_closed", "stop")
    assert db.decide_lost == 1 and "DECISION RECORD LINE LOST" in caplog.text


def test_a_trade_is_booked_even_when_the_record_cannot_be_written_at_all(db, monkeypatch):
    def boom(self, *a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(OpsStore, "_decide_write", boom)
    fade.on_alert(db, alert(), now=T10)
    fade.monitor(db, [].append, lambda s, **k: 4.0, now=T10 + timedelta(seconds=20))
    sent = []
    fade.monitor(db, sent.append, lambda s, **k: 4.9, now=T10 + timedelta(minutes=6))              # the protective exit
    with db.tx() as c:
        assert c.execute("SELECT status, reason FROM fade_trades").fetchone()[:] == ("est_closed", "stop")
    assert sent and db.spooled() == 3                                # the exit text went out; three lines wait


def alerts_db(tmp_path, rows):
    p = tmp_path / "sgt.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE crowd_alerts(symbol TEXT, alert_type TEXT, posted_at TEXT, has_news INTEGER)")
    c.executemany("INSERT INTO crowd_alerts VALUES (?,?,?,?)", rows)
    c.commit()
    c.close()
    return p


def test_the_nightly_line_says_complete_only_when_every_row_and_every_channel_alert_has_a_line(db, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "utcnow", lambda: T10 - timedelta(days=3))
    db.decide("short", None, "OLDR", None, "duplicate")              # the record began on an earlier day
    monkeypatch.setattr(store, "utcnow", lambda: T10)                # a line is stamped with the clock, as live
    at = T10 - timedelta(seconds=10)
    fade.on_alert(db, alert(), now=T10)
    fade.on_alert(db, alert("ABCD", "new_high", 2, at + timedelta(seconds=5)), now=T10 + timedelta(seconds=5))   # duplicate
    stamp = lambda t: t.strftime("%Y-%m-%d %H:%M:%S.000000")  # noqa: E731 - the channel table's format
    chan = [("ABCD", "volume_spike", stamp(at), None), ("ABCD", "new_high", stamp(at + timedelta(seconds=5)), None),
            ("ABCD", "halted", stamp(at), None), ("NEWS", "news", stamp(at), 0)]                  # the last two: not tested kinds
    ok = decision_health.line(db, "2026-11-02", alerts_db(tmp_path, chan))
    assert ok.startswith("decision record: complete (1 of 1 alert rows, 2 lines; 2 channel alerts")
    (tmp_path / "sgt.db").unlink()
    gap = decision_health.line(db, "2026-11-02", alerts_db(tmp_path, chan + [("VRAX", "volume_increasing", stamp(at), None)]))
    assert gap.startswith("⚠️ decision record INCOMPLETE: 1 channel alerts never reached the book (UTC: VRAX 14:59:50)")


def test_a_row_without_a_line_and_a_waiting_spool_are_both_named(db, monkeypatch, tmp_path):
    monkeypatch.setattr(store, "utcnow", lambda: T10)
    fade.on_alert(db, alert(), now=T10)
    with db.tx() as c:                                               # a row written by a path that left no line
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, "
                  "created_at) VALUES ('QQQQ','2026-11-02','new_high',?, '-1', 99, 'pending', ?)",
                  (T10.isoformat(), (T10 + timedelta(seconds=1)).isoformat()))
    monkeypatch.setattr(OpsStore, "decide_replay", lambda self: 0)   # the database stays busy all night
    db.spool_path.write_text(json.dumps({"line": ["x"] * 9}) + "\n")
    got = decision_health.line(db, "2026-11-02", tmp_path / "absent.db")
    assert got == ("⚠️ decision record INCOMPLETE: 1 of 2 alert rows have no line; 1 lines waiting in the spool; "
                   "alerts: in order, none recovered, no gap; stop checks: none late, no restart in alert hours; "
                   "database: no write waited 0.25 s")


def test_the_volume_is_named_in_the_nightly_line_from_70_percent_full(tmp_path):
    """2026-11-23: the registered research data on the volume is never pruned to make room, so the warning has to
    come early: every night from 70% (the 09:20 ET check texts at 90%)."""
    from types import SimpleNamespace

    db = OpsStore(tmp_path / "ops.db")
    gb = 1e9
    assert decision_health.disk(db, lambda p: SimpleNamespace(total=5.18 * gb, used=2.10 * gb, free=3.08 * gb)) == ""
    got = decision_health.disk(db, lambda p: SimpleNamespace(total=5.18 * gb, used=3.73 * gb, free=1.45 * gb))
    assert got.startswith("⚠️ disk 72% full (1.4 GB free)") and "nothing on it is pruned" in got
    assert decision_health.disk(db, lambda p: 1 / 0) == "⚠️ disk: cannot be read (ZeroDivisionError)"
    assert "disk" not in decision_health.line(db, "2026-11-02", tmp_path / "absent.db")      # under 70%: not a word


# --- sizing inputs on the alert's first line (owner 2026-12-01): recording only --------------------------------------

def _first(db, sym):
    row = next(r for r in log(db) if r["symbol"] == sym and r["state_from"] is None)
    return row, json.loads(row["facts"])


def test_every_alert_row_records_the_sizing_inputs_of_that_moment_taken_or_refused(db):
    fade.on_alert(db, alert("TAKE"), now=T10)                                   # a candidate: the book sizes it
    fade.on_alert(db, alert("NEWS", "news", 2), now=T10)                        # refused by the news rule: never sized by the book
    for sym, sized in (("TAKE", True), ("NEWS", False)):
        row, f = _first(db, sym)
        s = f["sizing"]
        assert s["version"] == "short-sizing-v1 2026-11-12" and s["at"] == f["received_at"]
        assert s["book_value"] == 100_000.0 and s["book_value_settled_trades"] == 0 and s["book_value_last_settled_at"] is None
        assert s["dollar_setting_raw"] is None and s["dollar_setting_usd"] is None and s["drift_scale"] == 1.0
        assert s["base_weight"] == 0.05 and s["weight"] == 0.05 and s["intended_notional_usd"] == 5_000.0
        assert s["intended_shares"] is None and s["missing"] == {"intended_shares": fade.SHARES_AT_RECEIPT}
        assert (f.get("weight") == s["weight"]) is sized                        # the book's own weight exists only for a candidate
        assert len(row["facts"]) < 1500


def test_the_recorded_inputs_follow_the_settings_and_the_book_value_as_they_stand(db):
    from sgt.learning import live_monitor
    db.set_flag(fade.SIZE_FLAG, "2500")
    db.set_flag(live_monitor.SCALE_FLAG + fade.BOOK, "0.25")
    with db.tx() as c:
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, weight, net, "
                  "settled_at, created_at) VALUES ('OLD','2026-11-17','volume_spike','2026-11-17T15:00:00+00:00','-1',9,'settled',"
                  "0.05,-0.20,'2026-11-18T01:40:00+00:00','2026-11-17T15:00:10+00:00')")
    fade.on_alert(db, alert("TAKE"), now=T10)
    _, f = _first(db, "TAKE")
    s = f["sizing"]
    assert s["book_value"] == pytest.approx(99_000.0) and s["book_value_settled_trades"] == 1
    assert s["book_value_last_settled_at"] == "2026-11-18T01:40:00+00:00"
    assert s["dollar_setting_raw"] == "2500" and s["dollar_setting_usd"] == 2500.0 and s["drift_scale_raw"] == "0.25"
    assert s["base_weight"] == pytest.approx(2500 / 99_000) and s["weight"] == pytest.approx(0.25 * 2500 / 99_000)
    assert s["intended_notional_usd"] == pytest.approx(625.0)
    assert f["weight"] == pytest.approx(s["weight"])                            # equal to what the book fixed for this candidate
    assert s["book_value"] == pytest.approx(fade.nav(db))                       # the same arithmetic as the book's own value


def test_a_later_settlement_never_changes_what_was_recorded(db):
    fade.on_alert(db, alert("TAKE"), now=T10)
    before = _first(db, "TAKE")[0]["facts"]
    with db.tx() as c:                                                           # the book's value moves afterwards
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, weight, net, "
                  "settled_at, created_at) VALUES ('LATER','2026-11-18','volume_spike','2026-11-18T16:00:00+00:00','-1',8,'settled',"
                  "0.05,0.30,'2026-11-19T01:40:00+00:00','2026-11-18T16:00:10+00:00')")
    fade.on_alert(db, alert("NEXT", mid=3), now=T10 + timedelta(minutes=30))
    assert _first(db, "TAKE")[0]["facts"] == before                              # the line is append-only: untouched
    assert _first(db, "NEXT")[1]["sizing"]["book_value"] == pytest.approx(101_500.0)


def test_an_input_that_cannot_be_read_is_named_and_never_costs_the_alert_its_row_or_its_line(db, monkeypatch):
    def boom(_db):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(fade, "book_value_now", boom)
    fade.on_alert(db, alert("TAKE"), now=T10)
    row, f = _first(db, "TAKE")
    s = f["sizing"]
    assert row["state_to"] == "pending" and f["weight"] == 0.05                   # the book's own decision is untouched
    assert s["book_value"] is None and s["missing"]["book_value"] == "not read (OperationalError)"
    assert s["intended_notional_usd"] is None and "intended_notional_usd" in s["missing"] and s["base_weight"] == 0.05
    monkeypatch.setattr(fade, "sizing_inputs", lambda *_: (_ for _ in ()).throw(RuntimeError("x")))
    fade.on_alert(db, alert("TWO", mid=4), now=T10)
    row, f = _first(db, "TWO")
    assert row["state_to"] == "pending" and f["sizing"]["missing"] == {"all": "not read (RuntimeError)"}
    assert len(row["facts"]) < 1500 and json.loads(row["facts"])


def test_recording_the_inputs_changes_no_decision_weight_or_row(tmp_path, monkeypatch):
    """The same alerts in two fresh databases, once with the record and once with it stubbed out: the rows are identical
    and so is every decision line apart from the sizing key."""
    def run(name):
        tmp = OpsStore(tmp_path / name)
        fade.on_alert(tmp, alert("TAKE"), now=T10)
        fade.on_alert(tmp, alert("NEWS", "news", 2), now=T10)
        fade.monitor(tmp, [].append, lambda s, **k: 4.0, now=T10 + timedelta(seconds=20))
        with tmp.read() as c:
            rows = [dict(r) for r in c.execute("SELECT symbol, status, reason, weight, est_entry FROM fade_trades ORDER BY id")]
        lines = [(r["symbol"], r["state_from"], r["state_to"], r["reason"], r["config"],
                  {k: v for k, v in json.loads(r["facts"]).items() if k != "sizing"}) for r in log(tmp)]
        return rows, lines
    with_record = run("a.db")
    monkeypatch.setattr(fade, "sizing_inputs", lambda *_: {})
    without = run("b.db")
    assert with_record == without
    assert with_record[0][0]["weight"] == 0.05 and with_record[0][0]["status"] == "open" and with_record[0][0]["est_entry"] == 4.0


def test_a_long_or_garbage_setting_never_breaks_the_line_and_is_read_as_the_book_reads_it(db, caplog, monkeypatch):
    """Review 2026-12-01: the raw setting text was stored unbounded; 2,000 characters of it cut the line's JSON in half
    and the nightly health check could not read the session. It is stored cut, and parsed exactly as the book parses it."""
    from sgt.learning import live_monitor
    db.set_flag(fade.SIZE_FLAG, "x" * 1600)
    db.set_flag(live_monitor.SCALE_FLAG + fade.BOOK, "y" * 400)
    with caplog.at_level(logging.ERROR):
        fade.on_alert(db, alert("TAKE"), now=T10)
    row, f = _first(db, "TAKE")
    s = f["sizing"]                                                              # json.loads worked: the line is whole
    assert len(row["facts"]) < 1500 and len(s["dollar_setting_raw"]) == 40 and len(s["drift_scale_raw"]) == 40
    assert s["dollar_setting_usd"] is None and s["base_weight"] == 0.05         # an invalid setting: the 5% default, as the book
    assert s["drift_scale"] == live_monitor.MIN_SCALE == live_monitor.scale(db, fade.BOOK)   # an invalid scale: the floor, as the book
    assert s["weight"] == pytest.approx(f["weight"]) == pytest.approx(0.05 * live_monitor.MIN_SCALE)
    with_record = sum("fade size flag" in r.message or "drift scale flag" in r.message for r in caplog.records)
    caplog.clear()
    other = OpsStore(db.path.parent / "other.db")
    other.set_flag(fade.SIZE_FLAG, "x" * 1600)
    other.set_flag(live_monitor.SCALE_FLAG + fade.BOOK, "y" * 400)
    monkeypatch.setattr(fade, "sizing_inputs", lambda *_: {})
    with caplog.at_level(logging.ERROR):
        fade.on_alert(other, alert("TAKE"), now=T10)
    without = sum("fade size flag" in r.message or "drift scale flag" in r.message for r in caplog.records)
    assert with_record - 1 == without                                            # the record itself logs nothing (the 1: this test's own scale() call)
    today = datetime.now(timezone.utc).date().isoformat()                        # lines are stamped with the real clock
    assert decision_health.health(db, today)["lines"] >= 1                       # the nightly check reads the day's lines, facts parsed


@pytest.mark.parametrize("raw", [None, "", "2500", "499", "0", "-5", "inf", "nan", "abc", "1e9", " 2500 "])
def test_the_quiet_reading_of_the_dollar_setting_equals_the_books(db, raw):
    if raw is not None:
        db.set_flag(fade.SIZE_FLAG, raw)
    assert fade._usd_of(raw) == fade.trade_usd(db)


@pytest.mark.parametrize("raw", [None, "1", "0.25", "0", "0.5", "1.5", "-0.1", "nan", "abc", ""])
def test_the_quiet_reading_of_the_drift_scale_equals_the_books(db, raw):
    from sgt.learning import live_monitor
    if raw is not None:
        db.set_flag(live_monitor.SCALE_FLAG + fade.BOOK, raw)
    assert fade._scale_of(raw) == live_monitor.scale(db, fade.BOOK)
