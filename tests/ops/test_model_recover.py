"""Next-open recovery of the daily model books (scripts/sms_control.py cmd_model_recover; owner 2026-12-02, proposal B
in docs/findings/model_book_recovery_proposal_2026-12-02.md): a book that came out of a session holding calls no
applied live decision backs has what is not renewed closed at the next official open. The book's current state
decides; nothing renewed is closed; nothing is written twice, outside 09:15 to 09:28 ET, or on unreconciled state."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from sgt.ops import book, digest, model_books as mb
from sgt.ops.store import OpsStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sms_control as sc  # noqa: E402

PREV, D = date(2026, 12, 2), date(2026, 12, 3)          # two full sessions


class FakeSms:
    def __init__(self):
        self.sent: list[str] = []

    def send(self, text):
        self.sent.append(text)

    def close(self):
        pass


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return OpsStore(tmp_path / "ops.db")


@pytest.fixture()
def sms(monkeypatch):
    s = FakeSms()
    monkeypatch.setattr(sc, "Sms", lambda: s)
    return s


def at(h, m, s=0, d=D):
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=sc.ET)


def decide(folder, positions, d=PREV):
    p = Path("reports") / folder
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{d}.json").write_text(json.dumps({"date": d.isoformat(), "mode": "realtime",
                                             "written_at": at(15, 50, 20, d).isoformat(),
                                             "positions": {s: {"position": v} for s, v in positions.items()}}))


def holds(db, strategy, holdings, session=PREV, nav=100_000.0):
    with db.tx() as c:
        c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                  (strategy, session.isoformat(), nav, 0.0, json.dumps(holdings)))
        # the book's own history: book.settle marks only books that have orders
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, fill_price, "
                  "created_at) VALUES (?,?,?,?,?,?,?,?)", (strategy, "_", 0.0, "2026-11-02", "auto", "void", None, "x"))


def orders(db):
    with db.tx() as c:
        return [(r["strategy"], r["symbol"], r["target"], r["fill_session"], r["fill_at"], r["source"])
                for r in c.execute("SELECT * FROM book_orders WHERE status!='void' ORDER BY id")]


def prices(table):
    frame = pd.DataFrame(table, index=[PREV, D])

    def fn(symbols, start, end):
        return frame[[s for s in symbols if s in frame]].loc[(frame.index >= start) & (frame.index <= end)]
    return fn


def test_no_decision_closes_the_whole_book_at_the_open_once_and_keeps_its_own_record(db, sms, capsys):
    """2026-12-01 as it would run now: the 15-name book has no live decision for the session and still holds four
    calls. At 09:20 all four are scheduled out at the open; 09:24 and a restart write nothing more; one text."""
    holds(db, "megacap_ext", {"AMD": 0.09, "JPM": 0.25, "LLY": 0.25, "WMT": -0.25}, nav=98_000.0)
    holds(db, "megacap_overlay", {"AAPL": 0.1667})                    # the yardstick book is never touched
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 0
    assert orders(db) == [("megacap_ext", s, 0.0, str(D), "open", "recovery") for s in ("AMD", "JPM", "LLY", "WMT")]
    rec = mb.recovery(db, "megacap_ext", D)
    assert rec["state"] == mb.ORDERED and rec["why"] == "no live decision 12-02" and rec["kept"] == {}
    assert rec["carried_long_usd"] == pytest.approx(57_820.0) and rec["carried_short_usd"] == pytest.approx(24_500.0)
    assert "not a broker fill" in rec["assumption"] and "listing exchange's opening-auction print" in rec["assumption"]
    assert len(sms.sent) == 1 and sms.sent[0].startswith("[SGT] MODEL BOOK RECOVERY (paper). megacap_ext: closing")
    assert "$57,820 long, $24,500 short" in sms.sent[0] and "not an observed execution" in sms.sent[0]
    for when in (at(9, 24), at(9, 27, 59), at(10, 0), at(15, 52), at(16, 30)):          # retry, restarts
        assert sc.cmd_model_recover(db, now=when) == 0
    assert len(orders(db)) == 4 and len(sms.sent) == 1
    assert "already handled (ordered)" in capsys.readouterr().out
    # the evening mark: each name earns previous close -> open, the prints and the dollars are reported apart
    px = prices({"AMD": [100, 90], "JPM": [100, 90], "LLY": [100, 90], "WMT": [100, 90], "AAPL": [10, 10]})
    fills, problems = book.settle(db, px, D, opens=lambda symbols, session: {
        "AMD": 101.0, "JPM": 102.0, "LLY": 100.0, "WMT": 104.0} if session == D else {})
    assert problems == [] and {f["at"] for f in fills} == {"open"} and len(fills) == 4
    made = 98_000 * (0.09 * 0.01 + 0.25 * 0.02 + 0.25 * 0.0 - 0.25 * 0.04)
    (line,) = mb.recovery_lines(db, D)
    assert line.startswith("megacap_ext recovery: AMD, JPM, LLY, WMT (held after the 12-02 close with no live "
                           "decision 12-02) closed at the 12-03 open at AMD 101.00, JPM 102.00, LLY 100.00, WMT 104.00")
    assert f"which made ${made:+,.2f} before cost (not a model call)" in line and "Assumption: paper fill" in line
    assert digest.recovery_notes(db, D) == [line]
    assert mb.carried(db, "megacap_ext", D) == "no live decision 12-02; AMD, JPM, LLY, WMT closed at the 12-03 open"
    assert book.holdings(db, "megacap_ext")[0] == {} and mb.recovery(db, "megacap_overlay", D) is None


def test_a_valid_decision_that_was_not_applied_closes_only_what_it_does_not_renew(db, sms):
    """The decision is a valid signal: AMD (renewed) stays at the size held; JPM was called flat and TSLA the other
    way, so both go at the open; NVDA is a new call and is NOT opened at the open. Same rule for the long-call book."""
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": 0, "TSLA": 1, "NVDA": -1})
    decide("megacap_forward/decisions", {"MSFT": 1, "AAPL": -1})
    holds(db, "megacap_ext", {"AMD": 0.13, "JPM": 0.25, "TSLA": -0.2})
    holds(db, "megacap_long", {"AMD": 0.05, "JPM": 0.05, "AAPL": 0.05})
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 0
    assert orders(db) == [("megacap_ext", "JPM", 0.0, str(D), "open", "recovery"),
                          ("megacap_ext", "TSLA", 0.0, str(D), "open", "recovery"),
                          ("megacap_long", "AAPL", 0.0, str(D), "open", "recovery"),      # called short: not a long call
                          ("megacap_long", "JPM", 0.0, str(D), "open", "recovery")]
    ext, lng = mb.recovery(db, "megacap_ext", D), mb.recovery(db, "megacap_long", D)
    assert ext["kept"] == {"AMD": 0.13} and ext["not_opened"] == ["NVDA"] and "was not applied" in ext["why"]
    assert lng["kept"] == {"AMD": 0.05} and lng["not_opened"] == ["MSFT", "TSLA"]        # long calls only
    assert book.projected(db, "megacap_ext") == {"AMD": 0.13}                            # what 15:50 will start from
    assert len(sms.sent) == 1 and "kept (renewed): AMD" in sms.sent[0] and "not opened: NVDA" in sms.sent[0]


def test_what_the_live_slot_already_closed_is_not_closed_again_and_renewed_calls_stay(db, sms, capsys):
    """The 15:50 step failed, its last resort closed the unrenewed names at that close, the book now holds only what
    the valid decision renews. The session still reads "not applied"; recovery finds nothing to close."""
    decide("megacap_ext/decisions", {"AMD": 1, "NVDA": 1})
    holds(db, "megacap_ext", {"AMD": 0.13})
    assert mb.unbacked(db, "megacap_ext", PREV).startswith("the 12-02 decision was valid but was not applied")
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 0
    assert orders(db) == [] and sms.sent == []
    rec = mb.recovery(db, "megacap_ext", D)
    assert rec["state"] == mb.NOTHING and "kept (renewed): AMD" in rec["detail"] and "not opened: NVDA" in rec["detail"]
    assert "nothing to close" in capsys.readouterr().out
    assert mb.recovery_lines(db, D)[0].startswith("megacap_ext recovery at the 12-03 open: nothing to close")


@pytest.mark.parametrize("when,writes,rc", [(at(9, 14, 59), False, 0), (at(9, 15), True, 0), (at(9, 27, 59), True, 0),
                                            (at(9, 28), False, 1), (at(11, 0), False, 1), (at(15, 51), False, 1),
                                            (at(18, 0), False, 1)])
def test_an_order_is_written_only_between_0915_and_0928(db, sms, when, writes, rc):
    """Before the window: nothing yet. From 09:28: the opening print was not available to an order, so nothing is
    written, the book is named as NOT recovered once (text, failed job); a later run that day does not repeat it.
    A first run after the closing run has started records the same thing, and says that run governs now."""
    holds(db, "megacap_ext", {"AMD": 0.1})
    assert sc.cmd_model_recover(db, now=when) == rc
    assert bool(orders(db)) is writes
    if rc:
        rec = mb.recovery(db, "megacap_ext", D)
        assert rec["state"] == mb.BLOCKED and "nothing written" in rec["detail"] and "NOT recovered" in sms.sent[0]
        assert ("closing run governs" in rec["detail"]) is (when.hour >= 15)
        assert sc.cmd_model_recover(db, now=when.replace(minute=59)) == 0 and len(sms.sent) == 1
        assert mb.recovery_lines(db, D)[0].startswith("megacap_ext recovery at the 12-03 open: blocked")
        assert any(": blocked" in x for x in digest.recovery_notes(db, D))


def test_a_book_not_marked_through_the_last_session_is_not_touched(db, sms):
    holds(db, "megacap_ext", {"AMD": 0.1}, session=date(2026, 12, 1))
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 1 and orders(db) == []
    assert "marked through 2026-12-01, not through 2026-12-02" in mb.recovery(db, "megacap_ext", D)["detail"]
    assert len(sms.sent) == 1 and "NOT recovered" in sms.sent[0]
    assert sc.cmd_model_recover(db, now=at(9, 24)) == 1 and len(sms.sent) == 1          # still failing, one text


def test_switched_off_or_backed_or_closed_market_writes_nothing(db, sms, capsys):
    decide("megacap_forward/decisions", {"MSFT": 1})
    holds(db, "megacap", {"MSFT": 0.25})
    db.set_flag(f"done:megacap:{PREV}", "1")
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 0 and "every model book's holdings are backed" in capsys.readouterr().out
    holds(db, "megacap_ext", {"AMD": 0.1})
    assert sc.cmd_model_recover(db, now=at(9, 20, d=date(2026, 12, 5))) == 0             # a Saturday
    db.set_flag(mb.RECOVERY_OFF, "1")
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 0 and "switched off" in capsys.readouterr().out
    assert orders(db) == [] and sms.sent == [] and mb.recovery(db, "megacap_ext", D) is None


def test_a_recovery_text_that_does_not_go_out_fails_the_job_and_is_tried_again(db, monkeypatch):
    class Dead(FakeSms):
        def send(self, text):
            raise RuntimeError("refused")
    monkeypatch.setattr(sc, "Sms", Dead)
    holds(db, "megacap_ext", {"AMD": 0.1})
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 1 and len(orders(db)) == 1         # the exit is written all the same
    assert db.flag(f"recovery_text:{D}") is None
    ok = FakeSms()
    monkeypatch.setattr(sc, "Sms", lambda: ok)
    assert sc.cmd_model_recover(db, now=at(9, 24)) == 0 and len(orders(db)) == 1         # no second order, the text goes
    assert len(ok.sent) == 1 and "megacap_ext: closing AMD long 10% at today's open" in ok.sent[0]
    assert sc.cmd_model_recover(db, now=at(9, 26)) == 0 and len(ok.sent) == 1


# --- the price a recovery exit fills at: the listing exchange's opening-auction print ---------------------------------

class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx
            raise httpx.HTTPError(f"HTTP {self.status_code}")


# the vendor's auction records of 2026-12-02 as read on the runner that evening (opening side, shortened)
AUCTIONS = {"auctions": {
    "LLY": [{"d": "2026-12-02", "o": [{"t": "2026-12-02T14:30:00.973Z", "x": "P", "p": 1392, "s": 3, "c": "Q"},
                                      {"t": "2026-12-02T14:30:00.974Z", "x": "T", "p": 1389.78, "s": 1, "c": "Q"},
                                      {"t": "2026-12-02T14:32:36.492Z", "x": "N", "p": 1399, "s": 33183, "c": "O"},
                                      {"t": "2026-12-02T14:32:36.492Z", "x": "N", "p": 1399, "s": 33183, "c": "Q"}]}],
    "AMD": [{"d": "2026-12-02", "o": [{"t": "2026-12-02T14:30:00.040Z", "x": "P", "p": 453.9, "s": 1, "c": "Q"},
                                      {"t": "2026-12-02T14:30:01.325Z", "x": "Q", "p": 453.64, "s": 130416, "c": "O"}]}],
    "JPM": [{"d": "2026-12-01", "o": [{"t": "2026-12-01T14:30:01.341Z", "x": "N", "p": 325.33, "s": 105571, "c": "Q"}]}],
    "WMT": [{"d": "2026-12-02", "o": [{"t": "2026-12-02T14:30:00.019Z", "x": "P", "p": 127.63, "s": 1, "c": "Q"}]}],
    "XXX": [{"d": "2026-12-02", "o": [{"t": "2026-12-02T14:30:00.019Z", "x": "Q", "p": "abc", "s": 1, "c": "Q"}]}],
}, "next_page_token": None}
LISTED = {"LLY": "NYSE", "AMD": "NASDAQ", "JPM": "NYSE", "WMT": "NASDAQ", "XXX": "NASDAQ", "OTC": "OTC"}


def test_the_opening_print_is_the_listing_exchanges_auction_and_nothing_else():
    """LLY: not the 3 shares another venue printed at 09:30:00 but its own exchange's auction at 09:32:36. AMD: its
    exchange printed only the opening trade (O): used. JPM: the record is another day's: no print. WMT: only another
    venue printed: no print. A price that is not a number, an unlisted venue, a symbol with no record: no print."""
    got = sc.opening_prints(["LLY", "AMD", "JPM", "WMT", "XXX", "OTC", "NONE"], PREV,
                            get=lambda url, params: Resp(AUCTIONS),
                            asset=lambda s: Resp({"exchange": LISTED.get(s)}, 200 if s in LISTED else 404))
    assert got == {"LLY": {"price": 1399.0, "at": "2026-12-02T14:32:36.492Z", "size": 33183, "exchange": "N",
                           "condition": "Q"},
                   "AMD": {"price": 453.64, "at": "2026-12-02T14:30:01.325Z", "size": 130416, "exchange": "Q",
                           "condition": "O"}}


def test_the_fill_price_is_on_the_closes_basis_and_its_source_is_kept(db):
    """Settled the same night the factor is 1. Settled after a later dividend restated the series, the print is scaled
    like that session's close was. A symbol with no close on either basis gets no price. The raw print is audited."""
    prints = lambda symbols, session: {"LLY": {"price": 1399.0, "at": "t", "size": 33183, "exchange": "N",  # noqa: E731
                                               "condition": "Q"},
                                       "AMD": {"price": 453.64, "at": "t", "size": 1, "exchange": "Q", "condition": "O"},
                                       "JPM": {"price": 326.23, "at": "t", "size": 1, "exchange": "N", "condition": "Q"}}
    closes = {"all": {"LLY": 1410.55, "AMD": 457.75 * 0.99, "JPM": 325.1},
              "raw": {"LLY": 1410.55, "AMD": 457.75, "JPM": 325.1}}
    fn = sc.official_opens(db, prints=prints, bars=lambda symbols, session, adjustment: closes[adjustment])
    got = fn(["LLY", "AMD", "JPM", "NVDA"], PREV)                      # NVDA: the records hold no print for it
    assert got == {"LLY": pytest.approx(1399.0), "AMD": pytest.approx(453.64 * 0.99), "JPM": pytest.approx(326.23)}
    with db.tx() as c:
        (row,) = c.execute("SELECT detail FROM audit WHERE event='official_open'").fetchall()
    kept = json.loads(row["detail"])
    assert kept["asked"] == ["AMD", "JPM", "LLY", "NVDA"] and kept["prints"]["LLY"]["price"] == 1399.0
    assert kept["prints"]["LLY"]["size"] == 33183 and kept["prints"]["AMD"]["factor"] == pytest.approx(0.99)
    assert "NVDA" not in kept["prints"]
    del closes["all"]["JPM"]                                           # a print with no close to scale it: not a guess
    with pytest.raises(RuntimeError, match="JPM: no close"):
        fn(["JPM"], PREV)


