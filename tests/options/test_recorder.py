"""Options data recorder (sgt.options.recorder): read-only, isolated, and no option price is ever kept."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from sgt.megacap import live
from sgt.options import contracts as oc
from sgt.options import recorder as rec

D, PREV = date(2026, 12, 3), date(2026, 12, 2)               # two full sessions (16:00 ET close = 21:00 UTC)
DUE = datetime(2026, 12, 3, 20, 55, 0, tzinfo=timezone.utc)
SRC = Path(rec.__file__).resolve().parent


def contract(name, strike, exp="2026-12-11", **kw):
    return {"symbol": f"{name}{exp.replace('-', '')[2:]}C{int(strike * 1000):08d}", "underlying_symbol": name,
            "root_symbol": name, "type": "call", "style": "american", "strike_price": str(strike), "expiration_date": exp,
            "size": "100", "status": "active", "tradable": True, "open_interest": "120", "open_interest_date": "2026-12-02",
            "close_price": "18.45", "close_price_date": "2026-12-02", **kw}


class Vendor:
    """A fake of the vendor's API behind httpx: records every request; never anything but GET is answered."""

    def __init__(self, now=DUE + timedelta(seconds=2)):
        self.now, self.calls, self.limit_at = now, [], None
        self.stock = {n: {"bp": 100.00, "ap": 100.04, "bs": 100, "as": 200, "t": self.stamp(1.0)} for n in rec.NAMES}
        self.pages: dict[str, list[list[dict]]] = {n: [[contract(n, k) for k in range(80, 121, 5)]] for n in rec.NAMES}
        self.option: dict[str, dict] = {}
        self.trades: dict[str, list[dict]] = {}
        self.records: dict[str, dict] = {}

    def stamp(self, age):
        return (self.now - timedelta(seconds=age)).strftime("%Y-%m-%dT%H:%M:%S.%f") + "123Z"      # nanosecond style

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path, dict(request.url.params)))
        assert request.method == "GET"
        if self.limit_at is not None and len(self.calls) > self.limit_at:
            return httpx.Response(429, json={"message": "too many requests"})
        p, q = request.url.path, request.url.params
        if p == "/v2/options/contracts":
            name = q["underlying_symbols"]
            i = int(q.get("page_token") or 0)
            pages = self.pages.get(name, [[]])
            return httpx.Response(200, json={"option_contracts": pages[i], "next_page_token": str(i + 1) if i + 1 < len(pages) else None})
        if p.startswith("/v2/options/contracts/"):
            sym = p.rsplit("/", 1)[1]
            return httpx.Response(200, json=self.records[sym]) if sym in self.records else httpx.Response(404, json={"message": "not found"})
        if p == "/v2/stocks/quotes/latest":
            return httpx.Response(200, json={"quotes": {s: self.stock[s] for s in q["symbols"].split(",") if s in self.stock}})
        if p == "/v1beta1/options/quotes/latest":
            return httpx.Response(200, json={"quotes": {s: self.option[s] for s in q["symbols"].split(",") if s in self.option}})
        if p == "/v1beta1/options/trades":
            return httpx.Response(200, json={"trades": {s: self.trades[s] for s in q["symbols"].split(",") if s in self.trades}})
        return httpx.Response(404)

    def api(self):
        http = httpx.Client(transport=httpx.MockTransport(self.handler))
        return rec.ReadOnly("https://paper.example", "https://data.example", "k", "s", sleep=lambda s: None, http=http)


def prepared(tmp_path, vendor, day=D):
    at = rec.session_close(day) - rec.PREPARE_LEAD + timedelta(seconds=3)
    return rec.prepare(vendor.api(), day, at, tmp_path)


# --- isolation and scope ------------------------------------------------------------------------------------------------

def test_the_recorded_names_are_the_21_registered_megacap_names():
    assert rec.NAMES == live.TICKERS + live.EXT_TICKERS and len(set(rec.NAMES)) == 21


