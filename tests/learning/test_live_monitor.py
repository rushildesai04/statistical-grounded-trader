from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from sgt.learning import live_monitor as lm
from sgt.ops import journal
from sgt.ops.store import OpsStore


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def add_fades(db, nets, session="2026-11-10"):
    with db.tx() as c:
        for i, n in enumerate(nets):
            c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, "
                      "net, created_at) VALUES (?,?,?,?,?,?,?,?,?)", (f"S{i}", session, "new_high", "x", "c", i,
                                                                    "settled", n, "x"))


def test_quiet_when_live_matches_the_test(db):
    add_fades(db, [0.05, -0.20, 0.08, 0.03, 0.06, -0.04, 0.07, 0.02] * 4)
    r = lm.check_trade_book(db, lm.BOOKS[0])
    assert r["n"] == 32 and r["alarms"] == [] and r["mean"] > 0
    line = lm.lines([r])[0]
    assert line.startswith("alert fade (no-news): 32 live trades") and "tested +1.70%" in line


def test_drift_alarm_on_a_sustained_shortfall_and_texts_once(db):
    add_fades(db, [-0.20, -0.08, -0.12, 0.01, -0.20, -0.15] * 6)
    res = lm.check_all(db)
    assert res[0]["alarms"] and lm.lines(res)[0].startswith("! DRIFT alert fade (no-news)")
    first = lm.new_alarms(db, res, date(2026, 11, 20))
    assert len(first) == 1 and lm.new_alarms(db, res, date(2026, 11, 21)) == []


def test_pre_f6_trades_are_not_judged_against_the_no_news_rule(db):
    add_fades(db, [-0.20] * 30, session="2026-11-06")
    assert lm.check_trade_book(db, lm.BOOKS[0])["n"] == 0


def test_model_book_stop_rule(db):
    with db.tx() as c:
        for i, nav in enumerate([100_000, 98_000, 94_000]):
            c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                      ("megacap", f"2026-11-1{i}", nav, 0.0, "{}"))
    r = lm.check_model_book(db, "megacap")
    assert r["cum"] == pytest.approx(-0.06) and r["alarms"] and "stop" in r["alarms"][0]
    assert lm.check_model_book(db, "megacap_ext")["n"] == 0


def test_ai_test_queue_counts_until_reviewed(db):
    from datetime import datetime, timezone
    now = datetime(2026, 11, 10, tzinfo=timezone.utc)
    journal.add_insight(db, "m", "s", {"distilled": [{"insight": "a", "proposed_test": "t"},
                                                     {"insight": "b", "proposed_test": ""}]}, now)
    assert journal.pending_tests(db) == 1
    journal.mark_reviewed(db)
    assert journal.pending_tests(db) == 0


def add_longs(db, nets, rules="A2"):
    with db.tx() as c:
        base = c.execute("SELECT COUNT(*) FROM long_trades").fetchone()[0]          # fade_id is UNIQUE
        for i, n in enumerate(nets, start=base):
            c.execute("INSERT INTO long_trades(fade_id, symbol, session, kind, status, weight, net, created_at, rules) "
                      "VALUES (?,?,?,?,?,?,?,?,?)", (i, f"L{i}", "2026-11-13", "L4a", "settled", 0.05, n, "x", rules))


def test_long_book_judged_against_its_tested_rule(db):
    """Owner 2026-11-10 option A, rules A2 since 2026-11-12: the live paper long book is compared with what the test
    said for the adopted rule (-2.09%/trade); trades opened before A2 are not judged against it."""
    book = [b for b in lm.BOOKS if b.name == "long book (paper)"][0]
    assert book.expectancy == pytest.approx(-0.0209)
    add_longs(db, [-0.30] * 5, rules=None)                                            # before A2: ignored
    add_longs(db, [0.04, -0.03, -0.02, -0.05, 0.05, -0.04, -0.03, -0.02] * 4)       # about the tested mean
    r = lm.check_trade_book(db, book)
    assert r["n"] == 32 and r["alarms"] == []
    # 2026-11-24: the count is of trades under the A2 rules only, and the line says so (it read "live trades" while
    # the live book had moved to the base-break rules and this sample no longer grew)
    assert lm.lines([r])[0].startswith("long book (paper): 32 trades under the earlier A2 rules (to 11-19; the base-break "
                                       "longs since are not judged here), ") and "tested -2.09%, win 14%" in lm.lines([r])[0]