def test_a_request_that_fails_is_never_read_as_no_print():
    import httpx

    def broken(url, params):
        return Resp({}, 500)
    with pytest.raises(httpx.HTTPError):
        sc.opening_prints(["LLY"], PREV, get=broken, asset=lambda s: Resp({"exchange": "NYSE"}))
    with pytest.raises(httpx.HTTPError):
        sc.opening_prints(["LLY"], PREV, get=lambda url, params: Resp(AUCTIONS), asset=lambda s: Resp({}, 503))


def test_the_night_report_names_a_recovery_exit_that_had_no_opening_print(db, sms):
    holds(db, "megacap_ext", {"AMD": 0.10, "NVDA": 0.10})
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 0
    px = prices({"AMD": [100, 90], "NVDA": [100, 95]})
    fills, problems = book.settle(db, px, D, opens=lambda symbols, session: {"AMD": 101.0})
    assert len(problems) == 1 and "no opening print of its listing exchange for NVDA" in problems[0]
    (line,) = mb.recovery_lines(db, D)
    assert "closed at the 12-03 open at AMD 101.00; NO opening print for NVDA: carried through the session and " \
           "closed at its close at NVDA 95.00" in line
    assert f"which made ${100_000 * (0.10 * 0.01 - 0.10 * 0.05):+,.2f} before cost" in line


