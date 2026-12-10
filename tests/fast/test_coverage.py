"""Entry coverage (src/sgt/fast/coverage.py, owner 2026-12-04): one class per stock-day, feed-limited skips apart from
absent trading, borrow and the other gates; counts only; reads no price and no result."""
from __future__ import annotations

from datetime import date

import pytest

from sgt.fast import coverage as cov
from sgt.fast import fade, would_have
from sgt.ops.store import OpsStore

D = date(2026, 12, 4)
TRADED = "official tape traded in the registered entry minute: a later entry would have been a substitute"


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def alert(db, symbol, status, reason=None, session="2026-12-04", i=[0], **cols):
    i[0] += 1
    base = {"symbol": symbol, "session": session, "alert_type": "new_high", "posted_at": f"{session}T15:00:00+00:00",
            "channel": "-1", "message_id": i[0], "status": status, "reason": reason,
            "created_at": f"{session}T15:00:05+00:00", **cols}
    with db.tx() as c:
        c.execute(f"INSERT INTO fade_trades({', '.join(base)}) VALUES ({', '.join('?' * len(base))})", list(base.values()))
        return c.execute("SELECT last_insert_rowid()").fetchone()[0]


def watch(db, fade_id, symbol, status, session="2026-12-04"):
    with db.tx() as c:
        c.execute("INSERT INTO long_trades(fade_id, symbol, session, status, created_at) VALUES (?,?,?,?,?)",
                  (fade_id, symbol, session, status, f"{session}T16:00:00+00:00"))


def test_ten_refusals_of_one_stock_are_one_stock_day_and_the_classes_reconcile(db):
    """The morning of 2026-12-04 as recorded: GOVX refused ten times for borrow is ONE stock-day; OFAL is the feed's
    cost once the night's replay has marked it; JAGX had no trade on the tape; ELPW is a repeat; a premarket alert is
    outside the hours and in no other count."""
    for _ in range(10):
        alert(db, "GOVX", "filtered", fade.BORROW_NONE)
    alert(db, "OFAL", "skipped", fade.SUBSTITUTE_REASON)                         # not replayed yet
    alert(db, "JAGX", "skipped", fade.NO_PRINT_REASON, wh_note=would_have.NO_TRADE)
    alert(db, "ELPW", "filtered", fade.REPEAT_REASON)
    alert(db, "ABTS", "filtered", fade.NEWS_REASON)
    alert(db, "ABTS", "filtered", "price 0.7300 outside $1-50")                  # the same stock: one class (first met)
    alert(db, "PRE", "filtered", "outside 09:30-15:44")
    alert(db, "CYAB", "settled", "60 min", session="2026-12-03", est_entry=2.2)
    alert(db, "CYAB", "filtered", fade.REPEAT_REASON, session="2026-12-03")      # entered wins over its later refusal
    alert(db, "CCTG", "skipped", fade.NO_PRINT_REASON, session="2026-12-03", wh_entry=1.23)     # the replay entered
    k = cov.counts(db, D)
    assert k["sessions"] == 2 and k["stock_days"] == 8 and k["in_hours"] == 7
    assert k["gated"] == 3 and dict(k["gates"]) == {"no shares": 1, "repeat": 1, "news": 1}
    assert k["entry_step"] == 4 and k["by"][cov.ENTERED] == 1
    assert dict(k["skips"]) == {cov.PENDING: 1, cov.ABSENT: 1, cov.FEED_LATER: 1}
    assert k["in_hours"] == k["gated"] + k["entry_step"]                          # every stock-day is in one class
    line = cov.line(db, D)
    assert line == ("entry coverage, last 2 sessions (12-03 to 12-04; counts of eligibility, not of results): "
                    "shorts: 7 stock-days alerted in the entry hours; a gate stopped 3 (news 1, no shares 1, repeat "
                    "1); reached the entry step 4: entered 1, eligibility missed (the registered replay entered, our "
                    "feed had no print) 1, no trade on the tape 1, not replayed yet 1. longs: 0 watches, 0 with a "
                    "setup: opened 0, over the cost cap 0")
    assert "$" not in line and "%" not in line


def test_the_feeds_cost_is_named_in_both_its_forms_and_longs_are_counted_by_watch(db):
    a = alert(db, "AEHL", "skipped", fade.SUBSTITUTE_REASON, entry_official=TRADED, wh_entry=3.1)
    b = alert(db, "DDC", "skipped", fade.NO_PRINT_REASON, wh_entry=2.0)
    c = alert(db, "LATE", "skipped", "alert received late")
    d = alert(db, "WAIT", "pending")
    for fid, sym, st in ((a, "AEHL", "none"), (b, "DDC", "costly"), (c, "LATE", "settled"), (d, "WAIT", "over")):
        watch(db, fid, sym, st)
    k = cov.counts(db, D)
    assert dict(k["skips"]) == {cov.FEED_MINUTE: 1, cov.FEED_LATER: 1, "alert received late": 1}
    line = cov.line(db, D)
    assert "entered 0, waiting 1, eligibility missed (the registered replay entered, our feed had no print) 2" in line
    assert "other alert received late 1" in line
    assert line.endswith("longs: 4 watches, 3 with a setup: opened 1, over the cost cap 1, over 1")


