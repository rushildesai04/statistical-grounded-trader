"""The registered first-event rule in the live short book (sgt.fast.first_event; owner 2026-12-07, option A).

A headline NEWS alert that qualifies as an event holds the stock's slot for the day: a later alert is recorded with
that event's row id and is not shorted. Qualification is not trade eligibility; unknown is never yes and never no;
nothing is decided with knowledge that arrived later."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from sgt.fast import exec_check as ec, fade, first_event as fe, long_shadow
from sgt.ops import approvals as ap
from sgt.ops.store import OpsStore, iso

ET = ZoneInfo("America/New_York")
DAY = "2026-11-02"                                           # a Monday session in the past


def et(hms: str) -> datetime:
    return datetime.fromisoformat(f"{DAY}T{hms}").replace(tzinfo=ET).astimezone(timezone.utc)


@pytest.fixture()
def db(tmp_path):
    d = OpsStore(tmp_path / "ops.db")
    ap.arm(d, et("09:00:00"))
    return d


class Feed:
    """A free feed with dated prints: ``quote(symbol, since=)`` returns the latest print at or before ``now`` and,
    when asked, at or after ``since`` (as the live reader does), and records what it saw."""
    since_aware = True

    def __init__(self, **prints):
        self.prints = {s: sorted((et(t), p) for t, p in v) for s, v in prints.items()}
        self.now, self.seen, self.calls = et("09:00:00"), {}, 0

    def __call__(self, symbol, since=None):
        self.calls += 1
        got = [(t, p) for t, p in self.prints.get(symbol, []) if t <= self.now and (since is None or t >= since)]
        self.seen = {symbol: {"at": iso(got[-1][0]), "px": got[-1][1]} if got else {"why": "no print"}}
        return got[-1][1] if got else None


def news(sym, posted, mid=1, **kw):
    return fade.LiveAlert(sym, "news", et(posted), "-1", mid, True, **kw)


def high(sym, posted, mid=2, **kw):
    return fade.LiveAlert(sym, "new_high", et(posted), "-1", mid, None, **kw)


def rows(db):
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM fade_trades ORDER BY id")]


def events(db):
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM alert_events ORDER BY received_at, message_id")]


def lines(db):
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM decisions ORDER BY id")]


def tick(db, feed, at, sent=None, **kw):
    feed.now = et(at)
    fade.monitor(db, (sent if sent is not None else []).append, feed, now=et(at), **kw)


def test_a_qualifying_news_alert_holds_the_slot_and_a_later_alert_is_recorded_with_its_id_not_shorted(db):
    feed, sent = Feed(CHG=[("09:59:05", 1.20), ("10:00:03", 1.04)]), []
    assert fade.on_alert(db, news("CHG", "09:58:50"), now=et("09:58:55")) == "filtered: news"
    (n,) = rows(db)
    assert (n["status"], n["reason"], n["event_q"], n["event_rule"]) == ("filtered", fade.NEWS_REASON, fe.PENDING, fe.RULE)
    tick(db, feed, "09:59:10", sent)
    (n,) = rows(db)
    assert (n["event_q"], n["event_q_px"], n["event_q_print_at"]) == (fe.QUALIFIED, 1.20, iso(et("09:59:05")))
    assert n["event_q_at"] == iso(et("09:59:10"))
    # qualification is not eligibility: the news row is still the F6 "filtered" row, never a position, never texted
    assert (n["status"], n["reason"], n["est_entry"], n["weight"]) == ("filtered", fade.NEWS_REASON, None, None)
    assert fade.on_alert(db, high("CHG", "09:59:50"), now=et("09:59:55")) == "duplicate symbol-session"
    assert len(rows(db)) == 1                                            # no row for it, as for any duplicate
    later = [e for e in events(db) if e["alert_type"] == "new_high"][0]
    assert later["status"] == "duplicate" and later["reason"].startswith(fe.LATER_REASON)
    assert f"row #{n['id']}" in later["reason"] and "09:58:50 ET" in later["reason"]
    line = [d for d in lines(db) if d["state_to"] == "duplicate"][-1]
    facts = json.loads(line["facts"])
    assert line["reason"] == fe.LATER_REASON and facts["event_id"] == n["id"] and facts["event_rule"] == fe.RULE
    tick(db, feed, "10:00:05", sent)
    assert sent == [] and [r["status"] for r in rows(db)] == ["filtered"]
    assert fade.on_alert(db, high("CHG", "09:59:50"), now=et("10:00:06")) == "already handled (duplicate)"   # delivered twice
    assert fade.on_alert(db, news("CHG", "09:58:50"), now=et("10:00:07")) == "already handled (filtered)"
    assert len(events(db)) == 2 and len(rows(db)) == 1
    q = [d for d in db.decisions("short", n["id"]) if "event_q" in (d["facts"] or "") and d["state_from"] == "filtered"]
    assert len(q) == 1                                                   # the qualification is written once


def test_a_later_alert_already_waiting_is_decided_after_the_news_alert_in_the_same_pass(db):
    """Both arrive before either entry bar: the news alert is qualified first (oldest posting first), then the later
    alert's own entry decision reads that record."""
    feed, sent = Feed(CHG=[("10:00:02", 1.20)]), []
    fade.on_alert(db, news("CHG", "09:59:40"), now=et("09:59:45"))
    assert fade.on_alert(db, high("CHG", "09:59:48"), now=et("09:59:52")).startswith("pending #")
    tick(db, feed, "09:59:58", sent)                                     # before both bars: nothing is decided
    assert [(r["event_q"], r["status"]) for r in rows(db)] == [(fe.PENDING, "filtered"), (None, "pending")]
    tick(db, feed, "10:00:05", sent)
    n, later = rows(db)
    assert n["event_q"] == fe.QUALIFIED
    assert (later["status"], later["reason"], later["event_ref"], later["event_rule"]) == ("filtered", fe.LATER_REASON, n["id"], fe.RULE)
    assert f"row #{n['id']}" in later["entry_evidence"] and later["est_entry"] is None and sent == []