# --- review 2026-12-02 -------------------------------------------------------------------------------------------------

def test_a_run_that_died_between_the_exits_and_the_record_is_completed_not_misrecorded(db, sms):
    """09:20 wrote the exits and died before its record (a lock timeout, a restart). 09:24 must not read the book,
    now flat on paper, as "nothing to close": it completes the record from the exits in the book, writes no second
    order, and sends the one text."""
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": 0})
    holds(db, "megacap_ext", {"AMD": 0.13, "JPM": 0.25, "WMT": -0.2}, nav=98_000.0)
    book.schedule_open_exits(db, "megacap_ext", ["JPM", "WMT"], D, "megacap_ext recovery")     # ... and then it died
    assert mb.recovery(db, "megacap_ext", D) is None
    assert sc.cmd_model_recover(db, now=at(9, 24)) == 0
    rec = mb.recovery(db, "megacap_ext", D)
    assert rec["state"] == mb.ORDERED and rec["drop"] == {"JPM": 0.25, "WMT": -0.2} and rec["kept"] == {"AMD": 0.13}
    assert rec["carried_long_usd"] == pytest.approx(24_500.0) and rec["carried_short_usd"] == pytest.approx(19_600.0)
    assert len(orders(db)) == 2 and len(sms.sent) == 1 and "closing JPM long 25%, WMT short 20%" in sms.sent[0]
    assert sc.cmd_model_recover(db, now=at(11, 0)) == 0 and len(sms.sent) == 1                 # also after the window