def test_long_book_drift_alarm_when_far_worse(db):
    book = [b for b in lm.BOOKS if b.name == "long book (paper)"][0]
    add_longs(db, [-0.12, -0.10, -0.15, -0.09, -0.11] * 8)
    assert lm.check_trade_book(db, book)["alarms"]


# ---- 2026-11-12: a drift alarm halves the book's size for new trades (owner: learning must kick in) ------------------
def test_scale_is_one_until_an_alarm_and_fails_closed_on_a_bad_flag(db):
    assert lm.scale(db, "long book (paper)") == 1.0
    for raw in ("abc", "nan", "inf", "-0.5", "1.5", ""):
        db.set_flag(lm.SCALE_FLAG + "long book (paper)", raw)
        assert lm.scale(db, "long book (paper)") == lm.MIN_SCALE            # never raises size
    db.set_flag(lm.SCALE_FLAG + "long book (paper)", "0.5")
    assert lm.scale(db, "long book (paper)") == 0.5


def test_a_new_alarm_halves_the_book_once_and_floors_at_min_scale(db):
    from datetime import date
    res = [{"book": "long book (paper)", "n": 40, "alarms": ["CUSUM 5.20 > h=5 (first)"]}]
    msgs = lm.new_alarms(db, res, date(2026, 11, 13))
    assert lm.scale(db, "long book (paper)") == 0.5 and "cut to 50% (was 100%)" in msgs[0]
    assert lm.new_alarms(db, res, date(2026, 11, 14)) == [] and lm.scale(db, "long book (paper)") == 0.5   # same alarm
    for k in range(3):
        lm.new_alarms(db, [{"book": "long book (paper)", "n": 60, "alarms": [f"CUSUM 5.{k} > h=5 (later {k})"]}],
                      date(2026, 11, 20))
    assert lm.scale(db, "long book (paper)") == lm.MIN_SCALE                # 0.25 floor, never zero


def test_only_the_live_books_are_scaled(db):
    from datetime import date
    lm.new_alarms(db, [{"book": "scanner (experiment)", "n": 30, "alarms": ["CUSUM 6 > h=5"]}], date(2026, 11, 13))
    assert db.flag(lm.SCALE_FLAG + "scanner (experiment)") is None


def test_book_names_match_the_trading_code():
    from sgt.fast import fade, long_book
    names = {b.name for b in lm.BOOKS}
    assert fade.BOOK in names and long_book.BOOK in names and set(lm.AUTO_BOOKS) == {fade.BOOK, long_book.BOOK}


def test_guard_lines_announce_a_cut_once_then_keep_a_standing_line(db):
    """Review 2026-11-12 F-1: the cut text reached nobody; the digest now shows it, then a standing line."""
    from datetime import date
    res = [{"book": "long book (paper)", "n": 40, "alarms": ["CUSUM 5.20 > h=5 (first)"]},
           {"book": "scanner (experiment)", "n": 30, "alarms": ["CUSUM 6 > h=5"]}]
    first = lm.guard_lines(db, res, date(2026, 11, 13))
    # 2026-11-24: the texts said "ask Claude to restore": an invitation to resize on request. They state the rule.
    assert len(first) == 1 and f"cut to 50% (was 100%). {lm.RESTORE.capitalize()}." in first[0]
    assert lm.RESTORE == ("it never restores itself and no result restores it: full size returns only on the owner's "
                          "explicit word")
    assert lm.guard_lines(db, res, date(2026, 11, 14)) == [
        f"long book (paper): drift guard holds new trades at 50% of size ({lm.RESTORE})"]
    assert lm.guard_lines(db, [], date(2026, 11, 15))[0].endswith(f"({lm.RESTORE})")
    assert "claude" not in " ".join(first + lm.guard_lines(db, [], date(2026, 11, 15))).lower()
    db.set_flag(lm.SCALE_FLAG + "long book (paper)", "1")
    assert lm.guard_lines(db, [], date(2026, 11, 16)) == []


# --- forward record (owner 2026-11-12 night, option A: the guard also reads the fade's forward research record) ---
FWD = Path(__file__).resolve().parents[2] / "reports" / "alert_fade" / "forward.csv"


