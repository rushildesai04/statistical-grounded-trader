"""Digest layout (owner 2026-11-09 "format the digest better"): dollars first, NEEDS YOU before everything else, one
line per book, GSM-7 only, and long digests sent as numbered parts instead of being cut at SMS_MAX."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sms_control as sc  # noqa: E402
from sgt.fast import fade  # noqa: E402
from sgt.ops import approvals as ap  # noqa: E402
from sgt.ops import digest  # noqa: E402
SMS_MAX = 1500      # a part with its (i/n) mark stays under this; Twilio refuses a body over 1,600 units
from sgt.ops.sms_style import bold, italic, plain  # noqa: E402
from sgt.ops.store import OpsStore  # noqa: E402

ET = ZoneInfo("America/New_York")
DAY = date(2026, 11, 9)
NOW = datetime(2026, 11, 9, 20, 50, tzinfo=ET)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return OpsStore(tmp_path / "ops.db")


def fade_row(db, sym, session, status, net=None, weight=0.05, news_own=None, alert_type="volume_spike", ib=None, i=[0]):
    i[0] += 1
    with db.tx() as c:
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, weight,"
                  " net, settled_at, created_at, news_own, ib_avail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sym, session, alert_type, f"{session}T15:00:00+00:00", "-1", i[0], status, weight, net,
                   f"{session}T21:{i[0] % 60:02d}:00+00:00" if status == "settled" else None,
                   f"{session}T15:00:00+00:00", news_own, ib))


def nav_row(db, strategy, session, nav, ret, holdings):
    with db.tx() as c:
        c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                  (strategy, session, nav, ret, json.dumps(holdings)))


def live_decision(folder, session, positions):
    """A valid live 15:50 decision file (2026-12-02: a book holding calls with no such file is labelled 'carried')."""
    p = Path("reports") / folder / "decisions"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{session}.json").write_text(json.dumps({
        "date": session, "mode": "realtime", "written_at": f"{session}T15:50:20-05:00",
        "positions": {s: {"position": v} for s, v in positions.items()}}))


def test_holdings_and_dollars():
    assert digest.holdings({"META": -.25, "MSFT": -.25, "NVDA": -.2}) == "short META+MSFT 25%, NVDA 20%"
    assert digest.holdings({"SPY": .6, "IEF": .4, "TLT": -.1}) == "long SPY 60%, IEF 40%; short TLT 10%"
    assert digest.holdings({"SPY": 0.0}) == digest.holdings({}) == "flat"
    assert (digest.usd(-1230.6), digest.usd(906.2), digest.usd(-0.2)) == ("-$1,231", "+$906", "+$0")
    assert digest.name("etf:F1_dual_momentum") == "dual momentum" and digest.name("etf:New_Book") == "New_Book"


def test_news_split_keeps_unknown_trades_apart(db):
    # regression 2026-11-09: news_own NULL grouped as False and overwrote the real no-news group (14 trades, 4 + 4)
    for k, (news, net) in enumerate([(1, -.1), (0, .2), (0, .1), (None, .05), (None, .03)]):
        fade_row(db, f"S{k}", "2026-11-06", "settled", net, news_own=news)
    fade_row(db, "NWS", "2026-11-06", "settled", -.3, news_own=None, alert_type="news")
    line = fade.record_line(db)
    assert "news 2 avg -20.00%, no-news 2 avg +15.00%, news unknown 2 avg +4.00%" in line and "6 trades" in line
    assert "news 2 avg -20.00%, no-news 2 avg +15.00%, news unknown 2 avg +4.00%" in fade.digest_lines(db, DAY)[0]


def test_today_lines_dollars_and_header_total(db):
    fade_row(db, "OLD", "2026-11-06", "settled", 0.10)                  # +0.5% of the book before today
    for sym, net in (("CKX", 0.1389), ("FISN", -0.1574)):
        fade_row(db, sym, "2026-11-09", "settled", net)
    fade_row(db, "OMH", "2026-11-09", "void")
    fade_row(db, "LATE", "2026-11-09", "est_closed")
    nav_row(db, "megacap", "2026-11-06", 100_000, 0.0, {"META": -.25})
    nav_row(db, "megacap", "2026-11-09", 101_000, 0.01, {"META": -.25, "MSFT": -.25})
    live_decision("megacap_forward", "2026-11-06", {"META": -1})          # both days decided live: a backed book
    live_decision("megacap_forward", "2026-11-09", {"META": -1, "MSFT": -1})
    for session in ("2026-11-06", "2026-11-09"):                          # ... and applied (the book step's mark)
        db.set_flag(f"done:megacap:{session}", "1")
    nav_row(db, "etf:B_6040", "2026-11-09", 100_500, 0.005, {"SPY": .6, "IEF": .4})
    nav_row(db, "etf:F2_6040_trend", "2026-11-06", 99_000, -0.01, {"SPY": .6, "SHY": .4})
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    before, after = fade.nav(db, DAY - timedelta(days=1)), fade.nav(db, DAY)
    fade_usd = after - before
    assert fade_usd == pytest.approx(before * ((1 + .05 * .1389) * (1 - .05 * .1574) - 1))
    mega = 101_000 - 101_000 / 1.01
    etf = 100_500 - 100_500 / 1.005
    head, split, aside = text.splitlines()[:3]
    # owner 2026-11-14: the headline counts trading books only; model tests and yardsticks are shown, never added
    assert head == f"[SGT] \U0001F4CA {bold('Mon 11-09')}: {bold(digest.usd(fade_usd))} today {italic('(paper; separate trading books, summed)')}"
    assert split == f"fade {digest.usd(fade_usd)}"
    assert aside == f"{italic('not in the total:')} model tests {digest.usd(mega)}, yardsticks {digest.usd(etf)}"
    lines = text.splitlines()
    i = lines.index(f"\U0001F4B5 {bold('TODAY')}")
    assert fade_usd < 0 and digest.dot(fade_usd) == "\U0001F534"
    assert lines[i + 1] == (f"\U0001F534 {bold('fade')} {digest.usd(fade_usd)}, 2 trades: CKX +13.9%, FISN -15.7%, OMH void "
                            f"({italic('1 not settled yet')})")
    assert lines[i + 2] == italic("measurement only, not in the total:")
    assert lines[i + 3].startswith(f"\U0001F7E2 {bold('megacap')} {digest.usd(mega)} (+1.00%), month +1.0%, $101,000: "
                                   "short META+MSFT 25%")
    assert lines[i + 4] == italic("yardsticks, not in the total:")
    assert lines[i + 5].startswith(f"\U0001F7E2 {bold('60/40')} {digest.usd(etf)} (+0.50%)")
    assert lines[i + 6].startswith(f"\u23F8\uFE0F {bold('60/40 trend')} {italic('no close yet')} (last 11-06)")  # no dollars invented


def long_row(db, sym, session, status, net=None, weight=0.05, i=[0]):
    i[0] += 1
    with db.tx() as c:
        c.execute("INSERT INTO long_trades(fade_id, symbol, session, kind, status, weight, est_entry, est_exit, net, "
                  "created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (10_000 + i[0], sym, session, "L4b", status, weight, 5.0, 5.2, net, f"{session}T15:00:00+00:00"))


def test_long_day_has_its_colour_and_dollars_in_the_total(db):
    # regression 2026-11-12 night: 4 longs settled -13% summed, the line was green and the -$650 sat outside the total
    from sgt.fast import long_book
    long_row(db, "OLD", "2026-11-06", "settled", 0.10)                  # before today: never today's dollars
    for sym, net in (("ADXN", -0.0379), ("POAS", -0.1446), ("RETO", 0.1023), ("XLAB", -0.0503)):
        long_row(db, sym, "2026-11-09", "settled", net)
    fade_row(db, "CKX", "2026-11-09", "settled", 0.10)
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    long_usd = long_book.nav(db, DAY) - long_book.nav(db, DAY - timedelta(days=1))
    fade_usd = fade.nav(db, DAY) - fade.nav(db, DAY - timedelta(days=1))
    assert long_usd < -600
    head, split = text.splitlines()[:2]
    assert f"{bold(digest.usd(long_usd + fade_usd))} today" in head and f"longs {digest.usd(long_usd)}" in split
    lines = text.splitlines()
    i = lines.index(f"\U0001F4B5 {bold('TODAY')}")
    assert lines[i + 1] == (f"\U0001F534 {bold('longs')} {digest.usd(long_usd)}, (paper) 4 trades: ADXN red-candle "
                            "break -3.8%, POAS red-candle break -14.5%, RETO red-candle break +10.2%, XLAB red-candle "
                            "break -5.0%")


def test_longs_not_bought_for_cost_are_listed_and_counted_in_no_total(db):
    # owner 2026-11-20 (decision A after SVRE): the day's skipped longs and the running check against the test
    long_row(db, "WINR", "2026-11-09", "settled", 0.02)
    long_row(db, "DEAR", "2026-11-09", "costly", -0.03)
    long_row(db, "OLDR", "2026-11-06", "costly", -0.01)
    long_row(db, "BOTH", "2026-11-09", "short_open", -0.02)
    long_row(db, "WASB", "2026-11-05", "short_open", 0.01)
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    assert "longs not bought, cost above 1% (1; not in the total): DEAR" in text and "OLDR" not in text
    assert "long cost check (longs not bought, since 11-06, in no total): 2 at -2.0% (tested -1.6%; reread at 50)" in text
    assert "longs not bought, our short was open (1; not in the total): BOTH" in text and "WASB" not in text
    assert "long short-open check (longs not bought, since 11-05, in no total): 2 at -0.5% (tested -1.5%; reread at 50)" in text
    alone = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    with db.tx() as c:
        c.execute("DELETE FROM long_trades WHERE status IN ('costly', 'short_open')")
    without = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    assert "cost check" not in without and "short-open check" not in without and "not bought" not in without
    head = lambda t: t.split("\n")[0]  # noqa: E731
    assert head(alone) == head(without)                                 # the header total is the same without them


def test_long_day_with_estimates_only_invents_no_dollars(db):
    long_row(db, "OPEN", "2026-11-09", "est_closed")
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    lines = text.splitlines()
    i = lines.index(f"\U0001F4B5 {bold('TODAY')}")
    assert lines[i + 1] == f"⚪ {bold('longs')} (paper) 1 trades: OPEN red-candle break +3.2%"   # +4.0% less est. costs
    assert "longs" not in text.splitlines()[1]                          # $0 is not part of the split


def test_needs_you_leads_and_lists_everything(db, monkeypatch, tmp_path):
    log = tmp_path / "x.log"
    log.write_text(f"=== {NOW - timedelta(minutes=5):%Y-%m-%d %H:%M:%S} job\n!!! exit 2\n")
    monkeypatch.setattr(digest, "LOGS", {"megacap": log})
    ap.request(db, lambda t: None, strategy="tom", kind="book", period="p", summary="tom",
               payload={}, expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
    db.set_flag("paused", "1")
    for k in range(40):                                                    # 40 live F6 losers trip the fade drift alarm
        fade_row(db, f"L{k}", "2026-11-10", "settled", -0.25)
    text = digest.build(db, NOW, fills=[], problems=["x: missing close"], broker=None, research=[])
    needs = text.split(bold("TODAY"))[0]
    assert bold("NEEDS YOU") in needs and "PAUSED" in needs and "\u2022 jobs FAILED: megacap " in needs
    assert "\u2022 x: missing close" in needs and "DRIFT" in needs and "alert fade (no-news)" in needs
    from sgt.fast import fade                                              # 2026-11-12: the alarm halves new fades
    assert ("size for new trades cut to 50% (was 100%). It never restores itself and no result restores it: full size "
            "returns only on the owner's explicit word.") in needs                    # and says so (F-1; rule stated 2026-11-24)
    assert fade.drift_scale(db) == 0.5
    code = ap.pending(db)[0]["code"]
    assert f"\u2022 pending tom: OK {code} by " in needs                    # reply code stays plain ASCII digits
    assert "Nothing needs you" not in text


def test_quiet_night_says_nothing_needs_you(db):
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    assert text.splitlines()[1] == "\u2705 Nothing needs you. Jobs OK (24h)."


def test_owner_setup_is_counted_on_its_own_line_and_never_inside_needs_you(db, monkeypatch):
    """Owner 2026-12-05: "separate operational alerts from owner setup actions". A night with nothing failing still
    says that setup is waiting; a night with an alert keeps the setup line out of the alert block."""
    from sgt.ops import books_page

    line = "Setup waiting on you: 2 (not alerts; nothing is failing). List and steps: site, Books page."
    monkeypatch.setattr(books_page, "setup_line", lambda: line)
    quiet = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[]).splitlines()
    assert quiet[1] == "\u2705 Nothing needs you. Jobs OK (24h)." and quiet[2] == "\U0001F527 " + line
    loud = digest.build(db, NOW, fills=[], problems=["megacap: missing close"], broker=None, research=[])
    needs, rest = loud.split("\U0001F527 ")
    assert "\u2022 megacap: missing close" in needs and rest.startswith(line) and "\u2022 " + line not in loud
    monkeypatch.setattr(books_page, "setup_line", lambda: None)                    # nothing waiting: no line at all
    assert "\U0001F527" not in digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    monkeypatch.setattr(books_page, "setup_line", lambda: (_ for _ in ()).throw(OSError("x")))
    assert "\U0001F527" not in digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])   # never stops it
    assert digest.name("tom") == "turn-of-month SPY"


# ---- owner 2026-11-27: a closed day is said first, from the exchange calendar; it hides no problem ----
HOLIDAY = datetime(2026, 11, 26, 20, 50, tzinfo=ET)                     # Thanksgiving, a Thursday: the job still runs
HALF = datetime(2026, 11, 27, 20, 50, tzinfo=ET)                        # the early-close session after it


def busy_channel(db):
    """Six past sessions of alerts, none on the closed day or the half day: the channel-quiet warning's condition."""
    for d in ("2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25"):
        for k in range(8):
            fade_row(db, f"S{k}", d, "skipped")


