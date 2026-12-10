"""Full-tape trial capture (src/sgt/fast/feed_trial.py, owner 2026-12-04): inactive by default; isolated; every read
carries its feed identifier and its sent, received and source times; no fallback; bounded; switches itself off."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from sgt.fast import feed_trial as ft
from sgt.ops.store import OpsStore

OPEN = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc)        # Monday 10:00 ET, a full session


class Clock:
    def __init__(self, at=OPEN):
        self.at, self.slept = at, []

    def now(self):
        self.at += timedelta(milliseconds=120)                      # every look at the clock moves it: latencies show
        return self.at

    def sleep(self, s):
        self.slept.append(s)
        self.at += timedelta(seconds=s)


class Api:
    """The vendor: what each feed answers. ``plan`` maps a feed value to an HTTP status (200 = served)."""

    def __init__(self, plan=None):
        self.plan, self.calls = plan or {"sip": 200, "iex": 200}, []

    def get(self, path, **params):
        self.calls.append((path, dict(params)))
        status = self.plan[params["feed"]]
        if callable(status):
            status = status(len(self.calls))
        if status != 200:
            return status, None
        syms = str(params["symbols"]).split(",")
        stamp = "2026-12-07T15:00:01.123456789Z" if params["feed"] == "sip" else "2026-12-07T14:59:40.5Z"
        if path.endswith("trades/latest"):
            return 200, {"trades": {s: {"t": stamp, "p": 3.64, "s": 498, "x": "P", "c": ["@"]} for s in syms}}
        if path.endswith("quotes/latest"):
            return 200, {"quotes": {s: {"t": stamp, "bp": 3.59, "bs": 1, "ap": 3.65, "as": 6} for s in syms}}
        return 200, {"bars": {s: [{"t": "2026-12-07T14:59:00Z", "o": 1, "h": 1, "l": 1, "c": 1, "v": 10, "n": 2}] for s in syms}}

    def close(self):
        pass


@pytest.fixture()
def box(tmp_path):
    db = OpsStore(tmp_path / "ops.db")
    root = tmp_path / "feed_trial"
    root.mkdir()
    return db, tmp_path / "ops.db", root


def alert(db, symbol, status, minutes_ago=1, i=[0], **cols):
    i[0] += 1
    posted = (OPEN - timedelta(minutes=minutes_ago)).isoformat()
    base = {"symbol": symbol, "session": "2026-12-07", "alert_type": "new_high", "posted_at": posted, "channel": "-1",
            "message_id": i[0], "status": status, "created_at": posted, **cols}
    with db.tx() as c:
        c.execute(f"INSERT INTO fade_trades({', '.join(base)}) VALUES ({', '.join('?' * len(base))})", list(base.values()))
        return c.execute("SELECT last_insert_rowid()").fetchone()[0]


def lines(root):
    return [json.loads(x) for x in (root / "2026-12-07.capture.jsonl").read_text().splitlines()]


def test_inactive_by_default_and_off_wins_over_on_and_neither_makes_a_request(box):
    db, path, root = box
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    api, clock = Api(), Clock()
    assert ft.state(root) == "inactive"
    assert "no ON file" in ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=2)
    (root / "ON").write_text("")
    (root / "OFF").write_text("")
    assert ft.state(root) == "off" and "OFF file is present" in ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep)
    assert api.calls == [] and not list(root.glob("*.jsonl")) and ft.report_line(OPEN.date(), root).endswith(": OFF")
    (root / "OFF").unlink()
    (root / "ON").unlink()
    assert ft.report_line(OPEN.date(), root) is None and ft.needs_line(OPEN.date(), root) is None      # nothing to say


def test_not_entitled_captures_nothing_and_reads_no_other_feed_in_its_place(box):
    """Today's state: the full tape answers 403. The capture says so and stops; the one-exchange feed is not read as
    a substitute (it is not read at all)."""
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    api, clock = Api({"sip": 403, "iex": 200}), Clock()
    out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=3)
    assert "NOT ENTITLED (full-tape quote HTTP 403, trade HTTP 403): nothing captured; no other feed" in out
    assert [c[1]["feed"] for c in api.calls] == ["sip", "sip"] and not list(root.glob("*.jsonl"))
    st = json.loads((root / "2026-12-07.status.json").read_text())
    assert st["state"] == "not entitled" and st["passes"] == 0
    assert "NOT ENTITLED on 12-07" in ft.needs_line(OPEN.date(), root)


def test_a_pass_records_each_feed_under_its_own_identifier_with_sent_received_and_source_times(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    alert(db, "OFAL", "pending", minutes_ago=1)
    alert(db, "ELPW", "filtered", minutes_ago=30, reason=ft.fade.REPEAT_REASON)        # a long watch, not a short
    alert(db, "OLD", "filtered", minutes_ago=200, reason=ft.fade.REPEAT_REASON)        # its long window is over
    alert(db, "PRE", "filtered", minutes_ago=5, reason="outside 09:30-15:44")          # never an event
    api, clock = Api(), Clock()
    out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=1)
    assert out.startswith("feed trial 2026-12-07: 1 passes, 0 failed")
    head, p, *after = lines(root)
    assert head["v"] == ft.VERSION and head["feeds"] == {"sip": "sip-v1", "iex": "iex-v0"} and head["access"]["entitled"]
    assert all("look" in x for x in after)                                             # only minute-end looks follow a pass
    assert [s["symbol"] for s in p["stocks"]] == ["BFRG", "OFAL", "ELPW"]              # open, then entry, then watch
    assert p["stocks"][0]["roles"][0]["role"] == "short open" and p["stocks"][0]["roles"][0]["stop"] == pytest.approx(3.636)
    assert p["stocks"][1]["roles"][0]["entry_minute"].startswith("2026-12-07T15:00:00")
    assert [(r["feed"], r["kind"]) for r in p["reads"]] == [("sip-v1", "trade"), ("sip-v1", "quote"),
                                                            ("iex-v0", "trade"), ("iex-v0", "quote"), ("sip-v1", "bars")]
    for r in p["reads"]:
        assert r["ok"] and r["http"] == 200 and r["sent"] < r["received"]              # our clock, both ends
    assert p["reads"][0]["items"]["BFRG"]["t"] == "2026-12-07T15:00:01.123456789Z"     # the source's own stamp, as sent
    assert p["reads"][2]["items"]["BFRG"]["t"] == "2026-12-07T14:59:40.5Z"             # the other feed's, under its id
    # the long book watches every alert that is an event, the shorted and the pending ones too: candles for all three
    assert sorted(p["reads"][4]["items"]) == ["BFRG", "ELPW", "OFAL"]
    assert [r["role"] for r in p["stocks"][0]["roles"]] == ["short open", "long watch"]


def test_a_failed_full_tape_read_is_recorded_as_failed_and_never_filled_from_the_other_feed(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    flaky = lambda n: 200 if n <= 2 else 0                                              # noqa: E731 - access ok, then down
    api, clock = Api({"sip": flaky, "iex": 200}), Clock()
    out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=50)
    assert f"{ft.MAX_FAILS} passes, {ft.MAX_FAILS} failed" in out and "failed passes in a row" in out
    p = lines(root)[1]
    full = [r for r in p["reads"] if r["feed"] == "sip-v1"]
    assert all(not r["ok"] and r["items"] is None and r["http"] == 0 for r in full)
    assert all(r["ok"] for r in p["reads"] if r["feed"] == "iex-v0")                    # stored as itself, not instead
    assert ft.state(root) == "off" and "switched itself off" in (root / "OFF").read_text()
    assert "OFF" in ft.needs_line(OPEN.date(), root)
    before = len(api.calls)
    assert "OFF file is present" in ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep) and len(api.calls) == before


def test_a_refusal_during_the_session_stops_the_capture_for_the_day(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    api, clock = Api({"sip": lambda n: 200 if n <= 2 else 403, "iex": 200}), Clock()
    out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=50)
    assert "1 passes, 0 failed" in out and "refused (HTTP 403) during the session: capture stopped, no fallback" in out
    assert ft.state(root) == "on"                       # an entitlement refusal is the vendor's state, not a fault of ours
    assert "capture stopped" in ft.needs_line(OPEN.date(), root)


def test_the_request_budget_and_the_stock_limit_hold_and_what_is_left_out_is_counted(box):
    db, path, root = box
    (root / "ON").write_text("")
    for k in range(ft.MAX_SYMBOLS + 3):
        alert(db, f"S{k:02d}", "pending", minutes_ago=1)
    api, clock = Api(), Clock()
    ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=1)
    p = lines(root)[1]
    assert len(p["stocks"]) == ft.MAX_SYMBOLS and p["left_out"] == 3
    r = ft.Reader("x", "k", "s", http=type("H", (), {"get": lambda *a, **k: (_ for _ in ()).throw(AssertionError)})(),
                  clock=lambda: 0.0)
    r._sent = [0.0] * ft.MAX_PER_MINUTE
    with pytest.raises(ft.Budget):
        r.get("/v2/stocks/trades/latest", symbols="A", feed="sip")                      # not sent: the minute is full


def test_the_operations_database_is_only_read_and_a_writer_is_never_blocked(box):
    """The capture opens the database read-only: it cannot write, and it reads while a book holds the write lock."""
    db, path, root = box
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    w = sqlite3.connect(path, isolation_level=None)
    w.execute("BEGIN IMMEDIATE")                                                        # a book in the middle of a write
    try:
        stocks, left = ft.watched(path, OPEN)
        assert [s["symbol"] for s in stocks] == ["BFRG"] and left == 0
    finally:
        w.execute("ROLLBACK")
        w.close()
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        c.execute("UPDATE fade_trades SET status='x'")
    c.close()
    src = (ft.Path(ft.__file__)).read_text()
    assert "mode=ro" in src and "db.tx(" not in src and "OpsStore" not in src           # no write path to the books


def test_outside_a_session_or_after_the_close_nothing_is_asked(box):
    db, path, root = box
    (root / "ON").write_text("")
    api = Api()
    sat = Clock(datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc))
    assert "not a session" in ft.run(api, root, path, now_fn=sat.now, sleep=sat.sleep)
    late = Clock(datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc))
    assert "the session is over" in ft.run(api, root, path, now_fn=late.now, sleep=late.sleep)
    assert api.calls == []


# --- review 2026-12-04 -------------------------------------------------------------------------------------------------

def test_only_one_capture_runs_a_second_start_makes_no_request(box):
    """A restart before the open starts one copy and cron starts another at 09:25: the second finds the lock."""
    import fcntl

    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    held = (root / ft.LOCK_NAME).open("w")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)                 # the first copy, still running
    try:
        api, clock = Api(), Clock()
        out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=1)
        assert "another capture is already running: this one made no request" in out and api.calls == []
    finally:
        held.close()
    api, clock = Api(), Clock()
    assert "1 passes" in ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=1)   # lock freed


def test_a_session_runs_to_the_close_and_a_clean_day_needs_nobody(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    api, clock = Api(), Clock(datetime(2026, 12, 7, 20, 58, 30, tzinfo=timezone.utc))      # 15:58:30 ET
    out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep)                     # no pass limit: the close ends it
    assert "ended: the close" in out and "0 failed" in out
    st = json.loads((root / "2026-12-07.status.json").read_text())
    assert st["state"] == "captured" and st["ended"] == "the close" and 1 <= st["passes"] <= 7
    assert ft.report_line(OPEN.date(), root).startswith("feed trial capture (records only; decides nothing): ")
    assert ft.needs_line(OPEN.date(), root) is None
    (root / "OFF").write_text("stopped by hand")                     # a person's act: said in the counts line only
    assert ft.report_line(OPEN.date(), root).endswith("OFF (stopped by hand)") and ft.needs_line(OPEN.date(), root) is None


def test_a_run_stopped_by_its_pass_limit_does_not_claim_the_close_and_a_torn_line_is_closed_first(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "BFRG", "open", est_entry=3.03, est_entry_at=OPEN.isoformat())
    (root / "2026-12-07.capture.jsonl").write_text('{"pass": 9, "at": "half a li')          # the earlier run died here
    api, clock = Api(), Clock()
    out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=1)
    assert "ended: the pass limit of this run" in out and ft.needs_line(OPEN.date(), root) is not None
    raw = (root / "2026-12-07.capture.jsonl").read_text().splitlines()
    assert raw[0] == '{"pass": 9, "at": "half a li' and json.loads(raw[1])["v"] == ft.VERSION and json.loads(raw[2])["pass"] == 1


def test_a_pass_cut_short_by_the_budget_is_a_failed_pass_and_says_what_was_not_sent(box):
    class Tight(Api):
        def get(self, path, **params):
            if len(self.calls) >= 3:
                raise ft.Budget(path)
            return super().get(path, **params)
    p = ft.one_pass(Tight(), [{"symbol": "BFRG", "roles": [{"role": "long open"}]}], Clock().now)
    assert [r["kind"] for r in p["reads"]] == ["trade", "quote", "trade", "budget"] and ft.failed(p)
    assert "the rest of this pass was not sent" in p["reads"][-1]["note"]


def test_the_reader_bounds_size_and_reports_every_kind_of_answer_as_it_was():
    import httpx

    def handler(request):
        what = request.url.params["symbols"]
        if what == "BIG":
            return httpx.Response(200, content=b"x" * (ft.MAX_BYTES + 10))
        if what == "NOPE":
            return httpx.Response(403, json={"message": "subscription does not permit querying recent SIP data"})
        if what == "TEXT":
            return httpx.Response(200, content=b"not json")
        if what == "LIST":
            return httpx.Response(200, json=[1, 2])
        if what == "DOWN":
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"trades": {"A": {"t": "x"}}})
    r = ft.Reader("https://data.example", "k", "s", http=httpx.Client(transport=httpx.MockTransport(handler)))
    path = "/v2/stocks/trades/latest"
    assert r.get(path, symbols="A", feed="sip") == (200, {"trades": {"A": {"t": "x"}}})
    assert r.get(path, symbols="BIG", feed="sip") == (413, None)                     # over the cap: dropped, said
    assert r.get(path, symbols="NOPE", feed="sip") == (403, None)
    assert r.get(path, symbols="TEXT", feed="sip") == (200, None) and r.get(path, symbols="LIST", feed="sip") == (200, None)
    assert r.get(path, symbols="DOWN", feed="sip") == (0, None)
    r.close()


# ---- version 2 (2026-12-10): minute-end looks, so the 15 s candle-delivery bound can be decided -----------------------

class Slow(Api):
    """The candle of the minute that just ended appears ``after`` seconds past the minute's end (never, if None)."""
    def __init__(self, clock, after):
        super().__init__()
        self.clock, self.after = clock, after

    def get(self, path, **params):
        status, body = super().get(path, **params)
        if path.endswith("/bars") and status == 200:
            now = self.clock.at
            end = now.replace(second=0, microsecond=0)
            minute = end - timedelta(minutes=1)
            there = self.after is not None and (now - end).total_seconds() >= self.after
            bars = [{"t": minute.strftime("%Y-%m-%dT%H:%M:%SZ"), "o": 1, "h": 1, "l": 1, "c": 1, "v": 10, "n": 2}] if there else []
            body = {"bars": {s: list(bars) for s in str(params["symbols"]).split(",")}}
        return status, body