def test_the_package_can_send_no_order_and_imports_no_book_ledger_or_broker():
    # 2026-12-18 (owner brief #68): the simulated options book (book.py, chain.py, tom_call.py) now lives beside the
    # recorder in sgt/options and legitimately imports sgt.core.runas and reads the Schwab link. This test is about the
    # RECORDER's isolation, so it scans the recorder's own files only (recorder.py, contracts.py). The options book has
    # its own isolation test, tests/options/test_tom_call.py::test_no_order_submit_module_imported.
    text = "\n".join((SRC / name).read_text() for name in ("recorder.py", "contracts.py"))
    code = "\n".join(ln for ln in text.splitlines() if not ln.strip().startswith(("#", '"""')))
    for verb in (".post(", ".put(", ".patch(", ".delete(", ".request(", "/orders", "/positions"):
        assert verb not in code, verb
    imports = re.findall(r"^\s*(?:from|import)\s+(sgt[\w.]*)", text, flags=re.M)
    assert set(imports) <= {"sgt.options", "sgt.config", "sgt.core.secrets", "sgt.intraday.calendar"}, imports
    assert [m for m in dir(rec.ReadOnly) if not m.startswith("_")] == ["close", "get"]


def test_an_option_quote_is_reduced_to_data_quality_measures_and_its_prices_are_gone():
    at = DUE + timedelta(seconds=2)
    q = rec.quality({"bp": 18.05, "ap": 19.31, "bs": 483, "as": 79, "bx": "H", "ax": "C", "c": "A",
                     "t": "2026-12-03T20:55:00.663856796Z"}, at)
    assert set(q) == set(rec.OPTION_FIELDS)
    assert q["width_pct"] == pytest.approx(0.0675, abs=1e-4) and q["age_s"] == pytest.approx(1.336, abs=1e-3)
    assert (q["two_sided"], q["bid_positive"], q["crossed"], q["bid_size"], q["ask_size"]) == (True, True, False, 483, 79)
    assert "18.05" not in json.dumps(q) and "19.31" not in json.dumps(q)
    assert rec.quality(None, at) == {"present": False} and rec.quality({"bp": "x"}, at) == {"present": False}
    one = rec.quality({"bp": 0, "ap": 1.2, "t": None}, at)
    assert (one["two_sided"], one["bid_positive"], one["width_pct"], one["age_s"]) == (False, False, None, None)
    for word in ("price", "bid", "ask", "mid", "last", "bp", "ap"):
        assert word not in rec.OPTION_FIELDS


def test_the_writer_refuses_an_option_price_and_never_rewrites_a_file(tmp_path):
    p = tmp_path / "x.json"
    with pytest.raises(ValueError):
        rec.write_once(p, {"rows": [{"option": {"present": True, "bid_px": 18.05}}]})
    with pytest.raises(ValueError):
        rec.write_once(p, {"exit": [{"option": {"present": True, "mid": 18.6}}]})
    for bad in ({"prints": {"SYM": {"price": 9.9}}}, {"prints": {"SYM": {"p": 9.9}}}, {"contracts": [{"close_price": 1.0}]},
                {"rows": [{"option": {"age_s": {"bid_px": 1.0}}}]}, {"rows": [{"selected": {"last": 2.0}}]},
                {"exit": [{"contract": {"ask": 3.0}}]}, {"rows": [{"option": {"width_pct": [0.1]}}]}):
        with pytest.raises(ValueError):                                   # anywhere in a record, not only under "option"
            rec.write_once(p, bad)
    assert not p.exists()
    assert rec.write_once(tmp_path / "stock.json", {"rows": [{"underlying": {"bid": 100.0, "ask": 100.04, "mid": 100.02,
                                                                             "bid_size": 100}}]}) is True   # the stock quote is kept
    assert rec.write_once(p, {"rows": [{"option": {"present": True, "width_pct": 0.07}}]}) is True
    assert rec.write_once(p, {"rows": []}) is False and json.loads(p.read_text())["rows"][0]["option"]["width_pct"] == 0.07
    assert not list(tmp_path.glob(".*.tmp"))