@pytest.fixture()
def fdb(tmp_path):
    return OpsStore(tmp_path / "ops" / "ops.db")          # forward record at tmp_path / fade_challengers / shadow.csv


def _long_calls(fdb, book_navs, ledger_net):
    """A long-calls book with these values and a one-session ledger at ``ledger_net`` (None: no ledger files)."""
    with fdb.tx() as c:
        c.execute("DELETE FROM book_nav")
        for i, nav in enumerate(book_navs):
            c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                      ("megacap_long", f"2026-11-1{6 + i}", nav, 0.0, "{}"))
    root = Path(fdb.path).parent.parent
    for sub in ("megacap_forward", "megacap_ext"):
        (root / sub).mkdir(exist_ok=True)
        f = root / sub / "marks.csv"
        f.unlink(missing_ok=True)
        if ledger_net is not None:
            f.write_text(f"date,symbol,position,ret,void,net\n2026-11-16,{sub[:3].upper()},1,{ledger_net},False,{ledger_net}\n")


def test_the_long_calls_stop_is_read_from_the_ledger_not_from_the_paper_book(fdb):
    """2026-11-24. The stop of the long calls is registered on the LEDGER ("Stop at any time if the ledger's cumulative
    net falls below -5%"); the paper book is shown and does not decide. The path that changes positions reads the
    ledger. This monitor read the book's value: on 2026-11-20 it texted "cumulative -5.4% below the pre-registered
    stop -5%" with the ledger at -4.4% and nothing stopped. Both now read the same ledger; the -5% is unchanged."""
    from sgt.megacap import longonly

    _long_calls(fdb, [100_000, 97_459, 94_578], -0.044)                 # the night of 11-20: book -5.4%, ledger -4.4%
    r = lm.check_model_book(fdb, "megacap_long")
    assert r["cum"] == pytest.approx(-0.05422) and r["ledger"] == pytest.approx(-0.044) and r["alarms"] == []
    assert lm.line(r) == ("megacap_long: 3 days, -5.4% total, drawdown -5.4%; its stop reads the ledger, not this book "
                          "value: ledger -4.4%, stop at -5%")
    assert lm.new_alarms(fdb, [r], date(2026, 11, 20)) == []            # no text names a stop that did not trip
    _long_calls(fdb, [100_000, 99_000], -0.06)                          # the ledger below -5%, the book above it
    r = lm.check_model_book(fdb, "megacap_long")
    assert longonly.ledger(Path(fdb.path).parent.parent)["stop"]        # what sms_control.cmd_megacap_long flattens on
    assert r["alarms"] == ["ledger -6.0% below the pre-registered stop -5%"] and lm.line(r).startswith("! DRIFT megacap_long")
    _long_calls(fdb, [100_000, 94_000], None)                           # no ledger: no stop is read, as in the trading path
    r = lm.check_model_book(fdb, "megacap_long")
    assert r["alarms"] == [] and r["ledger"] is None and "ledger not readable (no stop is read from it)" in lm.line(r)
    with fdb.tx() as c:                                                 # every other model book: its own value, as before
        c.execute("UPDATE book_nav SET strategy='megacap'")
    assert lm.check_model_book(fdb, "megacap")["alarms"] == ["cumulative -6.0% below the pre-registered stop -5%"]


def write_forward(db, nets, column="net_champion"):
    p = lm.forward_path(db)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"symbol,session,{column}\n" + "".join(f"S{i},2026-11-0{1 + i % 9},{x}\n" for i, x in enumerate(nets)))
    return p


def test_forward_record_path_sits_next_to_the_ops_dir(fdb, tmp_path):
    assert lm.forward_path(fdb) == (tmp_path / "fade_challengers" / "shadow.csv").resolve()


def test_no_forward_record_yet_is_silent(fdb):
    r = lm.check_forward(fdb)
    assert r["n"] == 0 and lm.line(r) is None and lm.guard_lines(fdb, [r], date(2026, 11, 13)) == []