def looks_of(root):
    return [x for x in lines(root) if "look" in x]


def test_minute_end_looks_run_every_second_until_the_candle_is_held_and_then_stop(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "ELPW", "filtered", minutes_ago=30, reason=ft.fade.REPEAT_REASON)        # a long watch: its candles are read
    clock = Clock()
    api = Slow(clock, after=6.0)
    ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=1)
    got = looks_of(root)
    assert got and all(x["minute"].startswith("2026-12-07T14:59:00") and x["symbols"] == ["ELPW"] for x in got)
    held = [bool(x["reads"][0]["items"]["ELPW"]) for x in got]
    assert held[-1] is True and not any(held[:-1])                                     # it stops at the first look that holds it
    sent = [datetime.fromisoformat(x["reads"][0]["sent"]) for x in got]
    gaps = [(b - a).total_seconds() for a, b in zip(sent, sent[1:])]
    assert gaps and max(gaps) <= ft.LOOK_S + 0.5                                       # about a second apart, never 15
    first_held = datetime.fromisoformat(got[-1]["reads"][0]["received"])
    assert 6.0 <= (first_held - OPEN).total_seconds() <= 6.0 + ft.LOOK_S + 0.5         # known to within one look
    assert all(x["reads"][0]["feed"] == "sip-v1" and x["reads"][0]["kind"] == "bars" for x in got)    # the full tape only
    assert json.loads((root / "2026-12-07.status.json").read_text())["looks"] == len(got)