def test_a_record_completed_only_after_the_evening_mark_still_says_what_was_closed(db, sms):
    """The same death, and no run again until after that night's mark (the exits are filled, the day's own orders are
    in the book, its value has moved). The record is rebuilt from what the book held after the previous close."""
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": 0})
    holds(db, "megacap_ext", {"AMD": 0.13, "JPM": 0.25, "WMT": -0.2}, nav=98_000.0)
    book.schedule_open_exits(db, "megacap_ext", ["JPM", "WMT"], D, "megacap_ext recovery")
    book.propose(db, lambda t: None, strategy="megacap_ext", targets={"AMD": 0.13, "NVDA": 0.1}, fill_session=D,
                 deadline=at(15, 55), label="megacap 15 12-03", now=at(15, 50), auto_all=True)
    px = prices({"AMD": [100, 110], "JPM": [100, 90], "WMT": [100, 90], "NVDA": [50, 50]})
    fills, problems = book.settle(db, px, D, opens=lambda symbols, session: {"JPM": 101.0, "WMT": 99.0})
    assert problems == [] and book.holdings(db, "megacap_ext")[0] == {"AMD": 0.13, "NVDA": 0.1}
    assert sc.cmd_model_recover(db, now=at(20, 0)) == 0
    rec = mb.recovery(db, "megacap_ext", D)
    assert rec["state"] == mb.ORDERED and rec["drop"] == {"JPM": 0.25, "WMT": -0.2} and rec["kept"] == {"AMD": 0.13}
    assert rec["carried_long_usd"] == pytest.approx(24_500.0) and rec["nav"] == 98_000.0
    assert len(orders(db)) == 3 and len(sms.sent) == 1                  # two exits, NVDA's entry: nothing new
    assert "closing JPM long 25%, WMT short 20%" in sms.sent[0] and "NVDA" not in sms.sent[0]
    (line,) = mb.recovery_lines(db, D)
    assert "closed at the 12-03 open at JPM 101.00, WMT 99.00" in line and "kept (renewed by the decision): AMD" in line