# --- prepare ------------------------------------------------------------------------------------------------------------

def test_prepare_reads_each_list_once_before_the_1550_job_and_keeps_no_price_from_the_records(tmp_path):
    v = Vendor()
    assert rec.prepare(v.api(), D, DUE - timedelta(minutes=30), tmp_path) == "not the prepare window"
    assert rec.prepare(v.api(), D, DUE - timedelta(minutes=1), tmp_path) == "not the prepare window" and v.calls == []
    assert prepared(tmp_path, v) == "lists read for 21 of 21 names in 21 requests"
    assert prepared(tmp_path, v) == "lists already read today" and len(v.calls) == 21
    text = (tmp_path / f"{D}.lists.json").read_text()
    assert "close_price" not in text and "18.45" not in text
    q = v.calls[0][2]
    assert (q["type"], q["expiration_date_gte"], q["expiration_date_lte"]) == ("call", "2026-12-10", "2026-12-24")


def test_a_list_longer_than_the_page_bound_is_incomplete_and_selects_nothing(tmp_path):
    v = Vendor()
    v.pages["MSFT"] = [[contract("MSFT", 90)], [contract("MSFT", 95)], [contract("MSFT", 96)], [contract("MSFT", 97)]]
    v.pages["NVDA"] = [[contract("NVDA", 90)], [contract("NVDA", 95)]]                    # two pages: read whole
    prepared(tmp_path, v)
    lists = json.loads((tmp_path / f"{D}.lists.json").read_text())["lists"]
    assert lists["MSFT"]["complete"] is False and lists["NVDA"]["complete"] is True and len(lists["NVDA"]["contracts"]) == 2
    rec.capture(v.api(), D, DUE + timedelta(seconds=2), tmp_path, clock=lambda: v.now)
    rows = {r["name"]: r for r in json.loads((tmp_path / f"{D}.capture.json").read_text())["rows"]}
    assert rows["MSFT"]["outcome"] == oc.NO_LIST and rows["MSFT"]["selected"] is None
    assert rows["NVDA"]["selected"]["strike"] == 95.0


def test_old_list_caches_are_removed_and_records_are_not(tmp_path):
    for name in ("2026-11-20.lists.json", "2026-11-20.capture.json", "2026-12-01.lists.json"):
        (tmp_path / name).write_text("{}")
    prepared(tmp_path, Vendor())
    assert sorted(p.name for p in tmp_path.glob("2026-1*")) == ["2026-11-20.capture.json", "2026-12-01.lists.json",
                                                                 f"{D}.lists.json"]


# --- capture ------------------------------------------------------------------------------------------------------------