@pytest.mark.parametrize("px, why", [(0.95, "price $0.95 outside $1-50"), (75.0, "price $75.00 outside $1-50")])
def test_a_news_alert_priced_outside_the_band_is_not_an_event_and_the_later_alert_trades(db, px, why):
    feed, sent = Feed(AMB=[("09:59:05", px), ("10:00:03", 1.04)]), []
    fade.on_alert(db, news("AMB", "09:58:50"), now=et("09:58:55"))
    tick(db, feed, "09:59:10", sent)
    assert rows(db)[0]["event_q"].startswith(fe.NOT_QUALIFIED) and "outside $1-50" in rows(db)[0]["event_q"]
    assert fade.on_alert(db, high("AMB", "09:59:50"), now=et("09:59:55")).startswith("pending #")
    tick(db, feed, "10:00:05", sent)
    later = rows(db)[1]
    assert (later["status"], later["est_entry"], later["event_ref"]) == ("open", 1.04, None) and len(sent) == 1


def test_a_news_alert_with_no_print_for_five_minutes_is_not_an_event(db):
    feed, sent = Feed(HLT=[("10:06:10", 2.0)]), []
    fade.on_alert(db, news("HLT", "09:58:50"), now=et("09:58:55"))
    tick(db, feed, "10:01:00", sent)
    assert rows(db)[0]["event_q"] == fe.PENDING                          # inside the five minutes: it waits
    tick(db, feed, "10:03:51", sent)
    assert rows(db)[0]["event_q"] == fe.NOT_QUALIFIED + fade.NO_PRINT_REASON
    fade.on_alert(db, high("HLT", "10:05:50"), now=et("10:05:55"))
    tick(db, feed, "10:06:12", sent)
    assert rows(db)[1]["status"] == "open" and len(sent) == 1


def test_session_boundaries(db):
    feed = Feed(AAA=[("09:30:02", 3.0)], BBB=[("15:45:02", 3.0)])
    assert fade.on_alert(db, news("PRE", "09:28:40", mid=1), now=et("09:28:45")) == "filtered: window"    # bar 09:29
    assert fade.on_alert(db, news("AAA", "09:29:40", mid=2), now=et("09:29:45")) == "filtered: news"      # bar 09:30
    assert fade.on_alert(db, news("BBB", "15:44:55", mid=3), now=et("15:44:58")) == "filtered: window"    # bar 15:45
    pre, a, b = rows(db)
    assert pre["event_q"] is None and b["event_q"] is None                # not inside the hours: never a candidate
    assert a["event_q"] == fe.PENDING
    tick(db, feed, "09:30:05")
    assert rows(db)[1]["event_q"] == fe.QUALIFIED
    # a row still undecided after the bell: the book was not reading its bar. Unknown, said so, no price asked for.
    fade.on_alert(db, news("LTE", "15:40:00", mid=4), now=et("15:40:05"))
    feed.calls = 0
    tick(db, feed, "16:00:30")
    assert rows(db)[3]["event_q"].startswith(fe.UNKNOWN + "not decided while the session was open") and feed.calls == 0


def test_unknown_qualification_is_never_yes_and_never_no(db):
    """The listener restarted after the news alert's window: the stock traded there, the entry-bar price was not read.
    A later alert is not shorted, and its record says unknown, with the news alert's row id."""
    feed, sent = Feed(RST=[("09:52:00", 1.30), ("10:00:03", 1.40)]), []
    fade.on_alert(db, news("RST", "09:50:00"), now=et("09:50:05"))
    up = et("09:58:00")
    tick(db, feed, "09:58:10", sent, up_since=up)
    n = rows(db)[0]
    assert n["event_q"].startswith(fe.UNKNOWN) and "listener was away" in n["event_q"] and n["event_q_px"] is None
    assert fade.on_alert(db, high("RST", "09:59:50"), now=et("09:59:55")).startswith("pending #")   # not a duplicate either
    tick(db, feed, "10:00:05", sent, up_since=up)
    later = rows(db)[1]
    assert (later["status"], later["reason"], later["event_ref"]) == ("skipped", fe.LATER_UNKNOWN, n["id"])
    assert later["est_entry"] is None and sent == []


def test_a_news_alert_still_undecided_makes_the_later_alert_wait_then_recorded_unknown(db, monkeypatch):
    feed, sent = Feed(BRK=[("10:00:02", 1.20)]), []
    fade.on_alert(db, news("BRK", "09:59:40"), now=et("09:59:45"))
    fade.on_alert(db, high("BRK", "09:59:48"), now=et("09:59:52"))

    def boom(*a, **k):
        raise RuntimeError("feed down")
    monkeypatch.setattr(fe, "qualify", boom)                              # the qualification cannot be made
    tick(db, feed, "10:00:05", sent)
    n, later = rows(db)
    assert n["event_q"] == fe.PENDING and later["status"] == "pending"   # inside its own minute: it waits, no entry
    tick(db, feed, "10:01:05", sent)
    later = rows(db)[1]
    assert (later["status"], later["reason"], later["event_ref"]) == ("skipped", fe.LATER_UNKNOWN, n["id"])
    assert "still undecided when this alert's registered entry minute ended" in later["entry_evidence"] and sent == []