def test_a_record_completed_after_the_closing_run_and_before_the_mark_names_only_what_was_held(db, sms):
    """Second review 2026-12-02: a restart at 15:55. Today's decision has re-entered JPM and opened NVDA at the close;
    neither is something the recovery closed "at today's open" beyond the two exits it wrote."""
    holds(db, "megacap_ext", {"AMD": 0.10, "JPM": 0.25})
    book.schedule_open_exits(db, "megacap_ext", ["AMD", "JPM"], D, "megacap_ext recovery")
    book.propose(db, lambda t: None, strategy="megacap_ext", targets={"AMD": 0.15, "NVDA": 0.2}, fill_session=D,
                 deadline=at(15, 55), label="megacap 15 12-03", now=at(15, 50), auto_all=True)
    assert sc.cmd_model_recover(db, now=at(15, 55)) == 0
    rec = mb.recovery(db, "megacap_ext", D)
    assert rec["state"] == mb.ORDERED and rec["drop"] == {"AMD": 0.10, "JPM": 0.25} and rec["kept"] == {}
    assert rec["carried_long_usd"] == pytest.approx(35_000.0)


def test_exits_that_had_no_opening_print_still_count_as_written_when_the_record_is_completed_late(db, sms):
    """The night's mark turned both exits into close fills (no print). A later run must not call the book "NOT
    recovered, nothing written": the exits were written, and the report says where they filled."""
    holds(db, "megacap_ext", {"AMD": 0.10})
    book.schedule_open_exits(db, "megacap_ext", ["AMD"], D, "megacap_ext recovery")
    fills, problems = book.settle(db, prices({"AMD": [100, 95]}), D, opens=lambda symbols, session: {})
    assert len(problems) == 1 and "no opening print" in problems[0]
    assert sc.cmd_model_recover(db, now=at(20, 0)) == 0
    rec = mb.recovery(db, "megacap_ext", D)
    assert rec["state"] == mb.ORDERED and rec["drop"] == {"AMD": 0.10} and "NOT recovered" not in sms.sent[0]
    assert "NO opening print for AMD: carried through the session and closed at its close at AMD 95.00" in \
        mb.recovery_lines(db, D)[0]


