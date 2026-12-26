from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_live as fl  # noqa: E402

from sgt.fast import scanner  # noqa: E402
from sgt.ops.store import OpsStore  # noqa: E402

OPEN = pd.Timestamp("2026-11-09 14:30", tz="UTC")          # 09:30 ET


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


@pytest.fixture(autouse=True)
def active(monkeypatch):
    """The trading rules stay tested for when the scanner resumes (paused since amendment A2; see the pause test)."""
    monkeypatch.setattr(scanner, "ACTIVE", True)


def tape(n=30, spike=True, start=OPEN):
    """Flat $5 tape for n bars; the last bar spikes +6% on 10x volume to a new high when ``spike``."""
    rows = [{"ts": start + pd.Timedelta(minutes=i), "open": 5.0, "high": 5.05, "low": 4.95, "close": 5.0,
             "volume": 1000} for i in range(n)]
    if spike:
        rows[-1].update(open=5.1, high=5.35, close=5.3, volume=10_000)
    return pd.DataFrame(rows)


def after(f):
    return (f.ts.iloc[-1] + pd.Timedelta(minutes=1, seconds=5)).to_pydatetime()


def test_detect_the_tested_spike_only_on_complete_bars():
    f = tape()
    ev = scanner.detect(f, after(f))
    assert (ev["bar_ts"], ev["signal_px"]) == (f.ts.iloc[-1], 5.3)     # 2026-12-25: evidence fields ride along
    assert scanner.detect(f, f.ts.iloc[-1].to_pydatetime() + timedelta(seconds=30)) is None    # bar still open
    assert scanner.detect(tape(spike=False), after(tape(spike=False))) is None
    weak = tape()
    weak.loc[weak.index[-1], "volume"] = 3000                                                  # 3x, not 5x
    assert scanner.detect(weak, after(weak)) is None
    early = tape(n=4)                                                                          # < 10 prior bars
    assert scanner.detect(early, after(early)) is None
    pricey = tape()
    pricey[["open", "high", "low", "close"]] *= 20                                             # $100+: outside $1-50
    assert scanner.detect(pricey, after(pricey)) is None


def test_tradable_symbols():
    assert scanner.tradable_symbol("ABCD") and scanner.tradable_symbol("MF")
    assert not scanner.tradable_symbol("CINGW") and not scanner.tradable_symbol("abc") and not scanner.tradable_symbol("A.B")


def test_book_entry_stop_exit_caps_and_first_event(db, monkeypatch):
    f = tape()
    ev = scanner.detect(f, after(f))
    now = after(f)
    assert scanner.record(db, "SPK", ev, now) and not scanner.record(db, "SPK", ev, now)    # first per symbol-day
    start = (ev["bar_ts"] + pd.Timedelta(minutes=1)).to_pydatetime()
    prints = {"t": start - timedelta(seconds=10), "p": 5.3}

    def quote(symbol, since=None):
        return None if since is not None and prints["t"] < since else prints["p"]
    quote.since_aware = True
    sent = []
    scanner.step(db, quote, start + timedelta(seconds=3), sent.append)
    with db.tx() as c:
        assert c.execute("SELECT status FROM scan_trades").fetchone()[0] == "pending"           # stale print: wait
    prints.update(t=start + timedelta(seconds=4), p=5.4)
    scanner.step(db, quote, start + timedelta(seconds=10), sent.append)
    assert len(sent) == 1 and sent[0].startswith("[SGT] 🔎 SCANNER SHORT SPK @ $5.40") and "stop $6.48" in sent[0]
    prints.update(p=6.5)                                                                       # +20.4%: stop
    scanner.step(db, quote, start + timedelta(minutes=3), sent.append)
    assert len(sent) == 2 and sent[1].startswith("[SGT] 🔎 SCANNER OUT SPK · lost -20.4%") and "stop hit" in sent[1]
    with db.tx() as c:
        r = dict(c.execute("SELECT * FROM scan_trades").fetchone())
    assert (r["status"], r["reason"], r["est_entry"], r["est_exit"]) == ("est_closed", "stop", 5.4, 6.5)
    monkeypatch.setattr(scanner, "MAX_OPEN", 0)
    assert scanner.record(db, "CAP", ev, now)
    with db.tx() as c:
        assert c.execute("SELECT status, reason FROM scan_trades WHERE symbol='CAP'").fetchone()[:] == ("skipped", "runaway guard")


