"""The two daily texts as they are sent since 2026-12-08, and the page that keeps what they no longer carry.

Pinned here: the short text says the same dollars as the full report, in one message part; a "needs you" line is
not repeated word for word night after night, and a failure that is not resolved is never folded away; nothing
shown on the page is markup."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sgt.ops import day_brief, digest, report_page
from sgt.ops.sms_style import UNITS_MAX, bold, parts, units
from sgt.ops.store import OpsStore, iso

ET = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 7, 20, 50, tzinfo=ET)
DAY = NOW.date()
LINK = "https://example.invalid/" + "t" * 40 + "/"
ETF = ("ETF price check failing since at least 12-02 (4+ night(s)): cross-check halted on SHY. SHY: differs most on "
       "2026-12-01 (30.6 bp), the ex-dividend date of a $0.25242 distribution that the cross-check source has applied "
       "and the primary source has not; without that day the two agree (0.9998). A publication lag at the primary "
       "source, not a market halt. No new signal is written, the evaluation is not reported, the sleeves keep their "
       "weights. Next month's weights are due the night of 01-04 (18 sessions).")
DRIFT = ("DRIFT fade forward record (every alert): 172 alerts replayed (every-alert forward replay, not executed live "
         "trades), -0.00%/alert (±2.8%), win 49%; tested +1.12%, win 57% -> win rate 0.479 vs validated 0.573, binomial "
         "p=0.0088 < 0.01 [tripped at alert 169 of 172; not tripped since]")
GUARD = ("alert fade (no-news): drift guard holds new trades at 25% of size (it never restores itself and no result "
         "restores it: full size returns only on the owner's explicit word)")


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return OpsStore(tmp_path / "ops.db")


def fade_row(db, sym, net, status="settled", session=DAY.isoformat(), i=[0]):
    i[0] += 1
    with db.tx() as c:
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, net, "
                  "weight, settled_at, est_entry, est_entry_at, est_exit, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sym, session, "volume_spike", "x", "c", i[0], status, net, 0.0125,
                   iso(NOW.astimezone(timezone.utc)) if status == "settled" else None, 10.0,
                   iso(NOW.astimezone(timezone.utc)), 9.0, "x"))


def book_row(db, strategy, ret, holdings, nav=100_000.0, session=DAY.isoformat()):
    with db.tx() as c:
        c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                  (strategy, session, nav, ret, json.dumps(holdings)))


def facts(**over) -> dict:
    base = {"total": 13.0, "groups": {"fade": 113.0, "longs": 0.0, "long stock picks": -100.0, "scanner": 0.0},
            "aside": {"model tests": 391.0, "yardsticks": -2532.0}, "needs": [], "setup": None, "revised": [],
            "open_day": True, "closed_words": "", "broker": "Alpaca paper: $97,062 (-0.57% today) IEF 431, SPY 78"}
    return {**base, **over}


def busy(db):
    for sym, net in (("ICCM", 0.015), ("JLHL", -0.21), ("CHGA", -0.212), ("STAK", 0.504)):
        fade_row(db, sym, net)
    book_row(db, "megacap_long", -0.001, {"RDDT": 0.05})
    book_row(db, "megacap", 0.0013, {"MSFT": -0.25, "NVDA": -0.10})
    book_row(db, "etf:B_6040", -0.0053, {"SPY": 0.6, "IEF": 0.4})
    book_row(db, "tom", 0.0, {})


def test_a_busy_night_is_one_message_that_leads_with_the_result_and_what_kind_of_record_it_is(db):
    busy(db)
    f = facts(needs=[ETF, DRIFT, GUARD], setup="Setup waiting on you: 5 (not alerts; nothing is failing). List and steps: site, Books page.",
              revised=["✏️ revised at the settle (live estimate → settled result; ...):",
                       "• ICCM short: live estimate -21.8% → settled +1.5%. Live paper path (free feed): short 09:51:08 "
                       "$1.205, stop $1.446, out 10:01:00 $1.446."])
    text, keep = day_brief.night(db, NOW, f, link=LINK, seen={})
    lines = text.split("\n")
    assert lines[0] == f"[SGT] 📊 {bold('Mon 12-07')}: {bold('+$13')} today"
    assert lines[1] == ("Paper result (settled on official prices, not broker fills). Each book is its own simulated "
                        "account; the dollars are added up and are not one account's return.")
    # by trading book, each with its own dollars: the figures handed over by the full report, never re-added here
    assert "• Shorts on alerts: +$113, 4 trades: " in text and "JLHL -$" in text and "STAK +$" in text
    assert "• Longs on alerts: no trades" in text and "• Megacap long stock picks: -$100" in text
    assert "Not in the total: model tests +$391, yardsticks -$2,532." in text
    # what is open: the trading book's position by name; measurement and yardstick books are counted, not listed
    assert "Open now: megacap long stock picks: long RDDT 5%. The 2 measurement books hold positions too (site, Books page)." in text
    # owner 2026-12-09: each line under what it asks (action required / restriction active / historical notice), in
    # whole sentences from the line's own parts: what it is, its consequence, the deadline
    i_act, i_res, i_not = (lines.index(f"{mark} {kind} (1):") for mark, kind in (
        ("🚨", "Action required"), ("🔒", "Restriction active"), ("ℹ️", "Historical notice")))
    assert i_act < i_res < i_not and "unchanged" not in text and "Needs you" not in text
    assert lines[i_act + 1] == (
        "• ETF price check has failed since 12-02: cross-check halted on SHY. Consequence: no new ETF signal is written "
        "and the ETF books keep their weights. Deadline: it has to be settled before 01-04, when next month's weights "
        "are due.")
    assert lines[i_res + 1] == ("• Shorts on alerts: new trades stay at 25% of full size (drift guard). Full size "
                                "returns only on your word.")
    # the drift population is named for what it is: the every-alert forward replay, not trades we took
    assert lines[i_not + 1] == (
        "• Drift alarm on the every-alert forward replay of the short rule: 49% of 172 replayed alerts won, against 57% "
        "in its test. This counts every alert, not the trades we took. It tripped at alert 169 and has not tripped since.")
    assert "live trades" not in text and "(more in the full report)" not in text
    assert all(ln.endswith((".", ":")) for ln in lines[i_act:i_not + 2])   # whole sentences, none cut
    assert "binomial" not in text and "bp)" not in text and "±" not in text
    assert "✏️ Changed at the settle: ICCM short: live estimate -21.8% → settled +1.5%." in text
    assert "🏦 Alpaca paper: $97,062 (-0.57% today) IEF 431, SPY 78" in text
    assert lines[-1] == f"Full report: {LINK}report"
    assert units(text) <= UNITS_MAX and parts(text) == [text]            # one part; the full report was seven
    for gone in ("RECORD", "RESEARCH", "tested +", "binomial", "avg ", "win 49%", "month +"):
        assert gone not in text, gone
    assert set(keep) == {day_brief.need_key(ETF), day_brief.need_key(DRIFT), day_brief.need_key(GUARD)}


def test_an_unchanged_line_is_named_once_not_repeated_and_comes_back_when_it_changes_or_after_a_week(db):
    _, keep = day_brief.night(db, NOW, facts(needs=[ETF, DRIFT]), link=LINK, seen={})
    # the next night: the same two lines with other numbers in them
    etf2 = ETF.replace("4+ night(s)", "5+ night(s)").replace("18 sessions", "17 sessions")
    drift2 = DRIFT.replace("172", "175").replace("0.479", "0.481")
    text, keep2 = day_brief.night(db, NOW + timedelta(days=1), facts(needs=[etf2, drift2]), link=LINK, seen=keep)
    # an action that is still required is said every night; a historical notice is named once, not repeated
    assert f"🚨 Action required (1):" in text and "cross-check halted" in text
    assert "Historical notice" not in text and "replayed alerts won" not in text
    assert "Earlier notices, unchanged (1): drift alarm on the every-alert forward replay." in text
    assert "Nothing needs you" not in text                                # folded is not the same as resolved
    assert {k: v["first"] for k, v in keep2.items()} == {k: "2026-12-07" for k in keep}
    # its wording changes: it is new again, in full
    # the alarm trips again: no longer "not tripped since", so it is an action, in full
    changed = drift2.replace("of 175; not tripped since]", "of 175]").replace("alert 169", "alert 175")
    text, _ = day_brief.night(db, NOW + timedelta(days=2), facts(needs=[etf2, changed]), link=LINK, seen=keep2)
    assert f"🚨 Action required (2):" in text and "It tripped at alert 175, the latest one." in text
    assert "unchanged" not in text
    # a week on, still there: the notice is said in full again
    text, _ = day_brief.night(db, NOW + timedelta(days=7), facts(needs=[etf2, drift2]), link=LINK, seen=keep2)
    assert f"ℹ️ Historical notice (1):" in text and "unchanged" not in text
    # only notices and restrictions: no action is required, and that is said
    text, _ = day_brief.night(db, NOW, facts(needs=[DRIFT, GUARD]), link=LINK, seen={})
    assert "✅ No action is required tonight." in text and "Action required" not in text
    # gone and back: new again (what is remembered is only what was in the last report)
    _, none = day_brief.night(db, NOW + timedelta(days=1), facts(needs=[]), link=LINK, seen=keep)
    assert none == {}


@pytest.mark.parametrize("line", [
    "jobs FAILED: charts, settle", "texts not delivered today: 2", "PAUSED: no new trades until RESUME",
    "megacap: position NOT closed at the open", "fade listener DOWN since 12-07 10:02 ET",
    "pending megacap: OK 123456 by 09:25 ET", "approval #7 megacap failed", "live monitor unavailable",
    "broker link state unreadable", "megacap_ext: blocked"])
def test_a_failure_that_is_not_resolved_is_texted_in_full_every_night(db, line):
    _, keep = day_brief.night(db, NOW, facts(needs=[line]), link=LINK, seen={})
    for k in range(1, 4):
        text, keep = day_brief.night(db, NOW + timedelta(days=k), facts(needs=[line]), link=LINK, seen=keep)
        assert f"• {line}" in text and "unchanged" not in text


def test_a_quiet_day_a_closed_day_and_missing_data_are_said_plainly(db):
    quiet, _ = day_brief.night(db, NOW, facts(total=0.0, groups={"fade": 0.0, "longs": 0.0}, aside={}, broker=None),
                               link=LINK, seen={})
    assert quiet.split("\n")[0] == f"[SGT] 📊 {bold('Mon 12-07')}: {bold('+$0')} today"
    assert "• Shorts on alerts: no trades" in quiet and "• Longs on alerts: no trades" in quiet
    assert "Open now: nothing in the trading books." in quiet and "✅ Nothing needs you. Jobs OK (24h)." in quiet
    assert "Not in the total" not in quiet and "🏦" not in quiet and units(quiet) < 600
    closed, _ = day_brief.night(db, NOW, facts(total=0.0, groups={}, aside={}, open_day=False,
                                               closed_words="market closed (Thanksgiving)"), link=LINK, seen={})
    assert "market closed (Thanksgiving). " in closed.split("\n")[0]
    # no site link, or a page that was not rebuilt: said, never a link to something stale
    assert day_brief.night(db, NOW, facts(), link="", seen={})[0].endswith("Full report: site link not configured.")
    assert day_brief.night(db, NOW, facts(), link=LINK, seen={}, report_ok=False)[0].endswith(
        "Full report: the page was not rebuilt tonight (see the job log).")
    # an alert trade still open at report time is unusual exposure and is said first; an unsettled one is not money
    fade_row(db, "OPEN", None, status="open")
    fade_row(db, "WAIT", None, status="est_closed")
    text, _ = day_brief.night(db, NOW, facts(), link=LINK, seen={})
    assert "Open now: ⚠️ Alert trades still open: OPEN short. They should have been closed by now." in text
    assert "OPEN (not settled), WAIT (not settled). 2 not settled yet: not in the total" in text and "(estimate)" not in text
    with pytest.raises(KeyError):                                         # no figures handed over: no text is invented
        day_brief.night(db, NOW, {}, link=LINK)


def test_many_long_lines_still_fit_one_part_and_what_was_remembered_survives_a_bad_flag(db):
    needs = [f"check {chr(65 + i)} is failing since yesterday: " + "the detail of this line goes on and on. " * 12
             for i in range(8)]
    text, keep = day_brief.night(db, NOW, facts(needs=needs), link=LINK, seen={})
    assert units(text) <= UNITS_MAX and "(more in the full report)" not in text and len(keep) == 8
    bullets = [ln for ln in text.split("\n") if ln.startswith("• check ")]
    assert len(bullets) == 8 and all(ln.endswith("goes on and on.") for ln in bullets)      # whole sentences only
    assert day_brief.load_seen(db) == {}
    day_brief.store_seen(db, keep)
    assert day_brief.load_seen(db) == keep
    db.set_flag(day_brief.SEEN_FLAG, "{not json")
    assert day_brief.load_seen(db) == {}                                  # unreadable: every line is new again
    db.set_flag(day_brief.SEEN_FLAG, json.dumps({"k": "not a dict", "j": {"first": "bad date", "fp": "x"}}))
    seen = day_brief.load_seen(db)
    full, same, _ = day_brief.sort_needs(["a line"], seen, DAY)
    assert full == ["a line"] and same == []


def test_the_short_text_carries_the_dollars_of_the_full_report_it_was_built_with(db):
    """The headline is not added up a second time: ``digest.build`` hands its own figures over."""
    busy(db)
    f: dict = {}
    full = digest.build(db, NOW, fills=[], problems=["a problem of tonight"], broker="broker line", research=[], facts=f)
    assert {"total", "groups", "aside", "needs", "setup", "revised", "open_day", "closed_words", "broker"} <= set(f)
    assert "a problem of tonight" in f["needs"] and f["broker"] == "broker line"
    text, _ = day_brief.night(db, NOW, f, link=LINK, seen={})
    assert f"{bold(digest.usd(f['total']))} today" in text.split("\n")[0]
    from sgt.ops.sms_style import plain

    assert f"{digest.usd(f['total'])} today" in plain(full.split("\n")[0])    # the full report's own headline figure
    assert "• a problem of tonight" in text and "🏦 broker line" in text
    assert digest.build(db, NOW, fills=[], problems=["a problem of tonight"], broker="broker line", research=[]) == full


def test_the_midnight_text_is_the_days_final_figures_by_book(db):
    busy(db)
    fade_row(db, "LATE", None, status="est_closed")
    text = day_brief.midnight(db, DAY, link=LINK)
    lines = text.split("\n")
    # one trade of the fixture is still a live estimate at midnight: the headline says so instead of "final"
    assert lines[0].startswith(f"[SGT] 🌙 {bold('Mon Dec 7')}, not final (1 trade not settled, estimated): ")
    assert lines[1] == "Paper result; separate simulated books, dollars added up (not one account's return)."
    assert "• Shorts on alerts: " in text and "5 trades (3 won)" in text and "LATE +$109 (estimate)" in text
    assert "• Megacap long stock picks: -$100" in text and "Not in the total, measurement only: +$" in text
    assert "Not in the total, yardsticks: -$" in text and lines[-1] == f"Full report: {LINK}report"
    assert units(text) <= 900 and parts(text) == [text]
    from sgt.ops import summary

    # the same total as the full summary's own last line
    full = summary.build(db, DAY)
    total = next(ln for ln in full.split("\n") if "Paper total" in ln).rsplit(": ", 1)[1]
    assert total in lines[0]


def test_the_report_page_keeps_every_word_as_data_never_as_markup(db):
    evil = "<script>alert(1)</script> & </pre><img src=x onerror=alert(2)> " + bold("RECORD")
    assert report_page.update(db, "night", evil, NOW)
    report_page.keep_card(db, "short", 7, "TWG", lambda: f"card {bold('FADE IN')} <b>x</b>\nline two")
    report_page.keep_card(db, "long", 8, "JZ", lambda: 1 / 0)             # a card that cannot be built: logged, skipped
    assert report_page.update(db, "midnight", "midnight text\nsecond line", NOW + timedelta(hours=3))
    page = Path("reports/charts/report.html").read_text()
    assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &lt;/pre&gt;" in page
    assert "onerror=alert(2)&gt; RECORD" in page                          # styling removed: searchable text
    assert "Nightly report, in full" in page and "Midnight summary, in full" in page and "midnight text" in page
    assert "TWG short" in page and "card FADE IN &lt;b&gt;x&lt;/b&gt;\nline two" in page and "JZ long" not in page
    assert page.count("<pre>") == 3 and "/*SGT-" not in page and "<!--SGT" not in page and "<!--BODY-->" not in page
    state = json.loads(Path("reports/charts/report.json").read_text())
    assert set(state) == {"night", "midnight"} and state["night"]["text"].endswith("RECORD")
    # bounded: an over-long text is cut, an unknown kind writes nothing, a broken state file starts again
    assert report_page.update(db, "night", "x" * 100_000, NOW + timedelta(hours=4))
    assert len(json.loads(Path("reports/charts/report.json").read_text())["night"]["text"]) == report_page.TEXT_MAX
    assert report_page.update(db, "weekly", "nope", NOW + timedelta(hours=5)) is False
    Path("reports/charts/report.json").write_text("{broken")
    assert report_page.update(db, None, None, NOW + timedelta(hours=6))
    assert "Not written yet." in Path("reports/charts/report.html").read_text()


def test_a_kept_card_always_fits_its_row_whole_and_the_secret_link_never_reaches_the_page(db, monkeypatch):
    long_card = "\n".join("📐 " + "é" * 90 for _ in range(60))            # non-ASCII: six characters each in the row
    report_page.keep_card(db, "short", 1, "BIG", lambda: long_card)
    (kept,) = report_page.cards(db, NOW - timedelta(days=400))
    assert kept["card"] and long_card.startswith(kept["card"]) and kept["card"].endswith("é")
    with db.read() as c:
        (detail,) = c.execute("SELECT detail FROM audit WHERE event=?", (report_page.CARD_EVENT,)).fetchone()
    assert len(detail) <= 4000 and json.loads(detail)["symbol"] == "BIG"
    assert report_page.cards(db, datetime(2100, 1, 1, tzinfo=timezone.utc)) == []
    text = "line one\n📈 Charts: " + LINK + "\nline three"
    assert report_page.without_link(text, LINK) == "line one\nline three" and report_page.without_link(text, "") == text
    monkeypatch.setattr(report_page.chartserver, "link", lambda: LINK)
    report_page.keep_card(db, "long", 2, "LNK", lambda: "LONG IN\n🔗 https://chart.example/LNK\n🖼 All trades: " + LINK)
    assert report_page.cards(db, NOW - timedelta(days=400))[0]["card"] == "LONG IN\n🔗 https://chart.example/LNK"


def test_a_standing_line_is_reworded_only_from_its_own_parts_and_anything_else_is_only_shortened():
    cut = ("fade forward record (every alert): win rate 0.479 vs validated 0.573, binomial p=0.0088 < 0.01 -> results "
           "are below the tested expectation: size for new trades of alert fade (no-news) cut to 25% (was 25%). It never "
           "restores itself and no result restores it: full size returns only on the owner's explicit word.")
    assert day_brief.plain_need(cut) == ("Size response to the drift alarm: new alert fade (no-news) trades stay at 25% "
                                         "of full size. It never restores itself; full size returns only on your word.")
    assert "trades are now at 12% of full size" in day_brief.plain_need(cut.replace("cut to 25% (was 25%)", "cut to 12% (was 25%)"))
    assert day_brief.plain_need(ETF.split(" No new signal")[0]) == "ETF price check has failed since 12-02: cross-check halted on SHY."
    for other in ("jobs FAILED: charts", "ETF price check failing", "DRIFT something else entirely", "", "pending megacap: OK 1 by 09:25 ET"):
        assert day_brief.plain_need(other) is None                        # not a known shape: never reworded
    assert day_brief._cut("One sentence here. " * 20, 60) == "One sentence here. One sentence here. One sentence here."
    # not even one sentence fits: the line is named and the report page is pointed to; never a cut inside a sentence
    assert day_brief._cut("check X: " + "word " * 100, 30) == "check X: the detail is in the full report."
    assert day_brief._cut("short", 30) == "short"
    # the name and the key of a line ignore the numbers in it, and nothing else
    assert day_brief.need_key(ETF) == day_brief.need_key(ETF.replace("12-02 (4+", "12-03 (9+"))
    assert day_brief.need_key(ETF) != day_brief.need_key(DRIFT)
    assert day_brief.need_label("x" * 200) == "x" * 69 + "…"


def test_the_compact_stand_in_is_the_head_of_the_full_report_in_one_part_with_every_needs_line(db):
    """Owner 2026-12-08: a failure of the short text must not bring the seven-part report back."""
    full = "\n".join([
        f"[SGT] 📊 {bold('Mon 12-07')}: +$13 today (paper; separate trading books, summed)", "fade +$113, long stock picks -$100",
        "not in the total: model tests +$391, yardsticks -$2,532", "", f"🚨 {bold('NEEDS YOU')}", f"• {ETF}", f"• {DRIFT}",
        "• jobs FAILED: digest (exit 1)", "", f"\U0001F4B5 {bold('TODAY')}"] + [f"detail line {i} " + "z" * 150 for i in range(60)])
    t = day_brief.night_basic(full, link=LINK)
    assert units(t) <= 1490 and "detail line" not in t and "TODAY" not in t
    lines = t.split("\n")
    assert lines[0].startswith("[SGT] 📊") and "+$13 today" in lines[0] and lines[1] == "fade +$113, long stock picks -$100"
    assert "• jobs FAILED: digest (exit 1)" in lines                       # a failure line is never dropped
    assert "• ETF price check failing since at least 12-02 (4+ night(s)): cross-check halted on SHY." in lines
    assert lines[-2] == ("⚠️ Tonight's short report could not be built (fault logged). This is the head of the full "
                         "report.") and lines[-1] == f"Full report: {LINK}report"
    assert "page was not rebuilt" in day_brief.night_basic(full, link=LINK, report_ok=False)
    huge = "\n".join(["[SGT] head"] + [f"• need {i} " + "y" * 300 for i in range(30)])
    assert units(day_brief.night_basic(huge, link=LINK)) <= 1490 or day_brief.night_basic(huge, link=LINK).count("• need") == 30


def test_midnight_says_not_final_while_a_trade_is_an_estimate_and_leads_with_an_undelivered_text(db):
    fade_row(db, "AAA", 0.02)
    fade_row(db, "LATE", None, status="est_closed")
    t = day_brief.midnight(db, DAY, link=LINK, notes=[
        'texts NOT delivered by the carrier: 1 of 1 sent since Mon 20:30 ET. Which: Mon 20:50 "[SGT] report. Mon…" '
        "(carrier error 30007). No later text is confirmed delivered yet. The trades and the latest full report are on "
        "the site"])
    lines = t.split("\n")
    assert ", not final (1 trade not settled, estimated): " in lines[0] and ", final:" not in lines[0]
    assert lines[1] == ("🚨 1 text did not reach your phone: Mon 20:50 (carrier error 30007). No later text is confirmed "
                        "delivered yet. The full report is on the site.")
    with db.tx() as c:
        c.execute("DELETE FROM fade_trades WHERE symbol='LATE'")
    assert ", final: " in day_brief.midnight(db, DAY, link=LINK).split("\n")[0]


def long_row(db, sym, status, net=None, ref=None, rule=None, est_exit=5.15, i=[0]):
    i[0] += 1
    with db.tx() as c:
        c.execute("INSERT INTO long_trades(fade_id, symbol, session, kind, status, weight, entry_ts, est_entry, est_exit, "
                  "net, ref_entry, cost_rule, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (9000 + i[0], sym, DAY.isoformat(), "base", status, 0.005,
                   iso(NOW.astimezone(timezone.utc) - timedelta(hours=6)), 5.20, est_exit, net, ref, rule, "x"))


def test_a_long_priced_from_the_offer_is_named_for_what_each_of_its_figures_is(db):
    """Owner 2026-12-09: "Label replay headline dollars separately from offer-priced live estimates." A long whose
    live estimate was priced at the offer has a settled figure that is the rule replay from the signal price; the
    two are never shown under one unqualified name. A long booked at its signal price reads as it always did."""
    from sgt.fast import est_costs

    long_row(db, "OLDW", "settled", net=0.02)                               # booked at its signal price: no reference kept
    plain_night, _ = day_brief.night(db, NOW, facts(groups={"fade": 0.0, "longs": 10.0}), link=LINK, seen={})
    assert "• Longs on alerts: " in plain_night and "rule replay" not in plain_night
    assert "rule replay" not in day_brief.midnight(db, DAY, link=LINK)
    long_row(db, "NUSX", "settled", net=-0.012, ref=5.215, rule=est_costs.OFFER_RULE)
    long_row(db, "WAIT", "est_closed", ref=5.215, rule=est_costs.OFFER_RULE)
    night, _ = day_brief.night(db, NOW, facts(groups={"fade": 0.0, "longs": 4.0}), link=LINK, seen={})
    assert "• Longs on alerts (settled = rule replay from the signal price): " in night
    assert "WAIT (not settled)" in night and "1 not settled yet: not in the total" in night
    mid = day_brief.midnight(db, DAY, link=LINK)
    assert "• Longs on alerts (settled = rule replay from the signal price): " in mid
    assert "(estimate priced at the offer)" in mid and mid.count("(estimate priced at the offer)") == 1
    assert parts(night) == [night] and parts(mid) == [mid]


def test_a_text_built_before_the_close_says_it_is_a_preview_in_its_second_line(db):
    """Owner 2026-12-09: "explicitly label the preview". The label is ``digest.build``'s own (``facts["preview"]``);
    a text built after the close has none."""
    label = "PREVIEW at 11:00 ET, during the session of Mon 12-07: today's figures are not final."
    text, _ = day_brief.night(db, NOW, facts(preview=label), link=LINK, seen={})
    assert text.split("\n")[1] == f"⏳ {label}"
    assert "PREVIEW" not in day_brief.night(db, NOW, facts(), link=LINK, seen={})[0]
    assert "PREVIEW" not in day_brief.night(db, NOW, facts(preview=None), link=LINK, seen={})[0]
