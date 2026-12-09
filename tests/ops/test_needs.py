"""The "needs you" lines by class, in whole sentences, with nothing said twice (owner 2026-12-09).

"Combine SHY's data failure and its failed ETF job into one actionable item. Distinguish 'action required' from
'restriction active' and 'historical notice.' Keep the old carrier failure visible in the report until resolved, but
do not repeatedly present it as a new failure. Use complete short sentences. Do not cut each bullet mid-sentence with
'more in the full report.' Label the 179-event drift population accurately: every-alert forward replay, not executed
live trades. Keep essential action, consequence, and deadline in the text; put supporting statistics behind the
report link." """
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from sgt.learning import live_monitor
from sgt.ops import day_brief, delivery, digest, needs, text_guard
from sgt.ops.sms_style import parts, units
from sgt.ops.store import OpsStore

ET = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 8, 20, 50, tzinfo=ET)
ETF = ("ETF price check failing since at least 12-02 (5+ night(s)): cross-check halted on SHY. SHY: differs most on "
       "2026-12-01 (30.6 bp), the ex-dividend date of a $0.25242 distribution that the cross-check source has applied "
       "and the primary source has not; without that day the two agree (0.9998). A publication lag at the primary "
       "source, not a market halt. No new signal is written, the evaluation is not reported, the sleeves keep their "
       "weights. Next month's weights are due the night of 01-04 (17 sessions).")
DRIFT = ("DRIFT fade forward record (every alert): 179 alerts replayed (every-alert forward replay, not executed live "
         "trades), +0.19%/alert (±2.8%), win 49%; tested +1.12%, win 57% -> win rate 0.479 vs validated 0.573, binomial "
         "p=0.0088 < 0.01 [tripped at alert 169 of 179; not tripped since]")
GUARD = f"alert fade (no-news): drift guard holds new trades at 25% of size ({live_monitor.RESTORE})"
LIVE = ("DRIFT long book (paper): 41 live trades, -2.10%/trade (±1.9%), win 17%; tested -0.89%, win 37% -> win rate "
        "0.171 vs validated 0.370, binomial p=0.0040 < 0.01 [tripped at trade 41 of 41]")


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def test_each_line_is_an_action_a_restriction_or_a_notice_and_an_unknown_line_is_an_action():
    assert needs.classify(ETF) == needs.ACTION and needs.classify("jobs FAILED: charts 12-08 16:20") == needs.ACTION
    assert needs.classify(GUARD) == needs.RESTRICTION and needs.classify("PAUSED: no new trades until RESUME") == needs.RESTRICTION
    assert needs.classify("x: size for new trades of alert fade (no-news) cut to 25% (was 50%)") == needs.RESTRICTION
    assert needs.classify(DRIFT) == needs.NOTICE              # tripped earlier, not since
    assert needs.classify(LIVE) == needs.ACTION               # tripped on the latest trade: not history
    assert needs.classify("short texts that fell back to a stand-in (24h): 1") == needs.NOTICE
    assert needs.classify("something nobody has seen before") == needs.ACTION           # never demoted
    got = needs.by_class([DRIFT, ETF, GUARD, "new thing"])
    assert list(got) == list(needs.ORDER) and got[needs.ACTION] == [ETF, "new thing"]
    assert sum(len(v) for v in got.values()) == 4             # nothing dropped
    # the marks the classes are read from are the ones the writers use
    assert (needs.CARRIER_BAD, needs.CARRIER_CLOSED, needs.CARRIER_OLD) == (delivery.BAD_HEAD, delivery.CLOSED, delivery.OLD_HEAD)
    assert GUARD.startswith("alert fade (no-news): drift guard holds new trades at 25% of size")
    assert needs.FELL_BACK in "short texts that fell back to a stand-in (24h): the count could not be read"
    assert hasattr(text_guard, "fallback_line")