def test_official_result_and_void_and_summary(db, monkeypatch):
    f = tape(n=100)
    r = {"symbol": "SPK", "bar_ts": f.ts.iloc[29].isoformat()}

    class Cost:
        def round_trip(self, *a):
            return (0.01, "x")
    res = fl.scan_official(r, f, Cost())
    assert res["entry"] == 5.0 and res["cover"] == 5.0 and res["net"] == pytest.approx(-0.01 - fl.LOCATE)
    gap = f[(f.ts <= f.ts.iloc[29]) | (f.ts > f.ts.iloc[29] + pd.Timedelta(minutes=8))]     # halted after the spike
    assert fl.scan_official(r, gap, Cost()) is None
    ev = {"bar_ts": f.ts.iloc[29], "signal_px": 5.0}
    scanner.record(db, "SPK", ev, after(f))
    with db.tx() as c:
        c.execute("UPDATE scan_trades SET status='est_closed'")
    now = datetime(2026, 11, 10, 2, 0, tzinfo=timezone.utc)
    assert len(scanner.due(db, now)) == 1 and scanner.book(db, 1, "est_closed", res, now)
    line = scanner.summary(db, "2026-11-09")
    assert line.startswith("scanner (experiment, 0.5%/trade): today 1 signals, 1 settled") and "decide at 300" in line
    # 2026-11-24: paused, the scanner settles no trade, so "decide at 300" named a decision that cannot come
    monkeypatch.setattr(scanner, "ACTIVE", False)
    want = "paused by the owner, so no decision is coming: 1 of the 300 trades its rule needs and none is added"
    assert want in scanner.summary(db, "2026-11-09") and want in scanner.record_line(db)
    assert "decide at 300" not in scanner.summary(db, "2026-11-09") + scanner.record_line(db)


def test_scan_tick_universe_bars_detect_and_step(db):
    f = tape()
    now = after(f)

    def handler(req):
        if req.url.path.endswith("/movers"):
            return httpx.Response(200, json={"gainers": [{"symbol": "SPK", "price": 5.3}, {"symbol": "CINGW", "price": 2},
                                                         {"symbol": "BIG", "price": 120.0}]})
        if req.url.path == "/v2/stocks/bars":
            assert req.url.params["symbols"].split(",")[0] == "SPK" and "NVDA" in req.url.params["symbols"]
            rows = [{"t": t.isoformat(), "o": o, "h": h, "l": lo, "c": c, "v": v}
                    for t, o, h, lo, c, v in f[["ts", "open", "high", "low", "close", "volume"]].itertuples(index=False)]
            return httpx.Response(200, json={"bars": {"SPK": rows}, "next_page_token": None})
        return httpx.Response(404)
    client = httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler))
    st = fl.ScanState()
    assert fl.scan_tick(client, db, lambda s, since=None: None, st, now=now) == 1
    assert st.universe[0] == "SPK" and "AAOI" in st.universe and "CINGW" not in st.universe   # + model names
    assert fl.scan_tick(client, db, lambda s, since=None: None, st, now=now) == 0           # first event per day
    sat = datetime(2026, 11, 7, 15, 0, tzinfo=timezone.utc)
    assert fl.scan_tick(client, db, lambda s, since=None: None, fl.ScanState(), now=sat) == 0  # not a session


def test_a_bars_timeout_never_skips_stop_checks(db, monkeypatch):
    f = tape()
    now = after(f)
    ev = scanner.detect(f, now)
    scanner.record(db, "SPK", ev, now)
    with db.tx() as c:
        c.execute("UPDATE scan_trades SET status='open', est_entry=5.3, est_last=5.3, est_entry_at=?", (now.isoformat(),))

    def handler(req):
        if req.url.path.endswith("/movers"):
            return httpx.Response(200, json={"gainers": [{"symbol": "SPK", "price": 5.3}]})
        raise httpx.ReadTimeout("slow")
    client = httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler))
    sent = []
    fl.scan_tick(client, db, lambda s, since=None: 6.5, fl.ScanState(), now=now + timedelta(minutes=2), send=sent.append)
    with db.tx() as c:
        assert c.execute("SELECT status, reason FROM scan_trades").fetchone()[:] == ("est_closed", "stop")
    assert sent and "SCANNER OUT SPK" in sent[0]