def test_a_closed_day_says_market_closed_first_and_does_not_call_the_channel_quiet(db):
    busy_channel(db)
    text = digest.build(db, HOLIDAY, fills=[], problems=[], broker=None, research=[])
    first = text.splitlines()[0]
    closed = "market closed (exchange calendar: no session today; last session Wed 11-25)"
    assert first == (f"[SGT] \U0001F4CA {bold('Thu 11-26')}: {bold(closed)}; {bold('+$0')} today "
                     f"{italic('(paper; separate trading books, summed)')}")
    assert "channel quiet" not in text and text.splitlines()[1] == "\u2705 Nothing needs you. Jobs OK (24h)."
    assert digest.market_day(date(2026, 11, 26)) == (False, closed)


def test_a_session_day_is_reported_as_before_and_an_early_close_day_is_a_session(db):
    busy_channel(db)
    assert digest.market_day(date(2026, 11, 27)) == (True, "") and digest.market_day(date(2026, 11, 25)) == (True, "")
    assert digest.market_day(date(2026, 11, 28))[0] is False              # a Saturday, should the job ever run on one
    text = digest.build(db, HALF, fills=[], problems=[], broker=None, research=[])
    assert text.splitlines()[0] == (f"[SGT] \U0001F4CA {bold('Fri 11-27')}: {bold('+$0')} today "
                                    f"{italic('(paper; separate trading books, summed)')}")
    assert "market closed" not in text
    assert "\u2022 channel quiet: 0 alerts today vs usual 8 (listener or channel change?)" in text   # a session: said