def test_the_drift_population_is_named_for_what_it_is():
    """The forward record replays EVERY alert; it is not the trades the live book took."""
    r = {"book": live_monitor.FORWARD.name, "n": 179, "expected": 0.0112, "tested_win": 0.573, "mean": 0.0019,
         "half_width": 0.028, "win": 0.49, "alarms": ["win rate 0.479 vs validated 0.573, binomial p=0.0088 < 0.01"],
         "tripped_at": 169, "unit": live_monitor.REPLAY_UNIT}
    assert live_monitor.line(r) == "! " + DRIFT
    said = needs.plain(DRIFT)
    assert said == ("Drift alarm on the every-alert forward replay of the short rule: 49% of 179 replayed alerts won, "
                    "against 57% in its test. This counts every alert, not the trades we took. It tripped at alert 169 "
                    "and has not tripped since.")
    assert "live trades won" not in said and "binomial" not in said
    assert needs.plain(LIVE) == ("Drift alarm, long book (paper): 17% of 41 live paper trades won, against 37% in its "
                                 "test. It tripped at trade 41, the latest one.")
    assert needs.short_name(DRIFT) == "drift alarm on the every-alert forward replay"


def test_the_text_keeps_action_consequence_and_deadline_in_whole_sentences():
    merged = ETF + f" {needs.ETF_JOB} (etf 12-08 17:45): one issue, not two."
    assert needs.plain(merged) == (
        "ETF price check has failed since 12-02: cross-check halted on SHY. Consequence: no new ETF signal is written "
        "and the ETF books keep their weights. The nightly ETF job fails for the same reason; it is this one issue. "
        "Deadline: it has to be settled before 01-04, when next month's weights are due.")
    assert needs.plain(GUARD) == ("Shorts on alerts: new trades stay at 25% of full size (drift guard). Full size "
                                  "returns only on your word.")
    # a line of no known shape: its leading whole sentences, never a cut inside one
    long = "check A is failing since yesterday: first part. " + "More detail follows here. " * 20
    assert needs.short(long, 80) == "check A is failing since yesterday: first part. More detail follows here."
    assert needs.short("check A: " + "word " * 80, 60) == "check A: the detail is in the full report."
    assert needs.short("jobs FAILED: charts 12-08 16:20") == "jobs FAILED: charts 12-08 16:20."
    for line in (ETF, merged, DRIFT, GUARD, LIVE, long):
        assert needs.short(line, 120).endswith(".") and "more in the full report" not in needs.short(line, 120)


# ---- the SHY data failure and its failed ETF job are one item ------------------------------------------------------
def etf_log(tmp_path, body):
    p = tmp_path / "forward.log"
    p.write_text("=== 2026-12-07 17:45:00 job etf\nok\n=== 2026-12-08 17:45:00 job etf\n" + body)
    return {"etf": p, "charts": tmp_path / "none.log"}


def test_the_failed_etf_job_is_folded_into_the_price_check_line_when_it_failed_on_that_check(tmp_path):
    logs = etf_log(tmp_path, "HALT: ['SHY'] disagree with Alpaca (< 0.999); evaluation must not be reported\n"
                             "DATA CHECK FAILED (cross-check halted on SHY), since at least 2026-12-02, night 5.\n!!! exit 1\n")
    fails = digest.job_failures(NOW, logs)
    assert fails == ["etf 12-08 17:45"] and digest.etf_job_halted(NOW, logs["etf"])
    etf, left = digest.one_etf_item([ETF], fails + ["charts 12-08 16:20"], NOW, logs)
    assert left == ["charts 12-08 16:20"]                       # another job's failure stays its own line
    assert etf == [ETF + f" {needs.ETF_JOB} (etf 12-08 17:45): one issue, not two."]
    assert needs.classify(etf[0]) == needs.ACTION and "it is this one issue" in needs.plain(etf[0])