def test_a_plan_that_cannot_be_built_fails_the_job_and_the_other_books_go_on(db, sms, monkeypatch, capsys):
    holds(db, "megacap_ext", {"AMD": 0.1})
    holds(db, "megacap_long", {"JPM": 0.05})
    real = mb.recovery_plan

    def flaky(db_, strategy, today, *a):
        if strategy == "megacap_ext":
            raise RuntimeError("database is locked")
        return real(db_, strategy, today, *a)
    monkeypatch.setattr(mb, "recovery_plan", flaky)
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 1
    assert orders(db) == [("megacap_long", "JPM", 0.0, str(D), "open", "recovery")]
    assert "megacap_ext: the plan could not be built (RuntimeError)" in capsys.readouterr().out


def test_the_cutoff_is_judged_at_the_write_not_at_the_start_of_a_slow_run(db, sms, monkeypatch):
    holds(db, "megacap_ext", {"AMD": 0.1})
    real = sc.datetime

    class Slow(real):
        @classmethod
        def now(cls, tz=None):
            return at(9, 28, 3) if cls.calls.append(1) or len(cls.calls) > 1 else at(9, 27, 58)
    Slow.calls = []
    monkeypatch.setattr(sc, "datetime", Slow)
    assert sc.cmd_model_recover(db) == 1 and orders(db) == []                  # started 09:27:58, write due 09:28:03
    assert "had passed at 09:28:03" in mb.recovery(db, "megacap_ext", D)["detail"]


def test_one_books_failure_does_not_skip_the_others(db, sms, monkeypatch, capsys):
    holds(db, "megacap_ext", {"AMD": 0.1})
    holds(db, "megacap_long", {"JPM": 0.05})
    real = book.schedule_open_exits

    def flaky(db_, strategy, *a, **k):
        if strategy == "megacap_ext":
            raise RuntimeError("database is locked")
        return real(db_, strategy, *a, **k)
    monkeypatch.setattr(book, "schedule_open_exits", flaky)
    assert sc.cmd_model_recover(db, now=at(9, 20)) == 1
    assert orders(db) == [("megacap_long", "JPM", 0.0, str(D), "open", "recovery")]
    assert "megacap_ext: recovery step FAILED (RuntimeError)" in sms.sent[0] and "megacap_long: closing JPM" in sms.sent[0]
    monkeypatch.setattr(book, "schedule_open_exits", real)
    assert sc.cmd_model_recover(db, now=at(9, 24)) == 0 and len(orders(db)) == 2             # the retry does the rest


def test_more_auction_pages_than_a_session_can_need_is_a_failed_read():
    with pytest.raises(RuntimeError, match="did not end within"):
        sc.opening_prints(["LLY"], PREV, get=lambda url, params: Resp({"auctions": {}, "next_page_token": "x"}),
                          asset=lambda s: Resp({"exchange": "NYSE"}))