def test_an_event_discovered_later_never_changes_a_decision_already_made(db):
    """Out of order: the later-posted alert was received and entered first. The news alert posted before it arrives
    afterwards: it is recorded as not evaluated, and the open trade is untouched."""
    feed, sent = Feed(OOO=[("10:00:02", 1.20)]), []
    fade.on_alert(db, high("OOO", "09:59:48", mid=2), now=et("09:59:52"))
    tick(db, feed, "10:00:05", sent)
    assert rows(db)[0]["status"] == "open" and len(sent) == 1
    assert fade.on_alert(db, news("OOO", "09:59:30", mid=1), now=et("10:00:30")) == "filtered: news"
    tick(db, feed, "10:00:40", sent)
    traded, n = rows(db)
    assert n["event_q"].startswith(fe.NOT_EVALUATED) and f"posted before alert #{traded['id']}" in n["event_q"]
    assert "did not know this alert" in n["event_q"] and n["event_q_at"] == iso(et("10:00:30"))
    assert (traded["status"], traded["event_ref"]) == ("open", None) and len(sent) == 1


def test_arrival_order_does_not_decide_the_event_posting_order_does(db):
    """The news alert was posted first but arrives second, before the other alert's entry: it is still the earlier
    event, and the other alert's decision (not yet made) reads it."""
    feed, sent = Feed(ORD=[("10:00:02", 1.20)]), []
    fade.on_alert(db, high("ORD", "09:59:45", mid=2), now=et("09:59:50"))
    fade.on_alert(db, news("ORD", "09:59:30", mid=1), now=et("09:59:57"))
    tick(db, feed, "10:00:05", sent)
    later, n = rows(db)
    assert n["event_q"] == fe.QUALIFIED and n["id"] > later["id"]
    assert (later["status"], later["reason"], later["event_ref"]) == ("filtered", fe.LATER_REASON, n["id"]) and sent == []
    # and a news alert posted AFTER an alert never takes that alert's slot
    feed2 = Feed(REV=[("10:00:02", 1.20)])
    fade.on_alert(db, high("REV", "09:59:30", mid=3), now=et("09:59:35"))
    fade.on_alert(db, news("REV", "09:59:45", mid=4), now=et("09:59:50"))
    tick(db, feed2, "10:00:05", sent)
    first = [r for r in rows(db) if r["symbol"] == "REV" and r["alert_type"] == "new_high"][0]
    assert first["status"] == "open" and first["event_ref"] is None and len(sent) == 1


def test_a_recovered_news_alert_uses_only_a_print_from_after_the_recovery(db):
    feed = Feed(RCV=[("09:59:10", 0.90), ("09:59:35", 1.20)], OLD=[("09:52:00", 1.2)], NON=[])
    fade.on_alert(db, news("RCV", "09:58:50", mid=1, via="replay", recovered_at=et("09:59:30")), now=et("09:59:31"))
    tick(db, feed, "09:59:32")
    assert rows(db)[0]["event_q"] == fe.PENDING                          # 0.90 printed before the recovery: not used
    tick(db, feed, "09:59:40")
    r = rows(db)[0]
    assert (r["event_q"], r["event_q_px"]) == (fe.QUALIFIED, 1.20)
    # recovered more than five minutes after it was posted: the window is not stretched
    fade.on_alert(db, news("OLD", "09:50:00", mid=2, via="replay", recovered_at=et("09:58:00")), now=et("09:58:01"))
    fade.on_alert(db, news("NON", "09:50:00", mid=3, via="replay", recovered_at=et("09:58:00")), now=et("09:58:01"))
    tick(db, feed, "09:58:05")
    old, non = rows(db)[1:]
    assert old["event_q"].startswith(fe.UNKNOWN) and non["event_q"] == fe.NOT_QUALIFIED + fade.NO_PRINT_REASON
    # a later alert that is itself recovered is recorded against the qualified event, not entered
    n_rows = len(rows(db))
    fade.on_alert(db, high("RCV", "10:00:10", mid=4, via="replay", recovered_at=et("10:02:00")), now=et("10:02:01"))
    assert len(rows(db)) == n_rows                                       # on the record below; no row, nothing to enter
    assert [e for e in events(db) if e["message_id"] == 4][0]["reason"].startswith(fe.LATER_REASON)


def test_a_news_row_from_before_the_rule_is_never_read_as_an_event(db):
    """Rows written by runner v137 and earlier have no qualification record (NULL): not qualified, not unknown."""
    with db.tx() as c:
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason, "
                  "created_at) VALUES ('LEG', ?, 'news', ?, '-1', 1, 'filtered', ?, ?)",
                  (DAY, iso(et("09:58:50")), fade.NEWS_REASON, iso(et("09:58:55"))))
    feed, sent = Feed(LEG=[("10:00:03", 1.04)]), []
    fade.on_alert(db, high("LEG", "09:59:50"), now=et("09:59:55"))
    tick(db, feed, "10:00:05", sent)
    assert rows(db)[1]["status"] == "open" and rows(db)[0]["event_q"] is None


def test_the_news_row_is_unchanged_for_the_repeat_rule_and_the_long_book(db):
    feed = Feed(CHG=[("09:59:05", 1.20)])
    fade.on_alert(db, news("CHG", "09:58:50"), now=et("09:58:55"))
    tick(db, feed, "09:59:10")
    from datetime import date
    assert fade.prior_alert(db, "CHG", date(2026, 11, 3)) == DAY          # F8 counts it, as before
    with db.tx() as c:
        got = c.execute("SELECT id FROM fade_trades f WHERE " + long_shadow.QUALIFY + " AND " + long_shadow.FIRST,
                        (*long_shadow.QUALIFY_ARGS, *long_shadow.QUALIFY_ARGS)).fetchall()
    assert [r[0] for r in got] == [rows(db)[0]["id"]]                    # still the long book's event of the day