def test_a_replay_with_no_official_bars_is_unknown_and_stays_apart_from_missed_and_absent(db):
    """Owner 2026-12-04: unknown or unreplayed events remain separate. No bars is not "the tape did not trade"."""
    alert(db, "NOB", "skipped", fade.NO_PRINT_REASON, wh_note=would_have.NO_BARS)
    alert(db, "NEW", "skipped", fade.NO_PRINT_REASON)
    alert(db, "ABS", "skipped", fade.NO_PRINT_REASON, wh_note=would_have.NO_TRADE)
    k = cov.counts(db, D)
    assert dict(k["skips"]) == {cov.UNKNOWN: 1, cov.PENDING: 1, cov.ABSENT: 1}
    line = cov.line(db, D)
    assert "eligibility missed (the registered replay entered, our feed had no print) 0, no trade on the tape 1, " \
           "unknown (no official bars) 1, not replayed yet 1" in line


def test_only_the_last_sessions_are_counted_and_no_rows_gives_no_line(db):
    assert cov.line(db, D) is None
    for k in range(1, 13):
        alert(db, f"S{k}", "settled", "60 min", session=f"2026-11-{k:02d}", est_entry=1.0)
    alert(db, "LATER", "settled", "60 min", session="2026-12-08", est_entry=1.0)           # after ``day``: not counted
    k = cov.counts(db, D)
    assert k["sessions"] == 10 and k["from"] == "2026-11-03" and k["to"] == "2026-11-12" and k["by"][cov.ENTERED] == 10


def test_the_count_never_reads_a_result_column(db, monkeypatch):
    """The owner's boundary: opportunity coverage without outcomes. The query names no result or price column."""
    seen = []
    real = db.read

    class Spy:
        def __init__(self, cm):
            self.cm = cm

        def __enter__(self):
            conn = self.cm.__enter__()
            conn.set_trace_callback(seen.append)
            return conn

        def __exit__(self, *a):
            return self.cm.__exit__(*a)
    monkeypatch.setattr(db, "read", lambda: Spy(real()))
    alert(db, "AAA", "settled", "stop", est_entry=1.0, net=-0.2, gross=-0.2)
    cov.line(db, D)
    sql = " ".join(seen).lower()
    assert "fade_trades" in sql
    for word in ("net", "gross", "wh_net", "rule_net", "dec_net", "est_exit", "cover", "est_entry", "usd"):
        assert f" {word}" not in sql.replace(",", " ") and f"{word}," not in sql


def test_a_print_skip_whose_official_entry_price_is_outside_the_band_is_the_price_gate_not_a_missed_entry(db):
    """2026-12-10 (FAMI 12-09 at $0.65, DCX 11-27 at $0.89): the would-have replay prices every alert as if no gate had
    stopped it, the price band included. The registered rule does not enter under $1 or above $50 on any tape, so
    such a skip is not eligibility the feed cost us. The band's own limits are inside it."""
    alert(db, "FAMI", "skipped", fade.NO_PRINT_REASON, wh_entry=0.65)
    alert(db, "DCX", "skipped", fade.SUBSTITUTE_REASON, entry_official=TRADED, wh_entry=0.89)
    alert(db, "HIGH", "skipped", fade.NO_PRINT_REASON, wh_entry=50.01)
    alert(db, "GMM", "skipped", fade.SUBSTITUTE_REASON, entry_official=TRADED, wh_entry=1.13)
    alert(db, "LOW", "skipped", fade.NO_PRINT_REASON, wh_entry=fade.PRICE_MIN)
    alert(db, "TOP", "skipped", fade.NO_PRINT_REASON, wh_entry=fade.PRICE_MAX)
    k = cov.counts(db, D)
    assert dict(k["gates"]) == {"price": 3} and k["gated"] == 3
    assert dict(k["skips"]) == {cov.FEED_MINUTE: 1, cov.FEED_LATER: 2} and k["entry_step"] == 3
    assert k["in_hours"] == k["gated"] + k["entry_step"] == 6
    line = cov.line(db, D)
    assert "a gate stopped 3 (price 3)" in line
    assert "eligibility missed (the registered replay entered, our feed had no print) 3" in line


def test_a_stock_with_a_gate_refusal_and_an_off_band_print_skip_is_one_gated_stock_day(db):
    alert(db, "BOTH", "filtered", fade.REPEAT_REASON)
    alert(db, "BOTH", "skipped", fade.NO_PRINT_REASON, wh_entry=0.65)
    k = cov.counts(db, D)
    assert k["stock_days"] == 1 and k["gated"] == 1 and k["entry_step"] == 0


def test_the_classifier_reads_the_band_flag_only_for_a_print_skip():
    assert cov.classify({"status": "skipped", "reason": fade.NO_PRINT_REASON, "off_band": 1, "replayed": 1}) == (3, "price")
    assert cov.classify({"status": "skipped", "reason": fade.NO_PRINT_REASON, "off_band": 0, "replayed": 1}) == (
        2, cov.FEED_LATER)
    assert cov.classify({"status": "skipped", "reason": "alert received late", "off_band": 1}) == (2, "alert received late")
    assert cov.classify({"status": "filtered", "reason": fade.NEWS_REASON, "off_band": 1}) == (3, "news")