def test_a_closed_day_still_reports_a_failed_job_a_down_listener_and_a_problem(db, tmp_path):
    busy_channel(db)
    db.set_flag("fade_heartbeat", "2026-11-26T15:00:00+00:00")               # last beat 10:00 ET: stale by the report
    log = tmp_path / "reports" / "ops" / "run.log"
    log.parent.mkdir(parents=True)
    log.write_text("=== 2026-11-26 20:40:00 EST python /app/scripts/x.py\n!!! exit 1\n")
    text = digest.build(db, HOLIDAY, fills=[], problems=["megacap: no decision file"], broker=None, research=[])
    assert bold("market closed (exchange calendar: no session today; last session Wed 11-25)") in text.splitlines()[0]
    assert "Nothing needs you" not in text
    assert "\u2022 fade listener DOWN since 11-26 10:00 ET" in text
    assert "\u2022 jobs FAILED: ops 11-26 20:40" in text and "\u2022 megacap: no decision file" in text
    assert "channel quiet" not in text


def test_a_calendar_that_cannot_be_read_is_said_and_the_day_is_reported_as_a_session(db, monkeypatch):
    import sgt.intraday.calendar as cal

    busy_channel(db)
    monkeypatch.setattr(cal, "default_calendar", lambda: (_ for _ in ()).throw(RuntimeError("no calendar")))
    assert digest.market_day(date(2026, 11, 26)) == (None, "")
    text = digest.build(db, HOLIDAY, fills=[], problems=[], broker=None, research=[])
    assert "market closed" not in text
    assert "\u2022 exchange calendar unavailable: this report cannot say whether today was a session" in text
    assert "\u2022 channel quiet: 0 alerts today vs usual 8 (listener or channel change?)" in text   # nothing hidden