def test_capture_makes_two_requests_selects_by_the_rule_and_keeps_no_option_price(tmp_path):
    v = Vendor()
    v.stock["WMT"] = {"bp": 126.93, "ap": 126.98, "bs": 100, "as": 400, "t": v.stamp(0.3)}
    v.pages["WMT"] = [[contract("WMT", k) for k in (115, 120, 123, 124, 125)] + [contract("WMT", 122, exp="2026-12-18")]]
    v.stock["MA"] = {"bp": 675.16, "ap": 702.77, "bs": 40, "as": 80, "t": v.stamp(3.3)}          # 4% wide: not usable
    v.stock["LLY"] = {"bp": 1408.82, "ap": 1409.66, "bs": 20, "as": 40, "t": v.stamp(10.0)}      # 10 s old: not usable
    v.pages["XOM"] = [[contract("XOM", k) for k in (98, 99)]]                                    # nothing at or under 97
    v.option["WMT261211C00123000"] = {"bp": 4.78, "ap": 5.87, "bs": 46, "as": 439, "bx": "S", "ax": "H", "c": " ", "t": v.stamp(58.6)}
    prepared(tmp_path, v)
    n0 = len(v.calls)
    out = rec.capture(v.api(), D, DUE + timedelta(seconds=2), tmp_path, clock=lambda: v.now)
    assert len(v.calls) - n0 == 2, "exactly two requests at the capture second"
    assert [c[1] for c in v.calls[n0:]] == ["/v2/stocks/quotes/latest", "/v1beta1/options/quotes/latest"]
    assert out.startswith("captured 21 names, 18 selected, 0 exit legs, ok")
    text = (tmp_path / f"{D}.capture.json").read_text()
    cap = json.loads(text)
    rows = {r["name"]: r for r in cap["rows"]}
    w = rows["WMT"]                                                                        # 97% of 126.955 = 123.15
    assert w["outcome"] == oc.SELECTED and w["selected"]["symbol"] == "WMT261211C00123000"
    assert (w["selected"]["strike"], w["selected"]["expiration"], w["selected"]["open_interest"]) == (123.0, "2026-12-11", 120)
    assert w["option"]["width_pct"] == pytest.approx(0.2047, abs=1e-4) and w["option"]["age_s"] == pytest.approx(58.6, abs=0.01)
    assert set(w["option"]) == set(rec.OPTION_FIELDS)
    assert "4.78" not in text and "5.87" not in text and '"bp"' not in text and '"ap"' not in text
    assert (rows["MA"]["outcome"], rows["MA"]["underlying"]["not_usable"]) == (oc.NO_QUOTE, "wide")
    assert (rows["LLY"]["outcome"], rows["LLY"]["underlying"]["not_usable"]) == (oc.NO_QUOTE, "stale")
    assert rows["XOM"]["outcome"] == oc.NO_STRIKE and rows["XOM"]["selected"] is None
    assert rows["MSFT"]["option"] == {"present": False}                    # selected, the vendor returned no quote
    assert cap["start_offset_s"] == 2.0 and cap["requests"] == 2 and cap["stock_feed"] == "iex" and cap["option_feed"] == "indicative"
    assert rec.capture(v.api(), D, DUE + timedelta(seconds=9), tmp_path) == "already captured today"
    assert (tmp_path / f"{D}.capture.json").read_text() == text            # written once


def test_capture_reads_the_previous_sessions_contracts_again_as_the_exit_leg_in_the_same_request(tmp_path):
    v = Vendor()
    held = {"symbol": "NVDA261209C00147000", "expiration": "2026-12-09", "strike": 147.0, "size": 100, "root": "NVDA",
            "open_interest": 9, "open_interest_date": "2026-11-30"}
    (tmp_path / f"{PREV}.capture.json").write_text(json.dumps({"rows": [{"name": "NVDA", "selected": held}, {"name": "WMT", "selected": None}]}))
    v.option[held["symbol"]] = {"bp": 8.65, "ap": 9.23, "bs": 56, "as": 828, "t": v.stamp(0.3)}
    prepared(tmp_path, v)
    n0 = len(v.calls)
    rec.capture(v.api(), D, DUE + timedelta(seconds=1), tmp_path, clock=lambda: v.now)
    assert len(v.calls) - n0 == 2 and held["symbol"] in v.calls[-1][2]["symbols"]
    cap = json.loads((tmp_path / f"{D}.capture.json").read_text())
    assert cap["previous_day"] == str(PREV) and len(cap["exit"]) == 1
    e = cap["exit"][0]
    assert e["contract"] == held and e["from_day"] == str(PREV) and e["option"]["two_sided"] is True
    assert "8.65" not in json.dumps(cap) and "9.23" not in json.dumps(cap)