def test_holder_orders_by_posting_time_and_prefers_qualified_then_pending_then_unknown(db):
    def put(mid, posted, q):
        with db.tx() as c:
            return c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, "
                             "reason, created_at, event_q) VALUES ('H', ?, 'news', ?, '-1', ?, 'filtered', ?, 'x', ?)",
                             (DAY, iso(et(posted)), mid, fade.NEWS_REASON, q)).lastrowid
    a = put(1, "09:40:00", fe.UNKNOWN + "x")
    with db.read() as c:
        assert fe.holder(c, "H", DAY, iso(et("09:39:59"))) is None       # nothing posted before it
        assert fe.holder(c, "H", DAY, iso(et("09:41:00")))[0] == fe.UNKNOWN
    b = put(2, "09:45:00", fe.PENDING)
    put(3, "09:46:00", fe.NOT_QUALIFIED + "price")
    put(4, "09:47:00", fe.NOT_EVALUATED + "x")
    with db.read() as c:
        assert fe.holder(c, "H", DAY, iso(et("09:50:00"))) [1]["id"] == b and fe.holder(c, "H", DAY, iso(et("09:50:00")))[0] == fe.PENDING
        assert fe.holder(c, "H", DAY, iso(et("09:44:00")))[1]["id"] == a
    q2 = put(5, "09:49:00", fe.QUALIFIED)
    q1 = put(6, "09:48:00", fe.QUALIFIED)                                 # posted earlier, stored later
    with db.read() as c:
        state, n = fe.holder(c, "H", DAY, iso(et("09:50:00")))
        assert (state, n["id"]) == (fe.QUALIFIED, q1) and q2 != q1
        assert fe.holder(c, "H", DAY, iso(et("09:48:00")), rid=q1)[0] == fe.PENDING     # a row is never its own holder
        assert fe.holder(c, "OTHER", DAY, iso(et("09:50:00"))) is None and fe.holder(c, "H", "2026-11-03", iso(et("09:50:00"))) is None


# ---- nightly: what the official bars show, and the shorts taken after a registered news event ----------------------
OPEN = pd.Timestamp(f"{DAY} 14:30", tz="UTC")                            # 09:30 ET (EST)
NIGHT = datetime(2026, 11, 3, 1, 40, tzinfo=timezone.utc)


def bars(opens=None, drop=(), flat=2.0):
    opens, out = opens or {}, []
    for m in range(390):
        if m in drop:
            continue
        o = opens.get(m, flat)
        out.append({"ts": OPEN + pd.Timedelta(minutes=m), "open": o, "high": o, "low": o, "close": o, "volume": 100.0})
    return pd.DataFrame(out)


def stored(db, sym, typ, posted, status, reason, mid, entry=None, edited=0):
    with db.tx() as c:
        return c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason, "
                         "created_at, est_entry, edited) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (sym, DAY, typ, iso(et(posted)), "-1", mid, status, reason, "x", entry, edited)).lastrowid


def one(db, rid):
    with db.tx() as c:
        return dict(c.execute("SELECT * FROM fade_trades WHERE id=?", (rid,)).fetchone())


def test_the_nightly_stamp_identifies_shorts_taken_after_a_registered_news_event_without_changing_them(db, monkeypatch):
    monkeypatch.setattr(ec, "NEWS_SINCE", "2026-11-01")                  # the test day is before the no-news rule began
    F6 = fade.NEWS_REASON
    n_yes = stored(db, "CHG", "news", "13:38:52", "filtered", F6, 1)           # entry bar 13:40 (minute 250)
    took = stored(db, "CHG", "new_high", "13:56:57", "est_closed", "stop", 2, entry=1.04)
    before = stored(db, "CHG", "volume_increasing", "13:38:29", "filtered", "price 0.9942 outside $1-50", 3)
    n_low = stored(db, "AMB", "news", "09:36:09", "filtered", F6, 4)           # entry bar 09:37, open 0.825
    took_low = stored(db, "AMB", "new_high", "12:57:47", "est_closed", "60 min", 5, entry=1.30)
    n_edit = stored(db, "EDT", "news", "10:00:00", "filtered", F6, 6, edited=1)
    n_halt = stored(db, "HLT", "news", "10:00:00", "filtered", F6, 7)
    n_none = stored(db, "NOB", "news", "10:00:00", "filtered", F6, 8)
    days = {"CHG": bars({250: 1.0046}), "AMB": bars({7: 0.825}), "EDT": bars(), "HLT": bars(drop=range(31, 40))}
    lines = ec.run(db, lambda s, d: days.get(s), lambda s, t, p: 0.01, now=NIGHT)
    assert one(db, n_yes)["event_official"] == ec.EVENT_YES + "entry bar 13:40 ET, open 1.0046"
    t = one(db, took)
    assert t["event_ref"] == n_yes and t["event_note"] == ec.EVENT_NOTE.format(id=n_yes)
    assert (t["status"], t["reason"], t["est_entry"]) == ("est_closed", "stop", 1.04)        # nothing else moves
    assert one(db, before)["event_note"] is None                                             # posted before it; never taken
    assert one(db, n_low)["event_official"] == ec.EVENT_NO + "entry bar 09:37 ET opened at 0.825, outside $1-50"
    assert one(db, took_low)["event_note"] is None and one(db, took_low)["event_ref"] is None
    assert one(db, n_edit)["event_official"].startswith(ec.EVENT_NO + "the channel edited")
    assert one(db, n_halt)["event_official"] == ec.EVENT_NO + "no official bar within 5 minutes of the alert"
    assert one(db, n_none)["event_official"] is None                                         # no bars yet: retried
    assert [x for x in lines if "NEWS alert" in x and "CHG" in x] == [
        f"CHG NEWS alert {DAY} 13:38:52 ET: registered event: entry bar 13:40 ET, open 1.0046; 1 short(s) taken after it "
        f"marked outside the tested population (#{took})"]
    assert not [x for x in ec.run(db, lambda s, d: days.get(s), lambda s, t, p: 0.01, now=NIGHT) if "NEWS alert" in x]
    late = ec.run(db, lambda s, d: days.get(s), lambda s, t, p: 0.01, now=NIGHT + timedelta(days=7))
    assert one(db, n_none)["event_official"].startswith(ec.UNKNOWN) and any("NOB" in x for x in late)