def test_fills_show_the_last_position_per_symbol(db):
    fills = [dict(strategy="megacap", symbol="META", target=0.0, price=641.37),
             dict(strategy="megacap", symbol="META", target=-0.25, price=641.37),
             dict(strategy="megacap", symbol="GOOGL", target=0.0, price=288.15)]
    text = digest.build(db, NOW, fills=fills, problems=[], broker=None, research=[])
    assert f"{bold('Booked at close (paper)')}: megacap: META short 25% @641.37, GOOGL flat @288.15" in text
    assert text.count("META") == 1


def test_styling_is_safe(db, monkeypatch):
    # owner 2026-11-09: emojis, bold, italics; control characters from any section never reach the phone
    monkeypatch.setattr(fade, "digest_warnings", lambda *a: ["! listener DOWN\x1b[31m since 10:00\x07"])
    nav_row(db, "etf:B_6040", "2026-11-09", 100_500, 0.005, {"SPY": .6})
    text = digest.build(db, NOW, fills=[], problems=["bad\rline"], broker="Alpaca \x00paper", research=["r\x0bx"])
    assert "\u2022 listener DOWN[31m since 10:00" in text and "\u2022 badline" in text and "Alpaca paper" in text
    assert not any(ord(ch) < 32 and ch != "\n" for ch in text) and "\x7f" not in text
    assert bold("60/40") in text and "\U0001F7E2" in text and bold("RECORD") in text


def test_parts_never_drop_anything():
    assert digest.parts("short") == ["short"]
    lines = [f"line {i} " + "x" * 90 for i in range(40)]                 # ~4,000 chars
    out = digest.parts("\n".join(lines))
    assert len(out) == 3 and all(len(p) <= SMS_MAX for p in out)
    assert [p.split(" ", 1)[0] for p in out] == ["(1/3)", "(2/3)", "(3/3)"]
    assert "\n".join(p.split(" ", 1)[1] for p in out) == "\n".join(lines)
    long = "y" * 3200                                                       # one over-long line is wrapped, not cut
    out = digest.parts("head\n" + long)
    assert "".join(p.split(" ", 1)[1] for p in out).replace("\n", "") == "head" + long
    assert all(len(p) <= SMS_MAX for p in out)
    styled = "\n".join(bold(f"book {i} ") + "\U0001F7E2" * 20 + " +$1,000" for i in range(60))   # 2-unit chars
    out = digest.parts(styled)
    assert len(out) > 1 and all(len(p.encode('utf-16-le')) // 2 <= 1500 for p in out)   # carriers count UTF-16
    assert "\n".join(p.split(" ", 1)[1] for p in out) == styled


def test_cmd_digest_sends_every_part(db, monkeypatch):
    sent = []

    class FakeSms:
        def send(self, text):
            sent.append(text)

        def close(self):
            pass
    monkeypatch.setattr(sc, "Sms", FakeSms)
    monkeypatch.setattr(sc.book, "settle", lambda *a, **k: ([], []))
    monkeypatch.setattr(sc, "broker_line", lambda: "broker")
    big = "\n".join(["[SGT] head +$13 today", "• jobs FAILED: digest (exit 1)", "", "\U0001F4B5 TODAY"]
                    + [f"line {i} " + "z" * 100 for i in range(30)])
    monkeypatch.setattr(sc.digest, "build", lambda *a, **k: big)
    assert sc.cmd_digest(db) == 0
    # 2026-12-08: this build hands over no figures, so the short form cannot be made. What goes out is the compact
    # stand-in (the head of the full report with every "needs you" line, one part), never the long report again;
    # the fault is recorded for the next report. A night without a report is never the outcome.
    (text,) = sent
    assert text.split("\n")[:2] == ["[SGT] head +$13 today", "• jobs FAILED: digest (exit 1)"] and "line 29" not in text
    assert "Tonight's short report could not be built (fault logged)" in text
    assert "line 29" in Path("reports/charts/report.html").read_text()   # and the full report is on the site's page
    from sgt.ops import text_guard

    assert "short texts FAILED to build (24h): 1: nightly report (KeyError)" in text_guard.fallback_line(
        db, datetime.now(timezone.utc))
    # last resort: the page could not be rebuilt either, so the full report is texted in parts, as before
    sent.clear()
    monkeypatch.setattr("sgt.ops.report_page.update", lambda *a, **k: False)
    assert sc.cmd_digest(db) == 0 and len(sent) == 3 and sent[0].startswith("(1/3)") and "line 29" in sent[-1]


def test_cmd_summary_sends_every_part(db, monkeypatch):
    """2026-11-27: the midnight summary gained a line; a long one is split like the digest, never cut at SMS_MAX."""
    sent = []

    class FakeSms:
        def send(self, text):
            sent.append(text)

        def close(self):
            pass
    monkeypatch.setattr(sc, "Sms", FakeSms)
    big = "\n".join(f"line {i} " + "z" * 100 for i in range(30))
    monkeypatch.setattr(sc.summary, "build", lambda *a, **k: big)
    from sgt.ops import day_brief

    def broken(*a, **k):
        raise RuntimeError("short form unavailable")
    monkeypatch.setattr(day_brief, "midnight", broken)
    assert sc.cmd_summary(db) == 0
    # 2026-12-08: when the short form cannot be built the full summary is texted, in parts, as before
    assert len(sent) == 3 and sent[0].startswith("(1/3)") and "line 29" in sent[-1]
    monkeypatch.setattr(sc.summary, "build", lambda *a, **k: "short")
    assert sc.cmd_summary(db) == 0 and len(sent) == 3                    # once per session: not sent again


def test_cmd_summary_texts_the_short_form_and_keeps_the_full_one_on_the_site(db, monkeypatch):
    """Owner 2026-12-08: the midnight text is the short one; the full summary is on the report page, word for word."""
    sent = []

    class FakeSms:
        def send(self, text):
            sent.append(text)

        def close(self):
            pass
    monkeypatch.setattr(sc, "Sms", FakeSms)
    big = "\n".join(f"line {i} " + "z" * 100 for i in range(30))
    monkeypatch.setattr(sc.summary, "build", lambda *a, **k: big)
    assert sc.cmd_summary(db) == 0
    (text,) = sent
    assert text.startswith("[SGT] 🌙") and ", final: " in text and "line 29" not in text
    assert "Shorts on alerts: no trades" in text and "not one account's return" in text
    page = Path("reports/charts/report.html").read_text()
    assert "Midnight summary, in full" in page and "line 29" in page


def test_fade_off_line_and_forward_record_problems_reach_the_digest(tmp_path, monkeypatch):
    # owner 2026-11-12 night: shorts off -> the digest says so every night; a broken forward record is a NEEDS YOU line
    from sgt.learning import live_monitor
    monkeypatch.chdir(tmp_path)
    db = OpsStore(tmp_path / "ops" / "ops.db")
    db.set_flag(fade.OFF_FLAG, "1")
    fade_row(db, "OFFX", "2026-11-09", "filtered")
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET reason=? WHERE symbol='OFFX'", (fade.OFF_REASON,))
    p = live_monitor.forward_path(db)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("symbol,session,wrong\nA,2026-11-02,0.1\n")
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    lines = text.splitlines()
    i = lines.index(f"\U0001F4B5 {bold('TODAY')}")
    assert lines[i + 1].startswith(f"⏸️ {bold('fade')} {italic('OFF')} (owner's switch): 1 alerts not shorted today")
    # 2026-11-16: back on at 12:13, and the night's digest still read "fade OFF". On again, it says so and keeps the count
    db.set_flag(fade.OFF_FLAG, "0")
    on = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[]).splitlines()
    assert on[on.index(f"\U0001F4B5 {bold('TODAY')}") + 1] == (
        f"▶️ {bold('fade')} {italic('ON')} again: 1 alert not shorted today while it was off")
    assert not any(italic("OFF") in ln and bold("fade") in ln for ln in on)
    with db.tx() as c:                                   # nothing skipped and the switch on: no line at all
        c.execute("UPDATE fade_trades SET reason='x' WHERE symbol='OFFX'")
    quiet = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    assert italic("ON") + " again" not in quiet and f"{bold('fade')} {italic('OFF')}" not in quiet
    assert f"• fade forward record (every alert): forward record unreadable (KeyError)" in lines