def test_an_etf_job_that_failed_for_another_reason_stays_its_own_failure(tmp_path):
    logs = etf_log(tmp_path, "Traceback (most recent call last):\nKeyError: 'close'\n!!! exit 1\n")
    fails = digest.job_failures(NOW, logs)
    assert not digest.etf_job_halted(NOW, logs["etf"])
    assert digest.one_etf_item([ETF], fails, NOW, logs) == ([ETF], fails)
    # the check is not failing (no standing line): a failed job is never folded into nothing
    halted = etf_log(tmp_path, "HALT: ['SHY']\n!!! exit 1\n")
    assert digest.one_etf_item([], digest.job_failures(NOW, halted), NOW, halted) == ([], ["etf 12-08 17:45"])
    # two failed runs, one of them for another reason: not the same issue
    two = etf_log(tmp_path, "HALT: ['SHY']\n!!! exit 1\n=== 2026-12-08 18:10:00 job etf\nboom\n!!! exit 2\n")
    assert not digest.etf_job_halted(NOW, two["etf"]) and not digest.etf_job_halted(NOW, tmp_path / "missing.log")
    assert not digest.etf_job_halted(NOW, None)


# ---- an old carrier failure stays on the report until resolved, and is not a new failure every night -----------------
def row(at, status, body="[SGT] report", code=None):
    return {"date_sent": at, "status": status, "error_code": code, "body": body, "direction": "outbound-api"}


SINCE = datetime(2026, 12, 7, 20, 40, tzinfo=ET)
BAD = row("Tue, 08 Dec 2026 01:50:07 +0000", "undelivered", "(7/8) fade exec. 51 trades", 30007)
OK_AFTER = row("Tue, 08 Dec 2026 05:05:00 +0000", "delivered", "[SGT] midnight")
OK_BEFORE = row("Tue, 08 Dec 2026 01:50:05 +0000", "delivered", "(1/8) [SGT] report")
AT = datetime(2026, 12, 9, 1, 50, tzinfo=timezone.utc)


def test_a_failure_followed_by_delivered_texts_is_a_closed_notice_and_nothing_is_carried():
    line, keep = delivery.report(lambda s: [OK_BEFORE, BAD, OK_AFTER], SINCE, AT)
    assert keep is None and delivery.CLOSED + ", so this is closed" in line
    assert needs.classify(line) == needs.NOTICE
    assert needs.short(line) == ("1 text did not reach your phone: Mon 20:50 (carrier error 30007). Texts sent after "
                                 "that were delivered. The full report is on the site.")


def test_a_failure_with_no_later_delivered_text_is_an_action_and_is_carried_until_it_is_seen_resolved(db):
    line, keep = delivery.report(lambda s: [OK_BEFORE, BAD], SINCE, AT)             # delivered BEFORE it does not close it
    assert needs.classify(line) == needs.ACTION and "No later text is confirmed delivered yet" in line
    assert keep == {"first": "Tue 12-08", "which": 'Mon 20:50 "(7/8) fade exec. 51 trades…" (carrier error 30007)'}
    delivery.store_open(db, keep)
    assert delivery.load_open(db) == keep
    # the next night: the failed text is outside the window; nothing sent since has a receipt yet
    nxt, later = SINCE + timedelta(days=1), AT + timedelta(days=1)
    line2, keep2 = delivery.report(lambda s: [], nxt, later, carried=keep)
    assert keep2 == keep and needs.classify(line2) == needs.NOTICE                  # an earlier failure, not a new one
    assert line2.startswith("carrier failure first reported Tue 12-08 (") and "not yet shown resolved" in line2
    assert needs.short(line2) == ("The carrier failure first reported Tue 12-08 is not yet shown resolved: no later text "
                                  "is confirmed delivered.")
    assert not day_brief.ALWAYS.search(line2)                                       # named once, then folded
    # the list cannot be read: still carried, and the unreadable list is said as well
    line3, keep3 = delivery.report(lambda s: None, nxt, later, carried=keep)
    assert keep3 == keep and line3.startswith(delivery.UNREADABLE) and "Earlier: carrier failure first reported" in line3
    assert needs.classify(line3) == needs.ACTION and needs.short(line3).startswith("text delivery status could not be read")
    # nothing sent since has a receipt and one is overdue: tonight's finding leads, the earlier failure follows
    stuck = row("Wed, 09 Dec 2026 02:00:00 +0000", "sent")
    line6, keep6 = delivery.report(lambda s: [stuck], nxt, later, carried=keep)
    assert keep6 == keep and line6.startswith("texts with NO delivery receipt") and "Earlier: carrier failure" in line6
    # a later text is delivered: resolved, said once, nothing carried
    done = row("Wed, 09 Dec 2026 01:50:05 +0000", "delivered")
    line4, keep4 = delivery.report(lambda s: [done], nxt, later, carried=keep)
    assert keep4 is None and "resolved, the texts sent since Tue 20:40 ET were delivered" in line4
    assert needs.short(line4) == "The carrier failure first reported Tue 12-08 is resolved: later texts were delivered."
    delivery.store_open(db, keep4)
    assert delivery.load_open(db) is None
    assert delivery.report(lambda s: [done], nxt, later, carried=None) == (None, None)   # the night after: no line
    # a new failure while one is carried keeps the first night it was reported
    again = row("Wed, 09 Dec 2026 01:50:07 +0000", "failed", "[SGT] report", 30003)
    line5, keep5 = delivery.report(lambda s: [again], nxt, later, carried=keep)
    assert keep5["first"] == "Tue 12-08" and needs.classify(line5) == needs.ACTION and day_brief.ALWAYS.search(line5)
    db.set_flag(delivery.OPEN_FLAG, "{not json")
    assert delivery.load_open(db) is None                                           # unreadable: nothing carried