def test_a_candle_that_never_comes_is_looked_for_until_twenty_seconds_and_no_longer_and_the_budget_holds(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "ELPW", "filtered", minutes_ago=30, reason=ft.fade.REPEAT_REASON)
    clock = Clock()
    api = Slow(clock, after=None)
    ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=4)         # a minute of passes
    got = looks_of(root)
    for_first = [x for x in got if x["minute"].startswith("2026-12-07T14:59:00")]
    last = datetime.fromisoformat(for_first[-1]["reads"][0]["sent"])
    assert 15.0 < (last - OPEN).total_seconds() <= ft.LOOK_FOR_S + 0.5                 # past the 15 s bound, not past 20 s
    assert len(for_first) <= ft.LOOK_FOR_S / ft.LOOK_S + 1
    assert len(api.calls) <= ft.MAX_PER_MINUTE + 10                                    # one minute and a few seconds of requests
    assert (ft.LOOK_S, ft.LOOK_FROM_S, ft.LOOK_FOR_S, ft.MAX_PER_MINUTE) == (1.0, 0.3, 20.0, 60)


def test_a_refusal_met_in_a_minute_end_look_stops_the_capture_with_no_fallback(box):
    db, path, root = box
    (root / "ON").write_text("")
    alert(db, "PRE", "filtered", minutes_ago=5, reason="outside 09:30-15:44")          # never an event: no candle symbol
    alert(db, "SOLO", "open", est_entry=3.0, est_entry_at=OPEN.isoformat())            # an open short (the long watches it too)
    clock = Clock()
    api = Api({"sip": lambda n: 403 if n >= 9 else 200, "iex": 200})                   # refused from the 9th request on
    out = ft.run(api, root, path, now_fn=clock.now, sleep=clock.sleep, max_passes=50)
    assert "refused (HTTP 403)" in out and "no fallback" in out
    assert not (root / "OFF").exists()                                                 # a refusal is not a self switch-off