def test_high_beta_spike_is_filtered_never_traded_but_still_scored(db):
    """Amendment A1 (owner 2026-11-10: shorts never on beta >= 3). 11-10: the scanner shorted AMIX (beta 4.8) for -20%
    because only the alert fade had rule F7. The spike is kept and scored on SIP nightly so the rule stays measured."""
    f = tape(n=100)
    ev = {"bar_ts": f.ts.iloc[29], "signal_px": 5.0}
    now = after(f)
    assert scanner.record(db, "HIB", ev, now, beta=4.8)
    assert scanner.record(db, "EDGE", ev, now, beta=3.0)                      # the cut is inclusive (>= 3)
    assert scanner.record(db, "LOW", ev, now, beta=2.99) and scanner.record(db, "UNK", ev, now, beta=None)
    with db.tx() as c:
        st = {r["symbol"]: (r["status"], r["reason"]) for r in c.execute("SELECT * FROM scan_trades")}
    assert st["HIB"] == st["EDGE"] == ("filtered", scanner.BETA_REASON)
    assert st["LOW"][0] == st["UNK"][0] == "pending"                          # unknown beta never blocks
    sent = []
    scanner.step(db, lambda s, since=None: 5.0, (ev["bar_ts"] + pd.Timedelta(minutes=1, seconds=5)).to_pydatetime(),
                 sent.append)
    assert sorted(t.split()[4] for t in sent) == ["LOW", "UNK"]               # only those two open; no text for HIB
    res = {"entry_ts": "x", "entry": 5.0, "cover": 6.0, "cost_rt": 0.01, "gross": -0.2, "net": -0.215}
    later = datetime(2026, 11, 10, 2, 0, tzinfo=timezone.utc)
    d = scanner.due(db, later)
    assert set(d.symbol) == {"HIB", "EDGE", "LOW", "UNK"}
    hib, edge = (int(d[d.symbol == s].id.iloc[0]) for s in ("HIB", "EDGE"))
    assert scanner.book(db, hib, "filtered", res, later) and scanner.book(db, edge, "filtered", None, later)
    with db.tx() as c:
        r = dict(c.execute("SELECT * FROM scan_trades WHERE id=?", (hib,)).fetchone())
        e = dict(c.execute("SELECT * FROM scan_trades WHERE id=?", (edge,)).fetchone())
    assert (r["status"], r["reason"], r["net"]) == ("filtered", scanner.BETA_REASON, -0.215) and r["settled_at"]
    assert (e["status"], e["net"]) == ("filtered", None) and e["settled_at"]   # no SIP entry: scored once, empty
    assert set(scanner.due(db, later).symbol) == {"LOW", "UNK"}                # never re-scored
    assert scanner.nav(db) == scanner.NAV0                                     # never part of the book
    assert scanner.record_line(db) == "scanner 0 trades; skipped at beta >= 3: 1, would have avg -21.50%"


def test_paused_scanner_records_and_scores_spikes_but_never_trades(db, monkeypatch):
    """Amendment A2 (owner 2026-11-10, "A: pause scanner"; longs first): every spike is filtered, nothing opens or
    texts, the nightly SIP score still lands, the book stays flat and the digest says so."""
    monkeypatch.setattr(scanner, "ACTIVE", False)
    f = tape(n=100)
    ev = {"bar_ts": f.ts.iloc[29], "signal_px": 5.0}
    assert scanner.record(db, "LOW", ev, after(f), beta=1.1) and scanner.record(db, "HIB", ev, after(f), beta=4.8)
    with db.tx() as c:
        st = {r["symbol"]: (r["status"], r["reason"]) for r in c.execute("SELECT * FROM scan_trades")}
    assert st == {"LOW": ("filtered", scanner.PAUSED_REASON), "HIB": ("filtered", scanner.PAUSED_REASON)}
    sent = []
    scanner.step(db, lambda s, since=None: 5.0, (ev["bar_ts"] + pd.Timedelta(minutes=1, seconds=5)).to_pydatetime(),
                 sent.append)
    assert sent == []
    assert scanner.record_line(db) is None                                  # nothing scored yet: no digest line
    later = datetime(2026, 11, 10, 2, 0, tzinfo=timezone.utc)
    d = scanner.due(db, later)
    assert set(d.symbol) == {"LOW", "HIB"}
    res = {"entry_ts": "x", "entry": 5.0, "cover": 4.5, "cost_rt": 0.01, "gross": 0.1, "net": 0.085}
    for rid in d.id:
        assert scanner.book(db, int(rid), "filtered", res, later)
    assert scanner.due(db, later).empty and scanner.nav(db) == scanner.NAV0
    assert scanner.record_line(db) == "scanner 0 trades; paused (longs first): 2 spikes, would have avg +8.50%"