def test_the_registered_hours_bound_the_official_entry_bar():
    day = bars()
    # the entry bar is the first official minute that starts at or after the alert + 10 s (the registered builder)
    assert ec.news_event_on(day, pd.Timestamp(et("15:43:50")), DAY).startswith(ec.EVENT_YES + "entry bar 15:44")
    assert ec.news_event_on(day, pd.Timestamp(et("15:43:51")), DAY) == ec.EVENT_NO + "entry bar 15:45 ET is outside the entry hours"
    assert ec.news_event_on(bars({0: 50.0}), pd.Timestamp(et("09:29:45")), DAY).startswith(ec.EVENT_YES)
    assert ec.news_event_on(bars({0: 50.01}), pd.Timestamp(et("09:29:45")), DAY).startswith(ec.EVENT_NO)


def test_a_news_alert_the_channel_edited_before_its_entry_bar_is_not_an_event(db):
    """The registered builder leaves out edited alerts. Live knows an edit only once it happened: one made after the
    qualification changes nothing live (the nightly record says what the registered rule shows)."""
    feed = Feed(EDT=[("10:00:02", 2.0), ("10:02:02", 2.1)], LAT=[("10:00:02", 2.0), ("10:02:02", 2.1)])
    fade.on_alert(db, news("EDT", "09:59:40", mid=1), now=et("09:59:45"))
    fade.on_alert(db, news("LAT", "09:59:40", mid=2), now=et("09:59:45"))
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET edited=1 WHERE symbol='EDT'")
    tick(db, feed, "10:00:05")
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET edited=1 WHERE symbol='LAT'")          # edited after it was decided
    edt, lat = rows(db)
    assert edt["event_q"].startswith(fe.NOT_QUALIFIED + "the channel edited") and lat["event_q"] == fe.QUALIFIED
    assert fade.on_alert(db, high("EDT", "10:01:10", mid=3), now=et("10:01:15")).startswith("pending")
    assert fade.on_alert(db, high("LAT", "10:01:10", mid=4), now=et("10:01:15")) == "duplicate symbol-session"


def test_the_new_reasons_have_plain_words_on_the_site_and_a_class_in_the_coverage_line():
    from sgt.fast import coverage
    from sgt.ops import alert_feed

    assert alert_feed.why(fe.LATER_REASON) == "an earlier NEWS alert was this stock's event today: recorded, not shorted"
    assert alert_feed.why(fe.LATER_UNKNOWN).startswith("an earlier NEWS alert may have been this stock's event today")
    assert coverage.classify({"status": "filtered", "reason": fe.LATER_REASON}) == (3, "after the day's news event")
    assert coverage.classify({"status": "skipped", "reason": fe.LATER_UNKNOWN}) == (2, "news event unknown")
    assert coverage.classify({"status": "filtered", "reason": fade.NEWS_REASON}) == (3, "news")


# ---- first-event-v2 (owner 2026-12-09): a first qualifying event refused for borrow holds the day's slot ----------
NONE, FEW, PLENTY, NO_LIST = ({"ib_avail": 0, "ib_snap": "s"}, {"ib_avail": 1, "ib_snap": "s"},
                              {"ib_avail": 500000, "ib_snap": "s"}, {})


def lend(facts):
    return lambda symbol, now: dict(facts)


@pytest.mark.parametrize("facts, why", [(NONE, fade.BORROW_NONE), (FEW, fade.BORROW_FEW),
                                        (NO_LIST, fade.BORROW_UNKNOWN)])   # no list at all is the same refusal
def test_a_first_alert_refused_for_borrow_holds_the_slot_and_every_later_alert_is_recorded_not_shorted(db, facts, why):
    feed, sent = Feed(BRW=[("10:00:02", 1.20), ("10:31:02", 1.30), ("11:01:02", 1.40)]), []
    assert fade.on_alert(db, high("BRW", "09:59:48", mid=1), now=et("09:59:52")).startswith("pending #")
    tick(db, feed, "10:00:05", sent, borrow=lend(facts))
    (n,) = rows(db)
    # qualification is not permission: refused, never a position, never texted, and still the stock's event
    assert (n["status"], n["reason"], n["est_entry"]) == ("filtered", why, None) and sent == []
    assert (n["event_q"], n["event_q_px"], n["event_q_print_at"]) == (fe.QUALIFIED, 1.20, iso(et("10:00:02")))
    assert (n["event_q_at"], n["event_rule"]) == (iso(et("10:00:05")), fe.RULE_BORROW)
    # later alerts: borrow is plentiful by then, and neither of them takes the first event's place
    assert fade.on_alert(db, high("BRW", "10:30:40", mid=2), now=et("10:30:45")) == "duplicate symbol-session"
    tick(db, feed, "10:31:05", sent, borrow=lend(PLENTY))
    assert fade.on_alert(db, high("BRW", "11:00:40", mid=3), now=et("11:00:45")) == "duplicate symbol-session"
    tick(db, feed, "11:01:05", sent, borrow=lend(PLENTY))
    assert sent == [] and [(r["id"], r["status"], r["reason"]) for r in rows(db)] == [(n["id"], "filtered", why)]
    later = [e for e in events(db) if e["message_id"] in (2, 3)]
    assert len(later) == 2 and all(e["status"] == "duplicate" and e["reason"].startswith(fe.LATER_BORROW) for e in later)
    assert all(f"alert refused for borrow of 09:59:48 ET, row #{n['id']}" in e["reason"] for e in later)
    said = [d for d in lines(db) if d["state_to"] == "duplicate"]
    assert [d["reason"] for d in said] == [fe.LATER_BORROW] * 2
    assert all(json.loads(d["facts"])["event_id"] == n["id"] and json.loads(d["facts"])["event_rule"] == fe.RULE_BORROW
               for d in said)
    assert fade.on_alert(db, high("BRW", "10:30:40", mid=2), now=et("11:02:00")) == "already handled (duplicate)"
    assert fade.on_alert(db, high("BRW", "09:59:48", mid=1), now=et("11:02:01")).startswith("already handled")
    assert len(events(db)) == 3 and len(rows(db)) == 1