def test_model_books_are_shown_next_to_holding(tmp_path, monkeypatch):
    # review 2026-11-13: the megacap ledger reads against holding the same names (compounded, equal weight, no voids)
    monkeypatch.chdir(tmp_path)
    db = OpsStore(tmp_path / "ops" / "ops.db")
    assert digest.hold_lines(db) == []                                   # no marks yet: no line
    p = tmp_path / "megacap_forward" / "marks.csv"
    p.parent.mkdir()
    p.write_text("date,symbol,position,ret,void,net\n"
                 "2026-10-30,AAA,1,0.02,False,0.0196\n2026-10-30,BBB,0,-0.04,False,0.0\n"
                 "2026-11-02,AAA,-1,-0.03,False,0.0296\n2026-11-02,BBB,0,0.01,False,0.0\n"
                 "2026-11-03,AAA,1,0.50,True,0.4996\n")
    model = (1 + 0.0196 / 2) * (1 + 0.0296 / 2) - 1
    hold = (1 - 0.01) * (1 - 0.01) - 1
    want = f"{bold('megacap')} vs holding the same names, 2 sessions since 10-30: model {model:+.1%}, holding {hold:+.1%}"
    assert digest.hold_lines(db) == [want]
    assert want in digest.build(db, NOW, fills=[], problems=[], broker=None, research=[]).splitlines()
    p.write_text("date,symbol,position,ret,void\n2026-10-30,AAA,1,0.02,False\n")
    assert digest.hold_lines(db) == ["megacap vs holding: unavailable"]


def test_long_calls_ledger_line(tmp_path, monkeypatch):
    # prereg_megacap_long_forward_2026-11-13: the deciding ledger is shown with its tested numbers and both comparisons
    monkeypatch.chdir(tmp_path)
    db = OpsStore(tmp_path / "ops" / "ops.db")
    head = "date,symbol,position,ret,void,net\n"
    for sub, body in (("megacap_forward", "2026-11-16,AAA,1,0.02,False,0.0196\n2026-11-16,BBB,-1,0.03,False,-0.0304\n"),
                      ("megacap_ext", "2026-11-16,CCC,0,0.01,False,0.0\n")):
        (tmp_path / sub).mkdir()
        (tmp_path / sub / "marks.csv").write_text(head + body)
    line = [x for x in digest.hold_lines(db) if " ledger, " in x]
    assert line == [f"{bold('megacap long stock picks')} ledger, 1 sessions since 11-16: +0.7% (1 calls, 1 winners, avg +1.96%; "
                    "tested +0.23%, 54%); long and short -0.4%, holding +2.0%"]
    # 2026-11-24: the book's own value differs from the ledger (it was sized differently until the 11-20 close): labelled
    with db.tx() as c:
        c.execute("INSERT INTO book_nav VALUES ('megacap_long', '2026-11-16', 98790.84, 0.0445, '{}')")
    line = [x for x in digest.hold_lines(db) if " ledger, " in x]
    assert line[0].endswith("holding +2.0%; the paper book reads -1.2% over the same sessions: it sized a call by risk (up "
                            "to 25% a stock) before the 11-20 close and at the ledger's 1/N since. The ledger decides")
    with db.tx() as c:
        c.execute("UPDATE book_nav SET nav=100650")                       # the two agree: nothing to explain
    assert [x for x in digest.hold_lines(db) if " ledger, " in x][0].endswith("holding +2.0%")
    # owner 2026-11-24: a session decided after the close stays in the deciding ledger, as registered, and is labelled
    from sgt.megacap import longonly

    for sub, mode in (("megacap_forward", "realtime"), ("megacap_ext", "realtime")):
        (tmp_path / sub / "decisions").mkdir()
        (tmp_path / sub / "decisions" / "2026-11-16.json").write_text('{"date": "2026-11-16", "mode": "%s"}' % mode)
    assert longonly.ledger(tmp_path)["batch"] == [] and "after the close" not in digest.hold_lines(db)[-1]
    (tmp_path / "megacap_ext" / "decisions" / "2026-11-16.json").write_text('{"date": "2026-11-16", "mode": "batch"}')
    lo = longonly.ledger(tmp_path)
    assert lo["batch"] == ["2026-11-16"] and lo["sessions"] == 1 and lo["calls"] == 1      # labelled, still counted
    line = [x for x in digest.hold_lines(db) if " ledger, " in x][0]
    assert line.endswith("holding +2.0%; 1 of its sessions decided after the close (11-16): counted as registered, never "
                         "traded by the paper book")
    (tmp_path / "megacap_ext" / "decisions" / "2026-11-16.json").write_text("not json")    # unreadable: not called batch
    assert longonly.ledger(tmp_path)["batch"] == []