def test_a_spike_is_stamped_with_what_was_known_at_detection_and_evidence_never_blocks_it(db):
    """Owner brief #76: record-only capture. The borrow fact in hand, the size of the move, the feed's bar coverage
    and the quote are written once, after the spike is on record; a part that cannot be read is named, not guessed."""
    f = tape()
    now = after(f)
    ev = scanner.detect(f, now)
    assert abs(ev["runup"] - 0.06) < 1e-9 and abs(ev["vol_x"] - 10.0) < 1e-9
    assert ev["bars_seen"] == 30 and ev["bars_expected"] == 30          # every minute since the open was there
    gappy = f.drop(index=[3, 4, 5]).reset_index(drop=True)
    assert scanner.detect(gappy, now)["bars_seen"] == 27 and scanner.detect(gappy, now)["bars_expected"] == 30

    def handler(req):
        if req.url.path.endswith("/quotes/latest"):
            return httpx.Response(200, json={"quote": {"bp": 5.28, "ap": 5.33, "bs": 2, "as": 3,
                                                       "t": "2026-11-09T15:00:01Z"}})
        if req.url.path.endswith("/ABCD/bars"):                          # official daily bars, unadjusted, 16 min old
            assert dict(req.url.params)["feed"] == "sip" and dict(req.url.params)["adjustment"] == "raw"
            return httpx.Response(200, json={"bars": [{"t": "2026-11-05T05:00:00Z", "l": 4.4, "c": 4.5},
                                                      {"t": "2026-11-06T05:00:00Z", "l": 4.3, "c": 5.0},
                                                      {"t": "2026-11-09T05:00:00Z", "l": 4.9, "c": 5.2}]})
        return httpx.Response(500)
    client = httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler))
    st = fl.ScanState()
    st.borrow = lambda sym, at: {"ib_avail": 8000, "ib_fee": 390.0, "ib_snap": "2026-11-09T14:47:00+00:00",
                                 "ib_received": None, "ib_read_at": at.isoformat(), "alp_etb": 0, "alp_shortable": 1}
    assert scanner.record(db, "ABCD", ev, now)
    scanner.stamp(db, "ABCD", "2026-11-09", fl.scan_evidence(client, st, "ABCD", ev, now))
    with db.tx() as c:
        r = dict(c.execute("SELECT * FROM scan_trades WHERE symbol='ABCD'").fetchone())
    assert (r["ib_avail"], r["ib_fee"], r["bars_seen"], r["bars_expected"]) == (8000, 390.0, 30, 30)
    assert (r["bid"], r["ask"]) == (5.28, 5.33) and r["quote_at"].startswith("2026-11-09T15:00:01")
    assert r["evidence_note"] is None and r["status"] == "pending"      # nothing about the trade itself changed
    assert r["ssr"] == "off" and "15 minutes old" in r["ssr_note"]       # neither day fell 10% under the close before
    # a later stamp never rewrites what was known at detection
    scanner.stamp(db, "ABCD", "2026-11-09", {"ib_avail": 0, "ib_fee": 1.0, "bid": 9.0})
    with db.tx() as c:
        assert tuple(c.execute("SELECT ib_avail, ib_fee, bid FROM scan_trades WHERE symbol='ABCD'").fetchone()) == (8000, 390.0, 5.28)

    def boom(sym, at):
        raise OSError("list unreadable")
    st.borrow = boom
    dead = httpx.Client(base_url="https://x", transport=httpx.MockTransport(lambda rq: httpx.Response(500)))
    e = fl.scan_evidence(dead, st, "WXYZ", ev, now)
    assert "borrow: OSError" in e["evidence_note"] and "quote:" in e["evidence_note"] and e.get("bid") is None
    assert "restriction: OSError" in e["evidence_note"] and e.get("ssr") is None    # unreadable is never a state