def test_the_borrow_refused_event_still_holds_the_slot_after_a_restart(db, tmp_path):
    feed, sent = Feed(RST=[("10:00:02", 1.20), ("10:31:02", 1.30)]), []
    fade.on_alert(db, high("RST", "09:59:48", mid=1), now=et("09:59:52"))
    tick(db, feed, "10:00:05", sent, borrow=lend(NONE))
    again = OpsStore(tmp_path / "ops.db")                                  # a new process: only the file is left
    assert fade.on_alert(again, high("RST", "10:30:40", mid=2), now=et("10:30:45")) == "duplicate symbol-session"
    tick(again, feed, "10:31:05", sent, borrow=lend(PLENTY), up_since=et("10:30:00"))
    assert sent == [] and [r["status"] for r in rows(again)] == ["filtered"]
    assert [e["reason"].startswith(fe.LATER_BORROW) for e in events(again) if e["message_id"] == 2] == [True]


@pytest.mark.parametrize("px, edited", [(0.95, 0), (75.0, 0), (1.20, 1)])
def test_a_first_alert_that_does_not_qualify_holds_nothing_and_the_later_alert_trades_as_before(db, px, edited):
    """Outside the price band the borrow check is never reached; an alert the channel edited is left out by the
    registered builder. Neither is an event, so a later alert of the day is decided on its own evidence."""
    feed, sent = Feed(NQ=[("10:00:02", px), ("10:31:02", 1.30)]), []
    fade.on_alert(db, high("NQ", "09:59:48", mid=1), now=et("09:59:52"))
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET edited=? WHERE symbol='NQ'", (edited,))
    tick(db, feed, "10:00:05", sent, borrow=lend(NONE))
    (n,) = rows(db)
    assert n["status"] == "filtered" and sent == []
    if edited:
        assert n["reason"] == fade.BORROW_NONE and n["event_q"].startswith(fe.NOT_QUALIFIED + "the channel edited")
    else:
        assert n["reason"].startswith("price ") and n["event_q"] is None
    assert fade.on_alert(db, high("NQ", "10:30:40", mid=2), now=et("10:30:45")).startswith("pending #")
    tick(db, feed, "10:31:05", sent, borrow=lend(PLENTY))
    assert rows(db)[1]["status"] == "open" and rows(db)[1]["event_ref"] is None and len(sent) == 1


def test_a_borrow_refusal_from_before_this_version_is_never_read_as_an_event(db):
    """Rows refused for borrow by runner v144 and earlier carry no qualification record (NULL): they hold nothing,
    and no historical trade or record is rewritten."""
    old = stored(db, "OLD", "new_high", "09:58:50", "filtered", fade.BORROW_NONE, 1)
    feed, sent = Feed(OLD=[("10:31:02", 1.30)]), []
    assert fade.on_alert(db, high("OLD", "10:30:40", mid=2), now=et("10:30:45")).startswith("pending #")
    tick(db, feed, "10:31:05", sent, borrow=lend(PLENTY))
    assert rows(db)[1]["status"] == "open" and len(sent) == 1
    assert (one(db, old)["event_q"], one(db, old)["event_rule"], one(db, old)["status"]) == (None, None, "filtered")


def test_the_slot_follows_the_posting_time_when_alerts_arrive_out_of_order(db):
    """The alert posted LATER arrived first and was refused for borrow. The alert posted before it arrives afterwards:
    the refused one was never posted before it, so it holds nothing against it (posting order, never arrival order).
    An alert posted after the refused one is recorded, not shorted, whenever it arrives."""
    feed, sent = Feed(OOO=[("10:00:02", 1.20), ("10:00:20", 1.21)]), []
    fade.on_alert(db, high("OOO", "09:59:48", mid=2), now=et("09:59:52"))
    tick(db, feed, "10:00:05", sent, borrow=lend(NONE))
    held = rows(db)[0]
    assert (held["reason"], held["event_q"]) == (fade.BORROW_NONE, fe.QUALIFIED)
    assert fade.on_alert(db, high("OOO", "09:59:30", mid=1), now=et("10:00:10")).startswith("pending #")
    tick(db, feed, "10:00:25", sent, borrow=lend(PLENTY))
    early = rows(db)[1]
    assert early["reason"] != fe.LATER_BORROW and early["event_ref"] is None and early["status"] == "open"
    with db.read() as c:
        assert fe.holder(c, "OOO", DAY, iso(et("09:59:30"))) is None
        assert fe.holder(c, "OOO", DAY, iso(et("10:15:00")))[1]["id"] == held["id"]
    # delivered late and out of order, a posting after the refused one is still "later"
    assert fade.on_alert(db, high("LAT", "09:59:48", mid=3), now=et("09:59:52")).startswith("pending #")