@pytest.mark.skipif(not FWD.exists(), reason="local forward record not present")
def test_real_november_record_alarms_and_cuts_the_fade_book(fdb):
    import csv
    # 2026-11-14: frozen at the sessions the decision was made on (through 11-12). The local record grows every night;
    # one good day (11-13: 7 alerts, +9.8% each) lifted the open-ended mean above -2% and failed the deploy gate.
    nets = [float(r["net"]) for r in csv.DictReader(FWD.open()) if r["session"] <= "2026-11-12"]
    assert len(nets) >= 61
    write_forward(fdb, nets)
    r = lm.check_forward(fdb)
    assert r["alarms"] and r["alarms"][-1].startswith("win rate") and r["mean"] < -0.02
    assert lm.line(r).startswith(f"! DRIFT fade forward record (every alert): {len(nets)} alerts replayed (every-alert forward replay, not executed live trades), ")
    msgs = lm.guard_lines(fdb, [r], date(2026, 11, 13))
    assert len(msgs) == 1 and "size for new trades of alert fade (no-news) cut to 50% (was 100%)" in msgs[0]
    assert lm.scale(fdb, "alert fade (no-news)") == 0.5 and lm.scale(fdb, "long book (paper)") == 1.0
    assert lm.guard_lines(fdb, [r], date(2026, 11, 14)) == [   # same alarm: no second cut, a standing line
        f"alert fade (no-news): drift guard holds new trades at 50% of size ({lm.RESTORE})"]


def test_forward_record_matching_the_test_is_quiet(fdb):
    write_forward(fdb, [0.04, -0.03, 0.05, 0.02, -0.06, 0.03, 0.01] * 10)     # win 71%, mean +0.86%
    r = lm.check_forward(fdb)
    assert r["n"] == 70 and r["alarms"] == [] and "tested +1.12%, win 57%" in lm.line(r) and "tripped" not in lm.line(r)


def test_the_drift_line_says_which_trade_its_alarm_tripped_on(fdb):
    """2026-11-24. The digest read "105 forward trades ... win 50% ... -> win rate 0.418 vs validated 0.573, binomial
    p=0.0076": 0.418 was the win rate at the 67th alert, the last time the test tripped, and at the 105th it did not.
    The alarm's own text is the key of the "already texted" flag and must not change; the line adds when it tripped."""
    early = ([-0.05] * 13 + [0.04] * 7) * 2                    # 40 alerts, 35% winners: the win-rate test trips
    write_forward(fdb, early)
    r = lm.check_forward(fdb)
    detail = r["alarms"][-1]
    assert r["tripped_at"] == 40 and lm.line(r).endswith(f"-> {detail} [tripped at alert 40 of 40]")
    write_forward(fdb, early + [0.04] * 40)                    # 40 winners later: 68% over all 80, the test is quiet
    r = lm.check_forward(fdb)
    assert r["win"] == pytest.approx(54 / 80) and r["alarms"][-1] != "" and r["tripped_at"] < 80
    line = lm.line(r)
    assert "80 alerts replayed (every-alert forward replay, not executed live trades)" in line and "/alert" in line and "win 68%; tested +1.12%, win 57%" in line
    assert line.endswith(f"[tripped at alert {r['tripped_at']} of 80; not tripped since]")
    assert detail in r["alarms"]                               # the flag key of the first text is unchanged


@pytest.mark.parametrize("body", ["symbol,session,other\nA,2026-11-02,0.1\n", "symbol,session,net_champion\nA,x,abc\n"])
def test_unreadable_forward_record_is_shown_and_never_cuts(fdb, body):
    p = lm.forward_path(fdb)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body)
    r = lm.check_forward(fdb)
    assert r["error"].startswith("forward record unreadable") and r["alarms"] == []
    assert lm.line(r).startswith("! fade forward record (every alert): forward record unreadable")
    assert lm.guard_lines(fdb, [r], date(2026, 11, 13)) == [] and lm.scale(fdb, "alert fade (no-news)") == 1.0


def test_oversized_forward_record_is_refused(fdb, monkeypatch):
    write_forward(fdb, [0.01] * 50)
    monkeypatch.setattr(lm, "MAX_FORWARD_BYTES", 100)
    assert "unreadable (ValueError)" in lm.check_forward(fdb)["error"]


def test_check_all_includes_the_forward_record(fdb):
    write_forward(fdb, [0.01] * 5)
    assert any(r["book"] == lm.FORWARD.name and r["n"] == 5 for r in lm.check_all(fdb))