def test_restriction_state_is_derived_from_daily_lows_and_unknown_is_said():
    """SEC Rule 201 as derived here: a low 10% or more under the previous close restricts short sales for the rest
    of that day and all of the next. Anything that cannot be read is "unknown", never "off"."""
    from sgt.fast import ssr_state as ss
    d = lambda day, low, close: {"d": day, "l": low, "c": close}  # noqa: E731
    base = [d("2026-12-21", 9.8, 10.0), d("2026-12-22", 9.5, 9.9)]
    assert ss.state(base + [d("2026-12-23", 9.6, 9.7)], "2026-12-23")["ssr"] == "off"
    assert ss.state(base + [d("2026-12-23", 8.91, 9.0)], "2026-12-23")["ssr"] == "today"         # 8.91 <= 9.9 * 0.9
    assert ss.state(base + [d("2026-12-23", 8.92, 9.0)], "2026-12-23")["ssr"] == "off"           # one cent short of it
    fell = [d("2026-12-21", 9.8, 10.0), d("2026-12-22", 9.0, 9.4), d("2026-12-23", 9.3, 9.5)]
    assert ss.state(fell, "2026-12-23")["ssr"] == "carried"                                      # triggered the day before
    assert ss.state(fell[:2], "2026-12-23")["ssr"] == "carried"                                  # today's bar not needed
    assert ss.state(base, "2026-12-23") == {"ssr": "unknown",
                                            "ssr_note": "not carried over; today's official low is not served yet"}
    assert ss.state(base[1:] + [d("2026-12-23", 9.6, 9.7)], "2026-12-23")["ssr"] == "unknown"    # one earlier bar only
    assert ss.state([], "2026-12-23")["ssr"] == "unknown" and ss.state("x", "2026-12-23")["ssr"] == "unknown"
    hostile = [d("2026-12-21", "9.8", 10.0), d("2026-12-22", True, float("nan")), {"d": 5}, None, d("2026-12-23", 1, 1)]
    assert ss.state(hostile, "2026-12-23")["ssr"] == "unknown"                                   # strings, bools, NaN
    assert ss.state(fell + [d("2026-12-24", 9.4, 9.5)], "2026-12-24")["ssr"] == "off"            # the carry lasts one day


def test_the_daily_bar_read_refuses_anything_but_a_readable_answer():
    now = datetime(2026, 12, 23, 15, 0, tzinfo=timezone.utc)
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json={"bars": [{"t": "2026-12-22T05:00:00Z", "l": 9.5, "c": 9.9}, "junk", {"t": 7}]})
    ok = httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler))
    assert fl.daily_lows(ok, "ABCD", now) == [{"d": "2026-12-22", "l": 9.5, "c": 9.9}]
    assert seen["end"].startswith("2026-12-23T14:44") and seen["timeframe"] == "1Day"            # 16 minutes back
    for bad in (httpx.Response(403), httpx.Response(200, json={"bars": None}), httpx.Response(200, json=[1])):
        c = httpx.Client(base_url="https://x", transport=httpx.MockTransport(lambda rq, bad=bad: bad))
        with pytest.raises((OSError, ValueError)):
            fl.daily_lows(c, "ABCD", now)
    with pytest.raises(ValueError):
        fl.daily_lows(ok, "../x", now)


def test_no_spike_is_detected_after_a_half_days_close():
    """2026-12-26: a fixed 15:44 read 13:00-15:44 ET on a half day as session time (2026-11-27 closed at 13:00)."""
    half_open = pd.Timestamp("2026-11-27 14:30", tz="UTC")                       # 09:30 ET
    morning = tape(start=half_open + pd.Timedelta(minutes=150))                  # the spike bar closes 12:30 ET
    assert scanner.detect(morning, after(morning)) is not None
    last = tape(start=half_open + pd.Timedelta(minutes=180))                     # the spike bar closes 13:00 ET: no entry bar
    assert scanner.detect(last, after(last)) is None
    afternoon = tape(start=half_open + pd.Timedelta(minutes=240))                # 13:30-14:00 ET: the market is closed
    assert scanner.detect(afternoon, after(afternoon)) is None
    closed = tape(start=pd.Timestamp("2026-11-26 15:30", tz="UTC"))              # Thanksgiving: no session
    assert scanner.detect(closed, after(closed)) is None