def test_an_earlier_news_event_and_a_borrow_refusal_each_say_what_they_are(db):
    """Two event rows on one stock-day: the earliest posted one is the event, and the record names its kind."""
    news_row = stored(db, "TWO", "news", "09:40:00", "filtered", fade.NEWS_REASON, 1)
    brw_row = stored(db, "TWO", "new_high", "09:45:00", "filtered", fade.BORROW_FEW, 2)
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET event_q=?, event_rule=? WHERE id=?", (fe.QUALIFIED, fe.RULE_BORROW, brw_row))
    with db.read() as c:
        state, n = fe.holder(c, "TWO", DAY, iso(et("10:00:00")))
        assert (state, n["id"]) == (fe.QUALIFIED, brw_row)                # the news row has no record: not an event
        assert fe.later_reason(n) == fe.LATER_BORROW and fe.rule_of(n) == fe.RULE_BORROW
        assert fe.said(n).startswith("alert refused for borrow of 09:45:00 ET")
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET event_q=?, event_rule=? WHERE id=?", (fe.QUALIFIED, fe.RULE, news_row))
    with db.read() as c:
        state, n = fe.holder(c, "TWO", DAY, iso(et("10:00:00")))
        assert (state, n["id"]) == (fe.QUALIFIED, news_row)
        assert fe.later_reason(n) == fe.LATER_REASON and fe.rule_of(n) == fe.RULE
        assert fe.said(n).startswith("NEWS alert of 09:40:00 ET")


# ---- first-event-v3 (owner 2026-12-09, decision D3): unknown beta and book off hold the slot as well --------------
def test_a_first_alert_refused_while_the_book_is_off_holds_the_slot_and_the_later_alert_is_not_shorted(db):
    """Until first-event-v3 this refusal wrote no event record, and a later alert of the day could be shorted once
    the book was back on. The refusal is written after the entry print was read inside the band: an event."""
    feed, sent = Feed(OFF=[("10:00:02", 1.20), ("10:31:02", 1.30)]), []
    fade.on_alert(db, high("OFF", "09:59:48", mid=1), now=et("09:59:52"))
    db.set_flag(fade.OFF_FLAG, "1")
    tick(db, feed, "10:00:05", sent, borrow=lend(PLENTY))
    db.set_flag(fade.OFF_FLAG, "0")                              # back on: the later alert still cannot stand in
    (n,) = rows(db)
    assert (n["status"], n["reason"], n["est_entry"]) == ("filtered", fade.OFF_REASON, None) and sent == []
    assert (n["event_q"], n["event_q_px"], n["event_rule"]) == (fe.QUALIFIED, 1.20, fe.RULE_PERMISSION)
    assert fade.on_alert(db, high("OFF", "10:30:40", mid=2), now=et("10:30:45")) == "duplicate symbol-session"
    tick(db, feed, "10:31:05", sent, borrow=lend(PLENTY))
    assert sent == [] and len(rows(db)) == 1
    (later,) = [e for e in events(db) if e["message_id"] == 2]
    assert later["status"] == "duplicate" and later["reason"].startswith(fe.LATER_OFF)
    assert f"alert refused while the book was off of 09:59:48 ET, row #{n['id']}" in later["reason"]
    (said,) = [d for d in lines(db) if d["state_to"] == "duplicate"]
    assert said["reason"] == fe.LATER_OFF and json.loads(said["facts"])["event_rule"] == fe.RULE_PERMISSION


def test_a_first_alert_refused_for_unknown_beta_holds_the_slot_once_the_refusal_is_written(db):
    """The beta is read again on every pass of the five minutes; nothing is written and nothing is held while the
    alert waits. The refusal is written after the five minutes, with the entry print that was in hand."""
    feed, sent, none = Feed(NB=[("10:00:02", 1.20), ("10:31:02", 1.30)]), [], (lambda symbol, now: None)
    fade.on_alert(db, high("NB", "09:59:48", mid=1), now=et("09:59:52"))
    tick(db, feed, "10:00:05", sent, borrow=lend(PLENTY), beta=none)
    assert (rows(db)[0]["status"], rows(db)[0]["event_q"]) == ("pending", None)
    tick(db, feed, "10:04:55", sent, borrow=lend(PLENTY), beta=none)
    (n,) = rows(db)
    assert (n["status"], n["reason"], n["est_entry"]) == ("filtered", fade.BETA_UNKNOWN, None) and sent == []
    assert (n["event_q"], n["event_q_px"], n["event_rule"]) == (fe.QUALIFIED, 1.20, fe.RULE_PERMISSION)
    assert fade.on_alert(db, high("NB", "10:30:40", mid=2), now=et("10:30:45")) == "duplicate symbol-session"
    tick(db, feed, "10:31:05", sent, borrow=lend(PLENTY), beta=lambda symbol, now: 1.2)
    assert sent == [] and len(rows(db)) == 1
    (later,) = [e for e in events(db) if e["message_id"] == 2]
    assert later["reason"].startswith(fe.LATER_BETA) and "alert refused for unknown beta of 09:59:48 ET" in later["reason"]


@pytest.mark.parametrize("why", [fade.OFF_REASON, fade.BETA_UNKNOWN])
def test_an_off_or_unknown_beta_refusal_from_before_this_version_is_never_read_as_an_event(db, why):
    """Rows refused by runner v146 and earlier carry no qualification record (NULL): they hold nothing, and no
    historical trade or record is rewritten."""
    old = stored(db, "OLD", "new_high", "09:58:50", "filtered", why, 1)
    feed, sent = Feed(OLD=[("10:31:02", 1.30)]), []
    assert fade.on_alert(db, high("OLD", "10:30:40", mid=2), now=et("10:30:45")).startswith("pending #")
    tick(db, feed, "10:31:05", sent, borrow=lend(PLENTY))
    assert rows(db)[1]["status"] == "open" and len(sent) == 1
    assert (one(db, old)["event_q"], one(db, old)["event_rule"], one(db, old)["status"]) == (None, None, "filtered")