def test_a_capture_that_starts_late_is_recorded_as_missed_and_one_before_its_second_does_nothing(tmp_path):
    v = Vendor()
    assert rec.capture(v.api(), D, DUE - timedelta(hours=3), tmp_path) == "before the capture second"      # 12:55 on a full day
    assert not (tmp_path / f"{D}.capture.json").exists() and v.calls == []
    assert rec.capture(v.api(), D, DUE + timedelta(seconds=50), tmp_path).startswith("missed: started 50 s")
    cap = json.loads((tmp_path / f"{D}.capture.json").read_text())
    assert cap["status"] == "missed" and cap["rows"] == [] and v.calls == []
    assert rec.capture(v.api(), date(2026, 12, 5), DUE + timedelta(days=2), tmp_path) == "not a session"


def test_on_an_early_close_the_capture_second_is_five_minutes_before_1300(tmp_path):
    half = date(2026, 11, 27)
    close = rec.session_close(half)
    assert close.astimezone(rec.ET).hour == 13
    v = Vendor(now=close - timedelta(minutes=5) + timedelta(seconds=2))
    assert prepared(tmp_path, v, day=half).startswith("lists read for 21")
    assert rec.capture(v.api(), half, v.now, tmp_path, clock=lambda: v.now).startswith("captured 21 names")
    assert json.loads((tmp_path / f"{half}.capture.json").read_text())["due"].startswith("2026-11-27T17:55:00")


def test_a_rate_refusal_ends_the_run_at_once_and_is_recorded(tmp_path):
    v = Vendor()
    prepared(tmp_path, v)
    v.limit_at = len(v.calls)                                             # the very next request is refused
    out = rec.capture(v.api(), D, DUE + timedelta(seconds=2), tmp_path, clock=lambda: v.now)
    assert "rate limited: run ended" in out and len(v.calls) == 22        # one refused request, no retry
    assert json.loads((tmp_path / f"{D}.capture.json").read_text())["status"] == "rate limited: run ended"
    v2 = Vendor()
    v2.limit_at = 5
    assert prepared(tmp_path / "b", v2) == "lists read for 5 of 21 names in 6 requests" and len(v2.calls) == 6


def test_a_run_never_sends_more_than_its_request_bound(tmp_path):
    v = Vendor()
    api = v.api()
    for _ in range(rec.MAX_REQUESTS + 15):
        api.get("data", "/v2/stocks/quotes/latest", symbols="MSFT")
    assert len(v.calls) == rec.MAX_REQUESTS and api.get("data", "/x") == (0, None)


# --- after the close ----------------------------------------------------------------------------------------------------

