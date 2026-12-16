"""Amendment F8 (prereg_fade_repeat_days_2026-11-12): no short on a stock the channel alerted 1-7 days earlier."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from sgt.fast import fade, long_shadow
from sgt.ops import approvals as ap
from sgt.ops.store import OpsStore

ET = ZoneInfo("America/New_York")


def at(day: str) -> datetime:
    return datetime.fromisoformat(f"{day}T10:00:00").replace(tzinfo=ET).astimezone(timezone.utc)


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def row(db, sym, session, status, reason=None):
    with db.tx() as c:
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason, "
                  "created_at) VALUES (?,?,?,?,?,?,?,?,?)", (sym, session, "volume_spike", at(session).isoformat(), "-1",
                                                           hash((sym, session, status)) % 10**6, status, reason, "x"))


def alert(sym, day, mid=1):
    return fade.LiveAlert(sym, "volume_spike", at(day) - timedelta(seconds=10), "-1", mid, None)


def status_of(db, sym, session):
    with db.tx() as c:
        return c.execute("SELECT status, reason FROM fade_trades WHERE symbol=? AND session=? ORDER BY id DESC",
                         (sym, session)).fetchone()


def test_a_stock_alerted_yesterday_is_not_shorted_and_says_why(db):
    row(db, "RETO", "2026-11-11", "settled")
    ap.arm(db, at("2026-11-12"))
    assert fade.on_alert(db, alert("RETO", "2026-11-12"), now=at("2026-11-12")) == "filtered: repeat"
    assert tuple(status_of(db, "RETO", "2026-11-12")) == ("filtered", fade.REPEAT_REASON)


@pytest.mark.parametrize("prior,status,reason,repeat", [
    ("2026-11-05", "settled", None, True),                                # 7 days back: inside the window
    ("2026-11-04", "settled", None, False),                               # 8 days back: outside
    ("2026-11-11", "filtered", fade.NEWS_REASON, True),                   # a news alert was still an event
    ("2026-11-11", "filtered", fade.BETA_REASON, True),
    ("2026-11-11", "filtered", fade.REPEAT_REASON, True),                 # chains: a runner keeps being skipped
    ("2026-11-11", "skipped", "alert received late", True),
    ("2026-11-11", "skipped", fade.NO_PRINT_REASON, False),               # no entry bar: not a tested event
    ("2026-11-11", "skipped", "no quote within 5 min", False),            # the pre-11-09 wording of the same
    ("2026-11-11", "skipped", "session closed before entry", False),      # entry bar past the window
    ("2026-11-11", "skipped", "not approved in time", True),              # a real alert we chose not to trade
    ("2026-11-11", "void", "not a research event", False),
    ("2026-11-11", "filtered", "price 0.5000 outside $1-50", False),
    ("2026-11-11", "filtered", "outside 09:30-15:44", False),
])
def test_what_counts_as_a_prior_event(db, prior, status, reason, repeat):
    row(db, "RUNR", prior, status, reason)
    assert (fade.prior_alert(db, "RUNR", date(2026, 11, 12)) == prior) is repeat


def test_same_day_and_other_symbols_never_count(db):
    row(db, "AAA", "2026-11-12", "settled")
    row(db, "BBB", "2026-11-11", "settled")
    assert fade.prior_alert(db, "AAA", date(2026, 11, 12)) is None
    ap.arm(db, at("2026-11-12"))
    assert fade.on_alert(db, alert("CCC", "2026-11-12"), now=at("2026-11-12")).startswith("pending")


def test_the_long_book_still_trades_an_alert_the_short_skipped_as_a_repeat(db):
    row(db, "RETO", "2026-11-12", "filtered", fade.REPEAT_REASON)
    with db.tx() as c:
        n = c.execute("SELECT COUNT(*) FROM fade_trades f WHERE " + long_shadow.QUALIFY, long_shadow.QUALIFY_ARGS
                      ).fetchone()[0]
    assert n == 1


# --- repeat-v2 (2026-12-16): a prior alert our feed showed no print for, on the official record ----------------------
# The research counts every alert with an official entry bar priced $1-50 (docs/findings/
# f8_prior_event_correction_2026-12-16.md). Settlement writes that bar's open on the skipped row (``wh_entry``).
def scored(db, sym, session, reason, wh_entry=None, wh_note=None, status="skipped"):
    row(db, sym, session, status, reason)
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET wh_entry=?, wh_net=?, wh_note=? WHERE symbol=? AND session=?",
                  (wh_entry, None if wh_entry is None else -0.01, wh_note, sym, session))


@pytest.mark.parametrize("reason", fade.NOT_EVENT_SKIPS)
@pytest.mark.parametrize("wh_entry,wh_note,repeat", [
    (1.44, None, True),                                   # the official bars show the tested entry bar, in the band
    (1.0, None, True), (50.0, None, True),                # the band's ends are inside, as in the research
    (0.99, None, False), (50.01, None, False),            # an official entry bar outside $1-50: not a tested event
    (None, "no regular-hours trade within 5 minutes of the alert", False),   # the official record agrees with our feed
    (None, "no official bars", False),                    # no official record: as before
    (None, None, False),                                  # settlement has not scored it yet: as before
])
def test_a_no_print_skip_is_a_prior_event_once_the_official_bars_show_its_entry_bar(db, reason, wh_entry, wh_note, repeat):
    scored(db, "RUNR", "2026-11-11", reason, wh_entry, wh_note)
    assert (fade.prior_alert(db, "RUNR", date(2026, 11, 12)) == "2026-11-11") is repeat


def test_the_next_day_short_is_refused_as_a_repeat_and_the_decision_names_the_rule(db):
    scored(db, "NWGL", "2026-11-11", fade.NO_PRINT_REASON, wh_entry=3.50)
    ap.arm(db, at("2026-11-12"))
    assert fade.on_alert(db, alert("NWGL", "2026-11-12"), now=at("2026-11-12")) == "filtered: repeat"
    assert tuple(status_of(db, "NWGL", "2026-11-12")) == ("filtered", fade.REPEAT_REASON)
    with db.read() as c:
        cfg = c.execute("SELECT config FROM decisions WHERE symbol='NWGL' ORDER BY id DESC").fetchone()[0]
    assert "repeat-v2" in cfg and "repeat-v2" in fade.RULE_VERSION


def test_the_official_record_changes_nothing_else(db):
    # an official entry bar does not turn a price or window refusal into an event, and never reaches outside the window
    scored(db, "PRC", "2026-11-11", "price 0.5000 outside $1-50", wh_entry=1.20, status="filtered")
    scored(db, "WIN", "2026-11-11", "outside 09:30-15:44", wh_entry=2.00, status="filtered")
    scored(db, "OLD", "2026-11-04", fade.NO_PRINT_REASON, wh_entry=2.00)            # 8 days back
    scored(db, "DAY", "2026-11-12", fade.NO_PRINT_REASON, wh_entry=2.00)            # the same day is never a prior day
    scored(db, "OTH", "2026-11-11", fade.NO_PRINT_REASON, wh_entry=2.00)
    for sym in ("PRC", "WIN", "OLD", "DAY", "XYZ"):
        assert fade.prior_alert(db, sym, date(2026, 11, 12)) is None, sym
    assert fade.prior_alert(db, "OTH", date(2026, 11, 12)) == "2026-11-11"


def test_a_no_print_skip_without_an_official_bar_still_lets_the_stock_trade(db):
    scored(db, "HALT", "2026-11-11", fade.NO_PRINT_REASON, wh_note="no regular-hours trade within 5 minutes of the alert")
    ap.arm(db, at("2026-11-12"))
    assert fade.on_alert(db, alert("HALT", "2026-11-12"), now=at("2026-11-12")).startswith("pending")