def test_long_calls_ledger_line_says_how_unusual_the_live_record_is(tmp_path, monkeypatch):
    # red-day review 2026-11-20: from the third session, the live ledger against the tested record, the same way nightly
    from sgt.megacap import longonly

    monkeypatch.chdir(tmp_path)
    db = OpsStore(tmp_path / "ops" / "ops.db")
    head = "date,symbol,position,ret,void,net\n"
    days = ("2026-11-16", "2026-11-17", "2026-11-18")
    (tmp_path / "megacap_forward").mkdir()
    (tmp_path / "megacap_ext").mkdir()
    (tmp_path / "megacap_forward" / "marks.csv").write_text(head + "".join(f"{d},AAA,1,-0.02,False,-0.0204\n" for d in days))
    (tmp_path / "megacap_ext" / "marks.csv").write_text(head + "".join(f"{d},CCC,0,0.01,False,0.0\n" for d in days))
    monkeypatch.setattr(longonly, "history", lambda: [0.0] * 300 + [-0.05] + [0.0] * 300)       # 3 of 599 stretches this weak
    line = [x for x in digest.hold_lines(db) if " ledger, " in x][0]
    assert line.endswith("holding -1.5%; 0.5% of 3-session stretches of its tested record were this weak or weaker")
    monkeypatch.setattr(longonly, "history", lambda: None)                                      # no record file: the line as before
    assert [x for x in digest.hold_lines(db) if " ledger, " in x][0].endswith("holding -1.5%")
    monkeypatch.setattr(longonly, "history", lambda: [0.0] * 601)                               # never this weak
    assert "; under 0.5% of 3-session stretches" in [x for x in digest.hold_lines(db) if " ledger, " in x][0]


def test_a_flat_book_says_flat_not_no_close_yet(db):
    """2026-11-13: megacap held nothing on 11-12 and 11-13 (every call flat); book.settle never marks such a book, and
    the digest printed "no close yet (last 11-11)" as if a job had been missed."""
    nav_row(db, "megacap", "2026-11-06", 104_442, 0.01, {})                    # went flat at the 11-06 close
    nav_row(db, "megacap_ext", "2026-11-06", 102_000, 0.0, {"JPM": .25})       # holds a position, not marked today
    lines, total = digest.model_books(db, DAY)
    assert lines[0] == italic("measurement only, not in the total:")
    lines = lines[1:]
    assert lines[0] == f"⚪ {bold('megacap')} $0 today, {italic('flat')} since the 11-06 close, month +1.0%, $104,442: flat"
    assert lines[1].startswith(f"⏸️ {bold(digest.name('megacap_ext'))} {italic('no close yet')} (last 11-06)")
    assert total == {"long stock picks": 0.0, "model tests": 0.0, "yardsticks": 0.0}                                # no dollars invented either way
    with db.tx() as c:                                                         # an order due today, not marked yet
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, created_at) "
                  "VALUES ('megacap','NVDA',0.2,?, 'auto','scheduled','x')", (DAY.isoformat(),))
    assert digest.model_books(db, DAY)[0][1].startswith(f"⏸️ {bold('megacap')} {italic('no close yet')}")
    with db.tx() as c:                                                         # an order for a later session: still flat
        c.execute("UPDATE book_orders SET fill_session='2026-11-10'")
    assert digest.model_books(db, DAY)[0][1].startswith(f"\u26AA {bold('megacap')} $0 today, {italic('flat')} since")


def test_the_turn_of_month_book_stays_in_the_headline_and_is_named_in_it(db):
    """Owner 2026-12-05: verify its classification against its specification (a tested rule that trades: counted, as it
    always was) and show its contribution explicitly (it was added under the word "books")."""
    nav_row(db, "tom", DAY.isoformat(), 100_581.27, 631.27 / 99_950.0, {"SPY": 1.0})
    nav_row(db, "megacap_long", DAY.isoformat(), 100_400, 0.004, {"JPM": .25})
    nav_row(db, "etf:B_6040", DAY.isoformat(), 99_700, -0.003, {"SPY": .6, "IEF": .4})
    assert digest.group("tom") == digest.TOM == "turn-of-month SPY" and digest.TOM not in digest.NOT_COUNTED
    lines, total = digest.model_books(db, DAY)
    assert total[digest.TOM] == pytest.approx(631.27) and "books" not in total
    assert lines.index(italic("yardsticks, not in the total:")) == 2                 # after the two counted books
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    head = text.split("\n\n")[0]
    long_usd = 100_400 - 100_400 / 1.004
    assert f"{bold(digest.usd(631.27 + long_usd))} today" in head                    # counted in the headline
    assert "turn-of-month SPY +$631" in head and "long stock picks +$400" in head and "books +" not in head