def test_after_the_close_contract_records_are_compared_and_prints_are_counted_not_priced(tmp_path):
    v = Vendor()
    held = {"symbol": "NVDA261209C00147000", "expiration": "2026-12-09", "strike": 147.0, "size": 100, "root": "NVDA",
            "open_interest": 9, "open_interest_date": "2026-11-30"}
    (tmp_path / f"{PREV}.capture.json").write_text(json.dumps({"rows": [{"name": "NVDA", "selected": held}]}))
    v.pages = {n: [[]] for n in rec.NAMES} | {"WMT": [[contract("WMT", 95)]], "MSFT": [[contract("MSFT", 95)]]}
    prepared(tmp_path, v)
    rec.capture(v.api(), D, DUE + timedelta(seconds=2), tmp_path, clock=lambda: v.now)
    close = rec.session_close(D)
    assert rec.after(v.api(), D, close + timedelta(minutes=5), tmp_path) == "not after the close yet"
    v.records = {"WMT261211C00095000": contract("WMT", 95),
                 "MSFT261211C00095000": contract("MSFT", 94.5, sym_="x") | {"symbol": "MSFT261211C00095000"}}    # strike moved
    late = close + timedelta(minutes=20, seconds=4)
    v.trades = {"WMT261211C00095000": [{"p": 31.9, "s": 2, "t": (close - timedelta(minutes=4)).isoformat().replace("+00:00", "Z")},
                                       {"p": 32.0, "s": 1, "t": (close - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")}]}
    n0 = len(v.calls)
    out = rec.after(v.api(), D, late, tmp_path, clock=lambda: late)
    assert out == "3 contract records re-read, 1 unchanged, ok" and len(v.calls) - n0 == 4
    text = (tmp_path / f"{D}.after.json").read_text()
    aft = json.loads(text)
    by = {(c["leg"], c["symbol"]): c for c in aft["contracts"]}
    assert by[("entry", "WMT261211C00095000")]["unchanged"] is True
    assert by[("entry", "MSFT261211C00095000")] == {"leg": "entry", "symbol": "MSFT261211C00095000", "http": 200, "listed": True, "unchanged": False}
    assert by[("exit", held["symbol"])] == {"leg": "exit", "symbol": held["symbol"], "http": 404, "listed": False, "unchanged": False}
    assert aft["prints"]["WMT261211C00095000"] == {"http": 200, "count": 2, "more_pages": False, "newest_age_s": 1264.0}
    assert aft["prints"]["MSFT261211C00095000"]["count"] == 0 and "31.9" not in text and "32.0" not in text
    assert rec.after(v.api(), D, late, tmp_path) == "already done today"


# --- the nightly line and the switch ------------------------------------------------------------------------------------

def test_the_report_line_is_counts_only_and_says_when_nothing_was_captured(tmp_path):
    assert rec.report_line(D, tmp_path / "absent") is None                        # never run here: no line
    assert rec.report_line(PREV, tmp_path) is None                # before its first scheduled session: no line
    assert rec.report_line(D, tmp_path).endswith(": no capture today")      # from that session on a gap is said
    (tmp_path / f"{PREV}.capture.json").write_text(json.dumps({"rows": []}))
    assert rec.report_line(D, tmp_path) == "options recorder (data quality only, no prices): no capture today"
    (tmp_path / f"{PREV}.capture.json").unlink()
    v = Vendor()
    v.stock["MA"]["ap"] = 110.0                                                   # wide: not usable
    v.pages["XOM"] = [[contract("XOM", 99)]]
    v.option["WMT261211C00095000"] = {"bp": 31.5, "ap": 32.4, "t": v.stamp(1)}
    prepared(tmp_path, v)
    rec.capture(v.api(), D, DUE + timedelta(seconds=2), tmp_path, clock=lambda: v.now)
    line = rec.report_line(D, tmp_path)
    assert line == ("options recorder (data quality only, no prices): 21 of 21 names read 2.0 s after the capture second; "
                    "underlying quote usable 20; contract selected 19; option quote two-sided 1; exit legs read 0 of 0; "
                    "not selected: no strike 1")
    assert "$" not in line and "31.5" not in line
    assert rec.report_line(date(2026, 12, 5), tmp_path) is None                   # a Saturday
    (tmp_path / "OFF").write_text("")
    assert rec.report_line(D, tmp_path).endswith(": OFF") and rec.off(tmp_path)


def test_the_script_does_nothing_and_builds_no_client_when_the_off_file_is_present(tmp_path, monkeypatch, capsys):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import options_recorder as script

    (tmp_path / "OFF").write_text("")
    monkeypatch.setattr(rec, "ROOT", tmp_path)
    monkeypatch.setattr(rec, "client", lambda: (_ for _ in ()).throw(AssertionError("no client when OFF")))
    assert script.main(["capture"]) == 0 and "OFF file present" in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.iterdir()) == ["OFF"]


def test_vendor_time_stamps_with_nanoseconds_are_read():
    assert rec.parse_time("2026-12-02T19:26:47.756490553Z") == datetime(2026, 12, 2, 19, 26, 47, 756490, tzinfo=timezone.utc)
    assert rec.parse_time("2026-12-02T19:26:47Z") == datetime(2026, 12, 2, 19, 26, 47, tzinfo=timezone.utc)
    assert rec.parse_time(None) is None and rec.parse_time("yesterday") is None


# --- 2026-12-03: a broken or missing step reaches the nightly report the same night ------------------------------------

def test_the_mechanics_line_names_each_step_that_left_no_file_and_is_silent_when_all_is_well(tmp_path):
    """The recorder never texts and never fails a job. This line is how the first capture's mechanics are checked the
    night they happen: presence and counts only."""
    close = rec.session_close(D)
    late = close + timedelta(hours=4, minutes=50)                          # the 20:50 report
    assert rec.problem_line(D, late, tmp_path / "absent") is None            # not installed here
    assert rec.problem_line(PREV, late, tmp_path) is None                    # before the first scheduled session
    assert rec.problem_line(date(2026, 12, 5), late, tmp_path) is None       # a Saturday
    line = rec.problem_line(D, late, tmp_path)
    assert line == ("options recorder 12-03 (mechanics): no contract lists were read (the step 20 minutes before the "
                    "close left no file); no capture (the step 5 minutes before the close left no file); the "
                    "after-close step left no file")
    assert rec.problem_line(D, close - timedelta(minutes=30), tmp_path) is None      # nothing is due yet
    assert rec.problem_line(D, close - timedelta(minutes=6), tmp_path).endswith("left no file)")   # only the lists
    v = Vendor()
    v.option["WMT261211C00095000"] = {"bp": 31.5, "ap": 32.4, "t": v.stamp(1)}        # one two-sided option quote
    prepared(tmp_path, v)
    rec.capture(v.api(), D, DUE + timedelta(seconds=2), tmp_path, clock=lambda: v.now)
    assert rec.problem_line(D, close + timedelta(minutes=5), tmp_path) is None       # lists + capture fine, after not due
    assert rec.problem_line(D, late, tmp_path) == "options recorder 12-03 (mechanics): the after-close step left no file"
    (tmp_path / f"{D}.after.json").write_text(json.dumps({"v": 1}))
    assert rec.problem_line(D, late, tmp_path) is None
    (tmp_path / "OFF").write_text("")
    (tmp_path / f"{D}.after.json").unlink()
    assert rec.problem_line(D, late, tmp_path) is None                       # switched off: the counts line says OFF


def test_the_mechanics_line_says_when_selection_or_quotes_are_broken(tmp_path):
    close = rec.session_close(D)
    late = close + timedelta(hours=4, minutes=50)
    (tmp_path / f"{D}.after.json").write_text(json.dumps({"v": 1}))
    (tmp_path / f"{D}.lists.json").write_text(json.dumps({"lists": {n: {"complete": n != "XOM"} for n in rec.NAMES}}))
    row = {"underlying": {"mid": 100.0}, "selected": None, "outcome": "no strike"}
    (tmp_path / f"{D}.capture.json").write_text(json.dumps({"status": "ok", "rows": [row] * 21}))
    assert rec.problem_line(D, late, tmp_path) == (
        "options recorder 12-03 (mechanics): contract lists incomplete for 1 of 21 names; no contract selected for "
        "any of the 21 names with a usable quote")
    picked = {"underlying": {"mid": 100.0}, "selected": {"symbol": "X"}, "option": {"two_sided": False}}
    (tmp_path / f"{D}.capture.json").write_text(json.dumps({"status": "rate limited: run ended", "rows": [picked] * 5}))
    line = rec.problem_line(D, late, tmp_path)
    assert "capture ended early (rate limited: run ended)" in line and "only 5 of 21 names" in line
    assert "none of the 5 selected contracts had a two-sided option quote" in line
    (tmp_path / f"{D}.capture.json").write_text(json.dumps({"status": "missed", "start_offset_s": 61.0, "rows": []}))
    assert "capture missed (started 61.0 s late)" in rec.problem_line(D, late, tmp_path)
