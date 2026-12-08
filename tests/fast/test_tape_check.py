"""Official-tape stop check (owner 2026-11-17, decision 3A; MPU: the free feed never showed the print over the stop)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from sgt.fast import est_costs, fade, tape_check as tc
from sgt.fast.fade_rule import VETO, VETO_EXIT
from sgt.ops.store import OpsStore, iso

IN = datetime(2026, 11, 17, 15, 3, 11, tzinfo=timezone.utc)        # 10:03:11 ET, short 1.54 -> stop 1.848
STOP = 1.54 * 1.2


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def short(db, status="open", reason=VETO, exit_at=None, exit_px=None, sym="MPU", entry=1.54, mid=1):
    with db.tx() as c:
        return c.execute(
            "INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason, weight,"
            " est_entry, est_entry_at, est_last, est_exit, est_exit_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sym, "2026-11-17", "gaining_momentum", iso(IN - timedelta(seconds=69)), "-1", mid, status, reason, 0.0125,
             entry, iso(IN), exit_px or entry, exit_px, None if exit_at is None else iso(exit_at), iso(IN))).lastrowid


def row(db, rid):
    with db.tx() as c:
        return dict(c.execute("SELECT * FROM fade_trades WHERE id=?", (rid,)).fetchone())


def tape(*bars_):
    """Official bars as (HH:MM ET, open, high)."""
    f = pd.DataFrame([{"ts": pd.Timestamp(f"2026-11-17 {hm}", tz="America/New_York").tz_convert("UTC"), "open": o,
                       "high": h} for hm, o, h in bars_])
    calls = []

    def bars(symbol, start, end):
        calls.append((symbol, start, end))
        return f
    bars.calls = calls
    return bars


MPU = tape(("10:03", 1.60, 2.50), ("10:04", 1.51, 1.58), ("10:37", 1.64, 1.81), ("10:54", 1.81, 2.05),
           ("10:55", 1.97, 2.01), ("11:03", 1.74, 1.75))


def at(hm):
    return pd.Timestamp(f"2026-11-17 {hm}", tz="America/New_York").tz_convert("UTC").to_pydatetime()


def test_first_cross_skips_the_entry_minute_and_fills_at_the_stop_or_the_gap_open():
    f = MPU("MPU", IN, at("11:30"))
    assert tc.first_cross(f, IN, at("11:30"), STOP) == (at("10:54"), pytest.approx(STOP))   # 10:03's 2.50 is not read
    assert tc.first_cross(f, IN, at("10:54"), STOP) is None                                 # only bars before `before`
    gap = tape(("10:10", 2.00, 2.10))("X", IN, at("11:00"))
    assert tc.first_cross(gap, IN, at("11:00"), STOP) == (at("10:10"), 2.00)               # opened over the stop
    assert tc.first_cross(None, IN, at("11:00"), STOP) is None
    assert tc.first_cross(pd.DataFrame({"ts": ["x"], "open": ["y"], "high": [None]}), IN, at("11:00"), STOP) is None
    assert tc.first_cross(pd.DataFrame({"ts": [at("10:10")], "close": [9.0]}), IN, at("11:00"), STOP) is None
    bad = pd.DataFrame({"ts": [at("10:10"), at("10:11")], "open": [-1.0, 3.0], "high": [9.0, 2.0]})   # not sane bars
    assert tc.first_cross(bad, IN, at("11:00"), STOP) is None


def test_an_open_short_is_closed_at_the_stop_once_the_official_tape_shows_it(db):
    rid = short(db)
    sent = []
    assert tc.check(db, sent.append, MPU, now=at("11:00")) == 0          # 10:54 is not 16 minutes old at 11:00
    assert row(db, rid)["status"] == "open" and MPU.calls[-1][2] == at("10:44")
    assert tc.check(db, sent.append, MPU, now=at("11:11")) == 1
    r = row(db, rid)
    assert (r["status"], r["reason"]) == ("est_closed", tc.LATE) and r["est_exit"] == pytest.approx(STOP)
    assert r["est_exit_at"] == iso(at("10:54"))
    cost = est_costs.cost("short", "MPU", iso(IN), 1.54)
    from sgt.ops.sms_style import bold

    usd = (-0.2 - cost) * 0.0125 * fade.nav(db)
    # 2026-12-08: the short wording. Owner 2026-12-07 (ICCM): the booked price is the rule's assumption and is not
    # worded as a cover; a result booked afterwards is a reconstructed result, never "closed"
    assert len(sent) == 1 and sent[0].startswith(
        f"[SGT] 🛑 {bold('MPU short')}: reconstructed result, an estimated {bold(f'${abs(usd):,.0f} loss')} "
        f"({0.2 + cost:.1%} after costs).\n")
    assert "The official tape crossed our stop ($1.848) at 10:54 ET. Our live feed did not show it; it was booked 17 min later." in sent[0]
    assert "The price used is the rule's (the stop level, $1.848), not an observed fill." in sent[0]
    assert "bought back" not in sent[0] and "closed with" not in sent[0] and "covered" not in sent[0]
    # 2026-12-07: the day line counts this closed trade beside its own dollars; nothing else is open, so nothing more
    assert f"Today's shorts so far: 1 closed, -${abs(usd):,.0f}.\n" in sent[0] and "still open" not in sent[0]
    assert tc.check(db, sent.append, MPU, now=at("11:12")) == 0 and len(sent) == 1          # once


def test_a_timer_cover_after_an_official_stop_is_corrected_once(db):
    """MPU as it happened: covered 1.70 on the timer at 11:03, the official tape had crossed the stop at 10:54."""
    rid = short(db, status="est_closed", reason="60 min", exit_at=at("11:03"), exit_px=1.70)
    sent = []
    assert tc.check(db, sent.append, MPU, now=at("11:09")) == 0          # 10:54 not yet free at 11:09
    assert tc.check(db, sent.append, MPU, now=at("11:11")) == 1
    r = row(db, rid)
    assert (r["status"], r["reason"]) == ("est_closed", tc.LATE) and r["est_exit"] == pytest.approx(STOP)
    cost = est_costs.cost("short", "MPU", iso(IN), 1.54)
    (text,) = sent
    from sgt.ops.sms_style import bold

    usd = (-0.2 - cost) * 0.0125 * fade.nav(db)
    # 2026-12-08: the short wording of a correction: what changed, why, what the new price is
    assert text.startswith(f"[SGT] ✏️ {bold('Correction: MPU short')} is now an estimated "
                           f"{bold(f'${abs(usd):,.0f} loss')} ({0.2 + cost:.1%} after costs), not the "
                           f"{(1.54 - 1.70) / 1.54 - cost:+.1%} texted earlier.\n")
    assert "The official tape shows our stop ($1.848) traded at 10:54 ET, before our exit. Our live feed did not show it." in text
    assert "The new price is the rule's ($1.848), not an observed fill. A late correction, not stop protection." in text
    assert "we covered" not in text and "closed" not in text
    assert tc.check(db, sent.append, MPU, now=at("11:20")) == 0 and len(sent) == 1
    assert fade.day_est_pnl(db, "2026-11-17") == pytest.approx((-0.2 - cost) * 0.0125)     # the day's estimate follows


def test_a_cross_after_the_cover_or_a_live_stop_changes_nothing(db):
    late = tape(("11:10", 1.80, 2.20))                                                    # after the 11:03 cover
    rid = short(db, status="est_closed", reason="60 min", exit_at=at("11:03"), exit_px=1.70)
    sent = []
    assert tc.check(db, sent.append, late, now=at("11:40")) == 0 and row(db, rid)["reason"] == "60 min"
    stopped = short(db, status="est_closed", reason="stop", exit_at=at("10:55"), exit_px=1.90, sym="AAA", mid=2)
    assert tc.check(db, sent.append, MPU, now=at("11:15")) == 1                             # only the first row
    assert row(db, stopped)["reason"] == "stop" and row(db, stopped)["est_exit"] == 1.90


def test_the_owners_no_and_the_close_are_correctable_and_old_rows_are_left_alone(db):
    a = short(db, status="est_closed", reason=VETO_EXIT, exit_at=at("11:00"), exit_px=1.75, sym="AAA", mid=2)
    b = short(db, status="est_closed", reason="close", exit_at=at("11:02"), exit_px=1.75, sym="BBB", mid=3)
    old = short(db, status="est_closed", reason="60 min", exit_at=at("11:03"), exit_px=1.70, sym="OLD", mid=4)
    sent = []
    assert tc.check(db, sent.append, MPU, now=at("11:12")) == 3
    assert {row(db, x)["reason"] for x in (a, b, old)} == {tc.LATE}
    stale = short(db, status="est_closed", reason="60 min", exit_at=at("11:03"), exit_px=1.70, sym="ZZZ", mid=5)
    assert tc.check(db, sent.append, MPU, now=at("11:50")) == 0                             # past the recheck window
    assert row(db, stale)["reason"] == "60 min"


def test_one_bad_trade_or_a_dead_feed_never_stops_the_others(db, caplog):
    short(db, sym="BAD", mid=2)
    good = short(db, sym="MPU", mid=3)

    def bars(symbol, start, end):
        if symbol == "BAD":
            raise RuntimeError("feed down")
        return MPU(symbol, start, end)
    sent = []
    assert tc.check(db, sent.append, bars, now=at("11:11")) == 1
    assert row(db, good)["reason"] == tc.LATE and "official-tape check failed for fade" in caplog.text
    assert tc.check(db, sent.append, lambda *a: pd.DataFrame(), now=at("11:30")) == 0


def test_a_pending_no_is_expired_when_the_trade_is_closed_late(db):
    rid = short(db)
    with db.tx() as c:
        c.execute("INSERT INTO approvals(code, strategy, kind, period, summary, payload, created_at, expires_at, status)"
                  " VALUES ('A1', ?, 'fadeexit', 'p', 's', '{}', ?, ?, 'pending')",
                  (f"fade:{rid}", iso(IN), iso(IN + timedelta(hours=2))))
    tc.check(db, [].append, MPU, now=at("11:11"))
    with db.tx() as c:
        assert c.execute("SELECT status, result FROM approvals").fetchone()[:] == ("expired", "trade closed")


def test_the_listeners_official_bar_fetcher_asks_for_the_official_feed_and_tolerates_junk():
    import sys
    from pathlib import Path

    import httpx

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import fade_live as fl

    t0 = datetime(2026, 11, 17, 15, 4, tzinfo=timezone.utc)
    good = [{"t": (t0 + timedelta(minutes=i)).isoformat(), "o": 1.5 + i / 100, "h": 1.6 + i / 100, "l": 1.4, "c": 1.5,
             "v": 100} for i in range(5)]
    junk = [{"t": "x", "o": "bad"}, "junk", {"t": 5, "o": 1, "h": 2, "l": 1, "c": 1}, {"t": t0.isoformat(), "o": True,
                                                                                    "h": 2, "l": 1, "c": 1}]
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(dict(req.url.params))
        if "DOWN" in req.url.path:
            raise httpx.ConnectTimeout("slow")
        if "LATE" in req.url.path:
            return httpx.Response(403, json={"message": "subscription does not permit querying recent SIP data"})
        return httpx.Response(200, json={"bars": good + junk} if "MPU" in req.url.path else ["no"])

    bars = fl.official_bars(httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)))
    b = bars("MPU", t0, t0 + timedelta(minutes=10))
    assert len(b) == 5 and list(b.columns) == ["ts", "open", "high", "low", "close"] and b.ts.is_monotonic_increasing
    assert seen["feed"] == "sip" and seen["timeframe"] == "1Min" and seen["limit"] == "1000"
    assert bars("ODD", t0, t0).empty and bars("DOWN", t0, t0).empty and bars("LATE", t0, t0).empty
    # end to end with the check: the fetched bars close an open short at its stop
    assert tc.first_cross(b, t0 - timedelta(minutes=1), t0 + timedelta(minutes=10), 1.63) == (t0 + timedelta(minutes=3), 1.63)


def test_a_trade_younger_than_the_official_delay_costs_no_request(db):
    rid = short(db)
    feed = tape(("10:10", 2.00, 2.10))
    assert tc.check(db, [].append, feed, now=IN + timedelta(minutes=10)) == 0 and feed.calls == []
    assert tc.check(db, [].append, feed, now=IN + timedelta(minutes=30)) == 1 and len(feed.calls) == 1
    assert row(db, rid)["est_exit"] == 2.00


def test_a_stop_booked_afterwards_is_never_texted_as_a_cover_and_says_what_our_feed_last_showed(db):
    """ICCM 2026-12-07: short 1.205 at 09:51:08 ET, stop 1.446. The official tape crossed it at 10:01:45 for six
    seconds; the one-exchange feed's highest print was 1.435 and its last, at 10:13:53, was 1.08. The check booked the
    stop at 10:17:10 and the text said "Shorted $1.21 -> bought back $1.45": a price nothing of ours saw, worded as an
    execution, sent while the market was 1.08 x 1.09."""
    from sgt.fast import fade_texts as ft

    assert ft.LATE_STOP == tc.LATE                        # one label: the text's wording hangs on it
    day = lambda hm: pd.Timestamp(f"2026-12-07 {hm}", tz="America/New_York").tz_convert("UTC").to_pydatetime()  # noqa: E731
    with db.tx() as c:
        rid = c.execute(
            "INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason, weight,"
            " est_entry, est_entry_at, est_last, est_last_print_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("ICCM", "2026-12-07", "volume_increasing", iso(day("09:50:10")), "-1", 9, "open", VETO, 0.0125, 1.205,
             iso(day("09:51:08")), 1.08, iso(day("10:13:53")), iso(day("09:50:17")))).lastrowid
    f = pd.DataFrame([{"ts": pd.Timestamp(day("10:00")), "open": 1.36, "high": 1.43},
                      {"ts": pd.Timestamp(day("10:01")), "open": 1.405, "high": 1.47}])
    sent = []
    assert tc.check(db, sent.append, lambda s, a, b: f, now=day("10:17:10")) == 1
    (text,) = sent
    # 2026-12-08: the short wording, with every part the 12-07 record asked for: the crossing, when it was found,
    # that the price is the rule's, and what our own feed was showing
    assert "bought back" not in text and "closed with" not in text and "reconstructed result" in text
    assert "The official tape crossed our stop ($1.446) at 10:01 ET. Our live feed did not show it; it was booked 16 min later." in text
    assert "The price used is the rule's (the stop level, $1.446), not an observed fill. Our live feed last showed $1.08 at 10:13 ET." in text
    r = row(db, rid)                                      # the record itself is unchanged by the wording
    assert (r["status"], r["reason"]) == ("est_closed", tc.LATE) and r["est_exit"] == pytest.approx(1.205 * 1.2)
    assert '"est_last": 1.08' in r["exit_rev"] and r["est_exit_at"] == iso(day("10:01"))


def test_a_stop_booked_at_a_gap_open_says_so_and_a_live_exit_keeps_its_own_words(db):
    from sgt.fast import fade_texts as ft

    r = {"symbol": "GAPX", "est_last": None, "est_last_print_at": None}
    gap = ft.out_text(r, 2.00, 2.60, tc.LATE, -30.0, -30.0, 1)
    assert "reconstructed exit by rule at $2.60 (that minute's open, above the stop), not an observed fill" in gap
    assert "last print" not in gap                        # no live print on the row: the line is left out, never guessed
    bad = ft.out_text({"symbol": "GAPX", "est_last": 2.1, "est_last_print_at": "not a time"}, 2.00, 2.40, tc.LATE, -20.0, -20.0, 1)
    assert "reconstructed exit by rule at $2.40 (the stop level)" in bad and "last print" not in bad      # unreadable: left out
    live = ft.out_text(r, 2.00, 2.45, "stop", -22.0, -22.0, 1)                               # seen live: a cover, as before
    assert "Paper short reference $2.00 → estimated cover $2.45 · 🛑 stop triggered: price rose 20% over our short" in live
    assert "    Estimated cover $2.45:" in live and "bought back" not in live and "filled" not in live