def test_headline_counts_trading_books_only(db):
    """Owner 2026-11-14: Friday 11-13 read -$1,164 with -$679 of yardsticks and -$701 of model tests in it."""
    nav_row(db, "megacap_long", DAY.isoformat(), 100_400, 0.004, {"JPM": .25})
    nav_row(db, "megacap_ext", DAY.isoformat(), 99_270, -0.0073, {"AMD": .13, "TSLA": -.21})
    nav_row(db, "megacap_overlay", DAY.isoformat(), 100_030, 0.0003, {"AAPL": .17})
    nav_row(db, "etf:B_6040", DAY.isoformat(), 99_700, -0.003, {"SPY": .6, "IEF": .4})
    nav_row(db, "newbook", DAY.isoformat(), 100_100, 0.001, {"XYZ": .1})         # unknown book: counted, never hidden
    assert [digest.group(s) for s in ("megacap_long", "megacap", "megacap_ext", "megacap_overlay", "etf:F1_dual_momentum",
                                      "newbook")] == ["long stock picks", "model tests", "model tests", "model tests",
                                                      "yardsticks", "books"]
    lines, total = digest.model_books(db, DAY)
    long_usd, new_usd = 100_400 - 100_400 / 1.004, 100_100 - 100_100 / 1.001
    assert total["long stock picks"] == pytest.approx(long_usd) and total["books"] == pytest.approx(new_usd)
    assert total["model tests"] == pytest.approx((99_270 - 99_270 / 0.9927) + (100_030 - 100_030 / 1.0003))
    assert lines.index(italic("measurement only, not in the total:")) == 2          # the two trading books come first
    assert lines.index(italic("yardsticks, not in the total:")) == 5
    text = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    head, split, aside = text.splitlines()[:3]
    assert f"{bold(digest.usd(long_usd + new_usd))} today" in head
    assert "model tests" not in split and "yardsticks" not in split and f"long stock picks {digest.usd(long_usd)}" in split
    assert aside.startswith(f"{italic('not in the total:')} model tests -$") and "yardsticks -$300" in aside


def test_a_broker_link_that_lapsed_is_an_alert_and_a_broker_never_linked_is_not(db, tmp_path):
    """Owner 2026-12-05: "revocation, reconnect, expiry, and failure reporting" and "separate operational alerts from
    owner setup actions". The report reads the state the runner's scheduled check wrote; never linked = no line."""
    quiet = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    assert "runner link" not in quiet and "broker link" not in quiet                       # no state file at all
    d = tmp_path / "reports" / "brokers"
    d.mkdir(parents=True)
    fresh = NOW.astimezone(timezone.utc).isoformat()
    (d / "runner_link.json").write_text(json.dumps({"written_at": fresh, "links": {
        "schwab": {"stage": "not linked"}, "webull": {"stage": "not linked"}, "robinhood": {"stage": "not supported on the runner"}}}))
    assert "runner link" not in digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    (d / "runner_link.json").write_text(json.dumps({"written_at": fresh, "links": {
        "schwab": {"stage": "expired", "fails": 1}, "webull": {"stage": "connected"}}}))
    loud = digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])
    assert "\u2022 Charles Schwab runner link: the sign-in lapsed. On the Mac: python scripts/broker_setup.py connect schwab" in loud
    assert bold('NEEDS YOU') in loud and "Webull" not in loud and "Nothing needs you" not in loud
    (d / "runner_link.json").write_text("{broken")
    assert "runner link" not in digest.build(db, NOW, fills=[], problems=[], broker=None, research=[])   # unreadable = no state