def test_the_night_text_shows_the_classes_once_each_and_splits_only_at_line_ends(db):
    facts = {"total": 302.0, "groups": {"fade": 317.0, "longs": -16.0}, "aside": {}, "setup": None, "revised": [],
             "open_day": True, "closed_words": "", "broker": None,
             "needs": [ETF + f" {needs.ETF_JOB} (etf 12-08 17:45): one issue, not two.", DRIFT, GUARD]
             + [f"check {i} is failing: " + "a whole sentence of detail here. " * 9 for i in range(9)]}
    text, _ = day_brief.night(db, NOW, facts, link="", seen={})
    assert text.count("Action required (10):") == 1 and text.count("Restriction active (1):") == 1
    assert text.count("Historical notice (1):") == 1 and "jobs FAILED: etf" not in text
    assert "more in the full report" not in text and "…" not in text
    got = parts(text)
    assert len(got) >= 1 and all(units(p) <= 1490 for p in got)
    import re
    whole = [ln for p in got for ln in re.sub(r"^\(\d+/\d+\)\s*", "", p).split("\n")]
    assert [ln for ln in text.split("\n") if ln] == [ln for ln in whole if ln]    # every line whole, in order, once


NEXT = ("the 09:20 ET recovery job closes what is not renewed at the next session's official open (paper assumption); "
        "the overnight move is carried in full")


def held(book, pos, long_usd, short_usd, why="no live decision 12-09", nxt=NEXT):
    """A line exactly as ``model_books.open_problems`` writes it (its own test pins that the shape is read here)."""
    return (f"{book} holds {pos} after the 12-09 close: {why}. Unintended exposure ${long_usd:,.0f} long, "
            f"${short_usd:,.0f} short (paper); {nxt}; its return is not a model call")


HELD = [held("megacap", "NVDA short 10%, META short 25%", 0, 36742),
        held("megacap_ext", "RDDT long 19%, AVGO long 16%, JPM long 25%", 62015, 0),
        held("megacap_long", "RDDT long 5%, AVGO long 5%, JPM long 5%", 14190, 0)]