def test_an_edited_alert_refused_while_the_book_is_off_is_not_an_event_and_holds_nothing(db):
    feed, sent = Feed(ED=[("10:00:02", 1.20), ("10:31:02", 1.30)]), []
    fade.on_alert(db, high("ED", "09:59:48", mid=1), now=et("09:59:52"))
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET edited=1 WHERE symbol='ED'")
    db.set_flag(fade.OFF_FLAG, "1")
    tick(db, feed, "10:00:05", sent, borrow=lend(PLENTY))
    db.set_flag(fade.OFF_FLAG, "0")
    assert rows(db)[0]["event_q"].startswith(fe.NOT_QUALIFIED + "the channel edited")
    assert fade.on_alert(db, high("ED", "10:30:40", mid=2), now=et("10:30:45")).startswith("pending #")


def test_refusals_made_before_the_entry_print_is_read_still_hold_nothing(db):
    """High beta is refused BEFORE the entry print is read: no price, so qualification was never established and the
    row carries no event record (decision D3 covers the refusals written after the print only)."""
    feed, sent = Feed(HB=[("10:00:02", 1.20), ("10:31:02", 1.30)]), []
    fade.on_alert(db, high("HB", "09:59:48", mid=1), now=et("09:59:52"))
    tick(db, feed, "10:00:05", sent, borrow=lend(PLENTY), beta=lambda symbol, now: 9.0)
    (n,) = rows(db)
    assert (n["status"], n["reason"], n["event_q"]) == ("filtered", fade.BETA_REASON, None)
    assert fade.on_alert(db, high("HB", "10:30:40", mid=2), now=et("10:30:45")).startswith("pending #")


def test_the_v3_reasons_have_plain_words_on_the_site_and_a_class_in_the_coverage_line():
    from sgt.fast import coverage
    from sgt.ops import alert_feed

    assert alert_feed.why(fe.LATER_OFF) == ("an earlier alert was this stock's event today (it was refused while the "
                                            "book was off): recorded, not shorted")
    assert alert_feed.why(fe.LATER_BETA) == ("an earlier alert was this stock's event today (it was refused for "
                                             "unknown beta): recorded, not shorted")
    assert coverage.classify({"status": "filtered", "reason": fe.LATER_OFF}) == (3, "after the day's event (refused, book off)")
    assert coverage.classify({"status": "filtered", "reason": fe.LATER_BETA}) == (
        3, "after the day's event (refused for unknown beta)")
    assert "first-event-v3" in fade.RULE_VERSION and "first-event-v3" in fe.RULE_PERMISSION
    assert set(fade.PERMISSION_REASONS) == {*fade.BORROW_REASONS, fade.BETA_UNKNOWN, fade.OFF_REASON}


def test_the_nightly_stamp_marks_a_short_taken_after_a_borrow_refused_event_without_changing_it(db, monkeypatch):
    """JZ 2026-12-08: refused for borrow at 10:53, shorted on the 14:41 alert (before first-event-v2). The nightly
    check stamps the refused row from official bars and marks the later short; status, result and membership stay."""
    monkeypatch.setattr(ec, "BORROW_SINCE", "2026-11-01")
    first = stored(db, "JZZ", "new_high", "10:53:10", "filtered", fade.BORROW_NONE, 1)       # entry bar 10:54 (min 84)
    took = stored(db, "JZZ", "new_high", "14:41:05", "est_closed", "60 min", 2, entry=1.33)
    alone = stored(db, "ALN", "new_high", "10:53:10", "filtered", fade.BORROW_NONE, 3)       # no later short: no stamp
    low = stored(db, "LOW", "new_high", "10:53:10", "filtered", fade.BORROW_FEW, 4)          # entry bar opened at 0.8
    took_low = stored(db, "LOW", "new_high", "14:41:05", "est_closed", "stop", 5, entry=1.10)
    days = {"JZZ": bars({84: 1.35}), "ALN": bars({84: 1.35}), "LOW": bars({84: 0.8})}
    out = ec.run(db, lambda s, d: days.get(s), lambda s, t, p: 0.01, now=NIGHT)
    assert one(db, first)["event_official"] == ec.EVENT_YES + "entry bar 10:54 ET, open 1.35"
    t = one(db, took)
    assert t["event_ref"] == first and t["event_note"] == ec.EVENT_NOTE_BORROW.format(id=first)
    assert (t["status"], t["reason"], t["est_entry"]) == ("est_closed", "60 min", 1.33)      # nothing else moves
    assert (one(db, first)["status"], one(db, first)["reason"], one(db, first)["event_q"]) == ("filtered", fade.BORROW_NONE, None)
    assert one(db, alone)["event_official"] is None
    assert one(db, low)["event_official"].startswith(ec.EVENT_NO) and one(db, took_low)["event_note"] is None
    assert [x for x in out if "JZZ" in x and "refused for borrow" in x] == [
        f"JZZ alert refused for borrow {DAY} 10:53:10 ET: registered event: entry bar 10:54 ET, open 1.35; 1 short(s) "
        f"taken after it marked outside the tested population (#{took})"]
    again = ec.run(db, lambda s, d: days.get(s), lambda s, t, p: 0.01, now=NIGHT)
    assert not [x for x in again if "refused for borrow" in x]                               # written once


def test_the_borrow_reasons_have_plain_words_on_the_site_and_a_class_in_the_coverage_line():
    from sgt.fast import coverage
    from sgt.ops import alert_feed

    assert alert_feed.why(fe.LATER_BORROW) == ("an earlier alert was this stock's event today (it was refused for "
                                               "borrow): recorded, not shorted")
    assert coverage.classify({"status": "filtered", "reason": fe.LATER_BORROW}) == (3, "after the day's event (refused for borrow)")
    assert "first-event-v2" in fade.RULE_VERSION and "first-event-v2" in fe.RULE_BORROW