def test_the_nightly_review_line_names_a_counted_short_taken_outside_the_tested_population(tmp_path, monkeypatch):
    """Owner 2026-12-08 (fade 480, JZ): the short stays in the registered sample; the report says every night that it
    was taken on an alert the tested population never held, from the nightly mark in the trade's own row."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "reports" / "ops").mkdir(parents=True)
    db = OpsStore(tmp_path / "reports" / "ops" / "ops.db")
    fade_row(db, "JZ", "2026-11-24", "settled", net=0.2)
    fade_row(db, "GLXG", "2026-11-24", "settled", net=-0.2)
    with db.tx() as c:
        jz, glxg = (r[0] for r in c.execute("SELECT id FROM fade_trades ORDER BY id"))
        c.execute("UPDATE fade_trades SET event_note=? WHERE id=?", ("shorted on an alert posted after ...", jz))
    led = tmp_path / "reports" / "exec_model"
    led.mkdir()
    (led / "ledger.jsonl").write_text("".join(json.dumps(
        {"book": "short", "id": i, "session": "2026-11-24", "label": "MODELED", "orig": {"net": x},
         "model": {"status": "ok", "net": x}}) + "\n" for i, x in ((jz, 0.218), (glxg, -0.205))))
    text = digest.build(db, datetime(2026, 11, 25, 20, 50, tzinfo=ET), fills=[], problems=[], broker=None, research=[])
    assert "shorts 2 of 50 with no exclusion flag" in text
    assert f"1 of the counted (#{jz}) was taken on an alert posted after the stock's registered event of the day (a news alert, or an alert refused for borrow)" in text
    assert "without it 1 trade (a diagnostic, never the review)" in text and "review: collecting" in text


# ---- owner 2026-12-09: no date-based warning before its session is complete; a report built early is a preview ----
def at(day, hh, mm=0):
    return datetime(*day, hh, mm, tzinfo=ET)


def test_the_session_phase_comes_from_the_exchange_calendar():
    wed, last = (2026, 12, 9), date(2026, 12, 8)
    assert digest.session_phase(at(wed, 2, 17)) == (digest.BEFORE_OPEN, last)          # the render that showed the fault
    assert digest.session_phase(at(wed, 9, 29)) == (digest.BEFORE_OPEN, last)
    assert digest.session_phase(at(wed, 9, 30)) == (digest.DURING, last)
    assert digest.session_phase(at(wed, 15, 59)) == (digest.DURING, last)
    assert digest.session_phase(at(wed, 16, 0)) == (digest.AFTER_CLOSE, date(2026, 12, 9))
    assert digest.session_phase(at(wed, 20, 50)) == (digest.AFTER_CLOSE, date(2026, 12, 9))   # the scheduled report
    # the early close of 2026-11-27 (13:00 ET) is the calendar's own close
    assert digest.session_phase(at((2026, 11, 27), 12, 59))[0] == digest.DURING
    assert digest.session_phase(at((2026, 11, 27), 13, 0)) == (digest.AFTER_CLOSE, date(2026, 11, 27))
    # a weekend and a holiday: no session; the last completed one is named
    assert digest.session_phase(at((2026, 12, 12), 12)) == (digest.CLOSED_DAY, date(2026, 12, 11))      # Saturday
    assert digest.session_phase(at((2026, 12, 13), 20, 50)) == (digest.CLOSED_DAY, date(2026, 12, 11))  # Sunday
    assert digest.session_phase(at((2026, 11, 26), 20, 50)) == (digest.CLOSED_DAY, date(2026, 11, 25))  # Thanksgiving


UNBACKED = "megacap holds NVDA short 10% after the 11-27 close: no live decision 11-27. Unintended exposure"


@pytest.mark.parametrize("when, phase", [((8, 0), "before the open"), ((2, 17), "before the open"),
                                          ((11, 0), "during the session"), ((12, 59), "during the session")])
def test_a_report_built_before_the_close_is_a_labelled_preview_without_the_two_close_checks(db, monkeypatch, when, phase):
    """Read-only render of production data at 02:17 ET on 2026-12-09: "megacap holds ... after the 12-09 close" and
    "channel quiet: 0 alerts today vs usual 38", seven hours before that session opened."""
    from sgt.fast import fade
    from sgt.ops import day_brief, model_books

    busy_channel(db)
    monkeypatch.setattr(model_books, "open_problems", lambda *a, **k: [UNBACKED])
    now, facts = at((2026, 11, 27), *when), {}
    text = digest.build(db, now, fills=[], problems=[], broker=None, research=[], facts=facts)
    assert "channel quiet" not in text and "after the 11-27 close" not in text
    label = (f"PREVIEW at {now:%H:%M} ET, {phase} of Fri 11-27: today's figures are not final. Two checks need the "
             "close and are not made in a preview: what the model books hold after today's close, and the channel's "
             "alert count for the day. The last completed session is Wed 11-25.")
    assert text.splitlines()[1] == f"\u23F3 {label}" and facts["preview"] == label
    assert facts["needs"] == []
    short, _ = day_brief.night(db, now, facts, link="", seen={})
    assert short.splitlines()[1] == f"\u23F3 {label}"                       # the short text says it too
    # what does not depend on the close is said at any hour: a listener that stopped, a failed job, a problem
    db.set_flag("fade_heartbeat", (now - timedelta(hours=3)).astimezone(timezone.utc).isoformat())
    loud = digest.build(db, now, fills=[], problems=["megacap: no decision file"], broker=None, research=[])
    assert "fade listener DOWN" in loud and "megacap: no decision file" in loud and "channel quiet" not in loud
    assert fade.channel_health(db, "2026-11-27") != []                      # the condition itself was met: not asked


@pytest.mark.parametrize("day, when", [((2026, 11, 27), (13, 0)), ((2026, 11, 27), (20, 50)), ((2026, 11, 25), (16, 0)),
                                        ((2026, 11, 25), (20, 50))])
def test_after_the_close_both_checks_are_made_and_nothing_is_called_a_preview(db, monkeypatch, day, when):
    from sgt.ops import model_books

    busy_channel(db)
    with db.tx() as c:
        c.execute("DELETE FROM fade_trades WHERE session=?", (f"{day[0]}-{day[1]:02d}-{day[2]:02d}",))
    monkeypatch.setattr(model_books, "open_problems", lambda *a, **k: [UNBACKED])
    facts = {}
    text = digest.build(db, at(day, *when), fills=[], problems=[], broker=None, research=[], facts=facts)
    assert "channel quiet: 0 alerts today" in text and UNBACKED in text and "PREVIEW" not in text
    assert facts["preview"] is None


@pytest.mark.parametrize("day", [(2026, 11, 26), (2026, 11, 28), (2026, 11, 29)])        # holiday, Saturday, Sunday
def test_a_day_without_a_session_makes_neither_check_and_is_not_a_preview(db, monkeypatch, day):
    from sgt.ops import model_books

    busy_channel(db)
    monkeypatch.setattr(model_books, "open_problems", lambda *a, **k: [UNBACKED])
    for hh in (2, 11, 20):
        facts = {}
        text = digest.build(db, at(day, hh, 50), fills=[], problems=[], broker=None, research=[], facts=facts)
        assert "market closed" in plain(text.splitlines()[0]) and "channel quiet" not in text and UNBACKED not in text
        assert "PREVIEW" not in text and facts["preview"] is None


def test_a_calendar_that_cannot_be_read_keeps_both_checks(db, monkeypatch):
    from sgt.intraday import calendar
    from sgt.ops import model_books

    busy_channel(db)
    monkeypatch.setattr(model_books, "open_problems", lambda *a, **k: [UNBACKED])
    monkeypatch.setattr(calendar, "default_calendar", lambda: (_ for _ in ()).throw(RuntimeError("no calendar")))
    text = digest.build(db, at((2026, 11, 27), 11), fills=[], problems=[], broker=None, research=[])
    assert "channel quiet" in text and UNBACKED in text and "PREVIEW" not in text