def test_model_books_holding_without_a_decision_for_one_reason_are_one_item_in_whole_sentences():
    """Observed on the runner 2026-12-09 (a read-only render with the deployed code): three near-identical bullets,
    each reduced to "...: the detail is in the full report", one of them cut with an ellipsis."""
    got = needs.together(["channel quiet: 0 alerts today", *HELD, GUARD], digest.name)
    assert len(got) == 3 and got[0].startswith("channel quiet") and got[2] == GUARD      # the others: untouched, in order
    one = got[1]
    assert one == (f"3 model books hold positions that no applied decision backs after the 12-09 close "
                   f"({digest.name('megacap')}, {digest.name('megacap_ext')}, {digest.name('megacap_long')}): no live "
                   "decision 12-09. Unintended exposure $76,205 long, $36,742 short (paper) in total. The 09:20 ET "
                   "recovery job closes what is not renewed at the next session's open (a paper assumption); the "
                   "overnight move is carried in full.")
    assert needs.classify(one) == needs.ACTION and needs.short(one, 80) == one           # never shortened, never named
    # one book alone keeps its own item: its positions, its dollars, what happens next
    (alone,) = needs.together([HELD[0]], digest.name)
    assert alone == (f"{digest.name('megacap')} holds NVDA short 10%, META short 25% after the 12-09 close: no live "
                     "decision 12-09. Unintended exposure $0 long, $36,742 short (paper). The 09:20 ET recovery job "
                     "closes what is not renewed at the next session's open (a paper assumption); the overnight move "
                     "is carried in full.")
    assert needs.short(alone, 80) == alone and needs.short(HELD[0], 80).startswith("megacap holds NVDA short 10%")
    # a different reason, or recovery switched off, is a different item: nothing is merged across causes
    off = "nothing closes it before the book's next closing run (next-open recovery is switched off)"
    mixed = needs.together([HELD[0], held("megacap_ext", "JPM long 25%", 25000, 0, why="the 12-09 decision was valid but "
                            "was not applied to the book (book step did not run)"), held("megacap_long", "JPM long 5%",
                            5000, 0, nxt=off)], digest.name)
    assert len(mixed) == 3 and "Nothing closes them before the book's next closing run" in mixed[2]
    assert all("model books hold" not in m for m in mixed)


def test_a_text_that_needs_two_parts_anyway_keeps_its_fullest_wording(db):
    """The lines are worded with less room in steps until the text fits one part. When no step fits, the smallest
    room must not be what is sent: it named lines instead of saying them and the text was two parts all the same."""
    lines = [f"check {i} is failing on the nightly comparison of its two sources, which are both kept. Its job stays "
             f"red until the comparison passes." for i in range(12)]              # two sentences, 150 characters
    facts = {"total": 0.0, "groups": {}, "aside": {}, "setup": None, "revised": [], "open_day": True,
             "closed_words": "", "broker": None, "needs": [*HELD, *lines]}
    text, _ = day_brief.night(db, NOW, facts, link="", seen={})
    assert len(parts(text)) == 2 and "the detail is in the full report" not in text and "…" not in text
    assert text.count("model books hold positions") == 1 and "megacap_ext holds" not in text
    assert all(120 < len(ln) <= 170 and f"• {ln}" in text for ln in lines)               # each said in full, both sentences


def test_a_first_sentence_longer_than_the_room_is_kept_whole():
    line = ("megacap_ext holds RDDT long 19%, AVGO long 16%, JPM long 25% in a shape this module does not know: no live "
            "decision 12-09. A second sentence that does not fit.")
    assert needs.sentences(line, 80) == line.split(". ")[0] + "."
    long_first = "x" * 300 + ". Second."
    assert needs.sentences("job: " + long_first, 80) == "job: the detail is in the full report."


def test_the_midnight_text_says_the_recorder_is_off_as_a_restriction_in_one_sentence():
    off = ("📡 feed recorder 2026-12-08: not measured: its nightly job has written no line [OFF file present: the "
           "recorder is off until a person removes it]")
    assert day_brief.recorder_words(off) == ("🔒 Restriction active: the feed recorder is off (its OFF file is present) "
                                             "and stays off until you say otherwise. Nothing was measured for this "
                                             "session.")
    on = "📡 feed recorder 2026-12-08: inside tolerance on all three checks."
    assert day_brief.recorder_words(on) == on
