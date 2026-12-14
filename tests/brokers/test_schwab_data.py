"""The Schwab market-data measurement (2026-12-13, v2 that night): read-only, bounded, and a record that holds ages,
flags, sizes, spreads, statuses and field names only. One fresh quote is not a data solution: the record keeps every
look and its denominators.

Fixtures. The quote, reference, candle, market-hours and preference field NAMES below are the ones Schwab's own answers
carried on 2026-12-13 23:15 ET (runner smoke; values here are invented). The mover ROW names are NOT from Schwab or
from its documentation: its lists were empty off-session and its portal refuses automated reading, so both shapes
known from the published interface are tested, and a list whose rows carry no ``symbol`` is tested as a recorded state.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from sgt.brokers import data_check
from sgt.brokers.connect import schwab, schwab_data, schwab_stream
from sgt.brokers.connect.core import MemorySecrets, ReadOnlyHttp

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 14, 15, 7, tzinfo=timezone.utc)                     # Monday 10:07 New York
T0 = NOW.timestamp()
ACCESS, REFRESH, CUSTOMER, CORREL = "A" * 40, "R" * 40, "CUSTOMER-ID-9988776655", "CORREL-ID-1122334455"
APP = {"schwab_app_key": "K" * 32, "schwab_app_secret": "S" * 16, "schwab_callback_url": "https://127.0.0.1:8182"}
INFO = {"streamerSocketUrl": "wss://streamer-api.schwab.com/ws", "schwabClientCustomerId": CUSTOMER, "schwabClientCorrelId": CORREL,
        "schwabClientChannel": "N9", "schwabClientFunctionId": "APIAPP"}
QUOTE_SEEN = ("52WeekHigh", "52WeekLow", "askPrice", "askSize", "askTime", "bidPrice", "bidSize", "bidTime", "closePrice", "highPrice",
              "lastPrice", "lastSize", "lowPrice", "mark", "markChange", "markPercentChange", "netChange", "netPercentChange", "openPrice",
              "postMarketChange", "postMarketPercentChange", "quoteTime", "securityStatus", "totalVolume", "tradeTime")
REFERENCE_SEEN = ("cusip", "description", "ethOptionEligible", "exchange", "exchangeName", "htbRate", "isHardToBorrow", "isShortable", "optionable")
MOVER_SHAPES = {
    "published": lambda s: {"description": "x", "volume": 9, "lastPrice": 2.0, "netChange": 0.5, "marketShare": 1.2, "totalVolume": 90,
                            "trades": 7, "netPercentChange": 0.33, "symbol": s},
    "older": lambda s: {"change": 0.33, "description": "x", "direction": "up", "last": 2.0, "symbol": s, "totalVolume": 90},
    "no symbol": lambda s: {"ticker": s, "last": 2.0},
}


def signed_in() -> MemorySecrets:
    at = (NOW - timedelta(days=1)).isoformat()
    return MemorySecrets({**APP, "schwab_refresh_token": REFRESH, "schwab_refresh_issued_at": at, "schwab_login_at": at})


def quote(ms: int, looks: int, quiet: bool = False) -> dict:
    q = dict.fromkeys(QUOTE_SEEN, 1.5)
    q.update({"quoteTime": ms - 1000, "tradeTime": ms - 2000, "bidTime": ms - 1000, "askTime": ms - 3000, "bidPrice": 1.0, "askPrice": 1.02,
              "bidSize": 300, "askSize": 500, "lastPrice": 1.01, "lastSize": 100, "totalVolume": 1000 * looks, "securityStatus": "Normal"})
    if quiet:                                          # a name that is answered and simply not trading: an old trade, an old quote
        q.update({"quoteTime": ms - 3_600_000, "tradeTime": ms - 7_200_000, "bidTime": ms - 3_600_000, "askTime": ms - 3_600_000, "totalVolume": 40})
    ref = dict.fromkeys(REFERENCE_SEEN, "x")
    ref.update({"exchangeName": "NASDAQ", "isShortable": True, "isHardToBorrow": False, "htbRate": 0.0, "cusip": "037833100"})
    return {"assetMainType": "EQUITY", "assetSubType": "COE", "quoteType": "NBBO", "realtime": True, "ssid": 1, "symbol": "x", "quote": q, "reference": ref}


class Schwab:
    def __init__(self, token=200, quotes=200, movers=200, prefs=200, history=200, odd=False, shape="published", absent=("ZZZB",), quiet=()):
        self.token, self.quotes, self.movers, self.prefs, self.history, self.odd = token, quotes, movers, prefs, history, odd
        self.shape, self.absent, self.quiet, self.seen, self.looks, self.ends = shape, absent, quiet, [], 0, []

    def __call__(self, rq: httpx.Request) -> httpx.Response:
        self.seen.append((rq.method, rq.url.path, dict(rq.url.params)))
        path = rq.url.path
        if path == "/v1/oauth/token":
            return httpx.Response(self.token, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 1800} if self.token == 200 else {"error": "invalid_grant"})
        if rq.method != "GET" or rq.headers.get("authorization") != "Bearer " + ACCESS:
            return httpx.Response(401)
        if path == "/marketdata/v1/markets":
            return httpx.Response(200, json={"equity": {"EQ": {"date": "2026-12-14", "isOpen": True, "marketType": "EQUITY", "product": "EQ"}}})
        if path == "/trader/v1/userPreference":
            return httpx.Response(self.prefs, json={"accounts": [{"accountNumber": "123456789"}], "offers": [{"level2Permissions": True, "mktDataPermission": "NP"}],
                                                    "streamerInfo": [INFO]} if self.prefs == 200 else {})
        if path == "/marketdata/v1/movers/EQUITY_ALL":
            make = MOVER_SHAPES[self.shape]
            rows = [make(s) for s in ("ZZZA", "ZZZB", "bad sym; rm", "SPY", "ZZZC", "ZZZD", "ZZZE", "ZZZF", "ZZZG", "ZZZH")] + ["junk", {"symbol": 7}]
            return httpx.Response(self.movers, json={"screeners": rows} if self.movers == 200 else {})
        if path == "/marketdata/v1/quotes":
            self.looks += 1
            if self.quotes != 200:
                return httpx.Response(self.quotes, json={})
            if self.odd:
                return httpx.Response(200, json={"SPY": "text", "AAPL": {"quote": {"quoteTime": "soon", "bidSize": True, "lastMICId": "\x1b[31mXNAS" * 9}, "realtime": "yes"}})
            ms = int((T0 + 20 * (self.looks - 1)) * 1000)
            return httpx.Response(200, json={**{s: quote(ms, self.looks, s in self.quiet) for s in rq.url.params["symbols"].split(",") if s not in self.absent},
                                             "errors": {"invalidSymbols": list(self.absent)}})
        if path == "/marketdata/v1/pricehistory":
            wide = rq.url.params["needExtendedHoursData"] == "true"
            # as measured on Schwab 2026-12-14: with no end time the answer is the previous business day only
            end = int(rq.url.params["endDate"]) / 1000 if "endDate" in rq.url.params else T0 - 3 * 86400
            self.ends.append(rq.url.params.get("endDate"))
            bars = [{"datetime": int((end - 60 * k) * 1000), "open": 1, "close": 1, "high": 1, "low": 1, "volume": 5} for k in range(100 if wide else 36, 0, -1)]
            return httpx.Response(self.history, json={"candles": bars, "symbol": rq.url.params["symbol"], "empty": False} if self.history == 200 else {})
        return httpx.Response(404)


def run(server, feed="default", **kw):
    clock = {"t": T0}

    def sleep(s: float) -> None:
        clock["t"] += s

    def free(names):                                   # the free feed: an older trade, a twentieth of the volume, a wider book
        when = datetime.fromtimestamp(clock["t"] - 90, timezone.utc).isoformat().replace("+00:00", "Z")
        return 200, {s: {"latestTrade": {"t": when, "p": 1.0, "s": 100}, "latestQuote": {"t": when, "bp": 0.98, "ap": 1.04, "bs": 1, "as": 1},
                         "dailyBar": {"v": 250}} for s in names if s != "AAPL"}
    http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,), client=httpx.Client(transport=httpx.MockTransport(server)))
    tc = httpx.AsyncClient(base_url=schwab.SCHWAB_BASE_URL, transport=httpx.MockTransport(server))
    return schwab_data.probe(signed_in(), http, feed=free if feed == "default" else feed, token_client=tc, now=NOW,
                             sleep=sleep, clock=lambda: clock["t"], **kw)


def test_the_measurement_is_bounded_read_only_and_keeps_every_look_with_its_denominators(tmp_path):
    server = Schwab()
    rec = run(server, symbols=("ALRA", "ALRB", "SPY", "bad sym", "ALRA"))
    s = schwab_data.summarize(rec)
    assert rec["status"] == "done" and rec["session_open"] is True and rec["hours"] == "regular" and rec["rule"].startswith("schwab-data-probe-v4")
    # two references, then the caller's symbols (plain, once, never a reference twice), then movers in the places left
    assert rec["symbols"] == ["SPY", "AAPL", "ALRA", "ALRB", "ZZZA", "ZZZB", "ZZZC", "ZZZD", "ZZZE", "ZZZF"]
    assert s["symbols_by_class"] == {"alert": 2, "mover": 6, "reference": 2}
    # a symbol the answer leaves out is counted against what was asked, look by look
    assert (s["rounds_served"], s["rounds"], s["pairs_asked"], s["pairs_answered"], s["missing_by_symbol"]) == (6, 6, 60, 54, {"ZZZB": 6})
    assert rec["rounds"][0]["other_fields"] == ["errors"]
    assert (s["looks"], s["realtime_true"], s["sizes_present"]) == (54, 54, 54)
    a = s["by_class"]["alert"]
    assert (a["looks"], a["two_sided"], a["locked_or_crossed"], a["median_spread_bps"]) == (12, 12, 0, 198.0)      # 0.02 on a 1.01 middle
    assert (a["median_quote_age_s"], a["max_quote_age_s"], a["median_trade_age_s"]) == (1.0, 1.0, 2.0)
    assert (a["sizes_seen"], a["median_size_raw"]) == (24, 400.0) and a["median_last_vs_feed_bps"] == 100.0
    # a size is kept as given and its unit is said to be unverified, for the answers and for the stream apart (owner
    # 2026-12-14): nothing in the record is made from a guessed unit
    assert rec["size_units"] == s["size_units"] == {"rest": "not verified", "stream": "not verified"}
    assert rec["rounds"][0]["quotes"]["ALRA"]["bidSize"] == 300.0 and "multiple" not in json.dumps({**rec, "summary": s})
    assert rec["rounds"][0]["quotes"]["ALRA"]["ask_age_s"] == 3.0 and rec["rounds"][0]["quotes"]["ALRA"]["bid_age_s"] == 1.0
    # against the feed in use: compared only where both answered (AAPL is missing there), Schwab newer on every one
    assert (s["compared"], s["schwab_trade_newer"], s["feed_trade_newer"]) == (48, 48, 0)
    assert (s["feed_two_sided"], s["feed_looks"], s["feed_median_spread_bps"]) == (48, 48, 594.1)
    assert s["feed_volume_share_median"] == round(250 / 6000, 3) and s["feed_volume_share_n"] == 8
    assert (s["volume_moved_between_looks"], s["volume_moved_of"]) == (45, 45)
    # a candle history for every symbol, with today's minutes by part of the day; and the regular-hours request beside it
    assert (s["candles_served"], s["candles_asked"], s["candles_answered"]) == (10, 10, 10)
    # every candle request names its end time (the run's own clock), so the answer holds today's minutes
    assert len(server.ends) == 11 and all(e and T0 * 1000 <= int(e) <= (T0 + 600) * 1000 for e in server.ends)
    assert s["candles"]["ALRA"] == {"code": 200, "count": 100, "newest_age_s": 60.0, "pre_market_today": 62,
                                    "today": {"pre": 62, "regular": 38, "post": 0, "closed": 0}}
    assert s["regular_only"] == {"symbol": "SPY", "code": 200, "count": 36, "outside_regular": 0, "outside_regular_with_extended": 62}
    # the borrow fields are an indicator on a quote, and are named so
    assert s["borrow_indicator"] == {"symbols": 9, "marked_shortable": 9, "marked_hard_to_borrow": 0, "quantity_field_present": 0}
    assert rec["rounds"][0]["quotes"]["SPY"]["borrow_indicator"] == {"isShortable": True, "isHardToBorrow": False, "htbRate": 0.0}
    assert (s["streamer_offered"], s["level_two"], s["market_data_permission"]) == (True, True, "NP") and s["stream"] == {"status": "not run"}
    gets = [p for m, p, _q in server.seen if m == "GET"]
    assert len(gets) == 3 + 6 + 10 + 1 and all(m == "GET" or p == "/v1/oauth/token" for m, p, _q in server.seen)   # bounded, and no other verb
    assert not [p for p in gets if "order" in p.lower() or "accounts" in p]
    path = schwab_data.write(rec, tmp_path)
    text = path.read_text()
    assert path.name == "2026-12-14_1007.json" and json.loads(text)["summary"]["looks"] == 54
    # what is kept: ages, flags, sizes, spreads, statuses, field NAMES. Never a price level, a token, an account, a
    # customer id, an instrument id value or the streamer address
    assert not any(x in text for x in (ACCESS, REFRESH, CUSTOMER, CORREL, "123456789", "037833100", "wss://", '"bidPrice":', '"askPrice":', '"lastPrice":'))
    assert set(QUOTE_SEEN) <= set(rec["endpoints"]["quotes"]["quote_fields"]) and set(REFERENCE_SEEN) <= set(rec["endpoints"]["quotes"]["reference_fields"])
    assert "streamerInfo" in rec["endpoints"]["preferences"]["fields"] and rec["candles"]["SPY"]["fields"] == ["close", "datetime", "high", "low", "open", "volume"]
    line = data_check.report_line("2026-12-14", tmp_path)
    assert line == ("Schwab data check (1 of 1 run(s) completed; this one in regular hours): quotes answered for 54 of 60 symbol looks, marked real "
                    "time on 54; 2 alert name(s): 2 traded in the last 5 minutes, 0 quiet (answered, no recent trade: a quiet stock, not a failed "
                    "answer), 0 not answered; on the ones that traded, two-sided on 12 of 12 looks, median spread 198.0 bp, median quote age "
                    "1.0 s; last trade newer than our feed's on 48 of 48 looks; minute candles answered for 10 of 10 symbols, 10 with a candle in the answer; stream test: not run. A measurement "
                    "of one day, not a decision; whether a quote is the national best bid and offer is not shown by it, and the unit of a "
                    "displayed size is not verified")
    assert data_check.report_line("2026-12-15", tmp_path) is None                                    # a line only on a day it ran
    # the backstop: a record that somehow held a token-like text is not written; the file says so and the line reports it
    leaky = schwab_data.write({**rec, "stream": {"status": "done", "why": "x " + ACCESS}}, tmp_path / "leak")
    assert ACCESS not in leaky.read_text() and json.loads(leaky.read_text())["status"].startswith("not written: ")
    assert data_check.report_line("2026-12-14", tmp_path / "leak") == "Schwab data check: ran 1 time(s) today, none completed (not written: the record held text that looks like a credential)"


@pytest.mark.parametrize("shape,usable", [("published", 6), ("older", 6), ("no symbol", 0)])
def test_the_mover_rows_are_read_by_one_name_and_a_list_without_it_is_a_recorded_state(shape, usable):
    rec = run(Schwab(shape=shape, absent=()), rounds=1)
    m = rec["endpoints"]["movers"]
    assert (m["code"], m["listed"], m["usable"], m["list_field"]) == (200, 12, usable, True)
    assert ("symbol" in m["fields"]) is (usable > 0) and len(m["fields"]) >= 2           # the row's names are kept either way
    assert rec["symbols"] == ["SPY", "AAPL"] + ["ZZZA", "ZZZB", "ZZZC", "ZZZD", "ZZZE", "ZZZF"][:usable]
    assert run(Schwab(shape=shape, absent=()), rounds=1, symbols=("ALRA", "ALRB", "ALRC", "ALRD", "ALRE", "ALRF", "ALRG"))["symbols"][:8] == \
        ["SPY", "AAPL", "ALRA", "ALRB", "ALRC", "ALRD", "ALRE", "ALRF"]                    # six of the caller's at most; the movers fill two places


@pytest.mark.parametrize("kw,check", [
    ({"token": 400}, lambda r, s: r["status"] == "no token" and s["status"] == "no token" and not r["rounds"]),
    ({"quotes": 403}, lambda r, s: (s["rounds_served"], s["rounds"], s["looks"], s["pairs_asked"]) == (0, 6, 0, 48) and s["median_quote_age_s"] is None
     and s["missing_by_symbol"]["SPY"] == 6),
    ({"movers": 500}, lambda r, s: r["symbols"] == ["SPY", "AAPL"] and s["statuses"]["movers"] == 500 and s["rounds_served"] == 6),
    ({"prefs": 403}, lambda r, s: s["streamer_offered"] is None and s["market_data_permission"] is None and s["rounds_served"] == 6),
    ({"history": 404}, lambda r, s: s["candles"]["SPY"]["code"] == 404 and s["candles"]["SPY"]["count"] == 0 and s["candles_served"] == 0
     and s["regular_only"]["code"] == 404),
    ({"odd": True}, lambda r, s: s["looks"] == 6 and s["realtime_true"] == 0 and s["sizes_present"] == 0 and s["venues"] == ["?[31mXNAS?[3"]
     and s["by_class"]["reference"]["two_sided"] == 0 and s["missing_by_symbol"]["SPY"] == 6),
])
def test_each_kind_of_trouble_is_a_recorded_state_and_never_an_exception(kw, check, tmp_path):
    server = Schwab(**kw)
    rec = run(server)
    assert check(rec, schwab_data.summarize(rec)), schwab_data.summarize(rec)
    assert "\x1b" not in schwab_data.write(rec, tmp_path).read_text()
    assert len([1 for m, _p, _q in server.seen if m == "GET"]) <= 3 + 6 + schwab_data.MAX_SYMBOLS + 1


def test_the_comparison_feed_is_an_extra_its_failure_is_recorded_and_nothing_stops():
    def broken(names):
        raise httpx.ConnectError("no route")
    rec = run(Schwab(), feed=broken)
    s = schwab_data.summarize(rec)
    assert s["rounds_served"] == 6 and s["compared"] == 0 and rec["rounds"][0]["feed_error"] == "ConnectError"
    assert schwab_data.summarize(run(Schwab(), feed=None))["compared"] == 0
    assert run(Schwab(), rounds=99)["rounds"].__len__() == 12 and run(Schwab(), symbols=("QQQ", "bad sym", "TOOLONGX"))["symbols"][:3] == ["SPY", "AAPL", "QQQ"]


def test_the_part_of_the_day_is_read_from_the_new_york_clock():
    at = lambda h, m, d=14: schwab_data._hours(datetime(2026, 12, d, h, m, tzinfo=schwab_data.ET))  # noqa: E731
    assert [at(3, 59), at(4, 0), at(7, 35), at(9, 29), at(9, 30), at(15, 59), at(16, 0), at(16, 37), at(19, 59), at(20, 0)] == \
        ["closed", "pre", "pre", "pre", "regular", "regular", "post", "post", "post", "closed"]
    assert at(10, 7, 13) == "closed"                                                          # a Sunday


# --- the stream test ---------------------------------------------------------------------------------------------------

class Sock:
    """Schwab's streamer as the published interface describes it: an answer to each request, then data and heartbeats."""

    def __init__(self, t, login=0, subs=0, quiet=False, bad_close=False):
        self.t, self.login, self.subs, self.quiet, self.bad_close = t, login, subs, quiet, bad_close
        self.sent, self.queue, self.closed, self.timeouts = [], [], False, []

    def answer(self, rq, code, msg):
        return json.dumps({"response": [{"service": rq["service"], "command": rq["command"], "requestid": rq["requestid"],
                                         "SchwabClientCorrelId": CORREL, "timestamp": 1, "content": {"code": code, "msg": msg}}]})

    def send(self, text):
        assert not self.closed
        rq = json.loads(text)["requests"][0]
        self.sent.append(rq)
        ms = int((T0 + self.t["m"]) * 1000)
        if rq["command"] == "LOGIN":
            self.queue.append(self.answer(rq, self.login, "server=s0635dc6-4;status=NP" if self.login == 0 else f"token {ACCESS} is invalid\x1b[31m"))
        elif rq["command"] == "SUBS" and not self.quiet:
            self.queue.append(self.answer(rq, self.subs, "SUBS command succeeded"))
            keys = rq["parameters"]["keys"].split(",")
            if rq["service"] == "LEVELONE_EQUITIES" and self.subs == 0:
                self.queue.append(json.dumps({"data": [{"service": "LEVELONE_EQUITIES", "timestamp": ms + 200, "command": "SUBS", "content": [
                    {"key": k, "delayed": False, "assetMainType": "EQUITY", "1": 1.0, "2": 1.02, "3": 1.01, "4": 300, "5": 500, "8": 1000,
                     "33": "Normal", "34": ms, "35": ms} for k in keys if k != "AAPL"] + [{"key": "NOTOURS", "1": 9.9}, "junk"]}]}))
                self.queue.append(json.dumps({"notify": [{"heartbeat": str(ms)}]}))
                self.queue.append(b'{"data": [{"service": "LEVELONE_EQUITIES", "timestamp": %d, "command": "SUBS", "content": [{"key": "SPY", "1": 1.01}]}]}' % (ms + 700))
                self.queue.append("not json")
            elif rq["service"] == "CHART_EQUITY" and self.subs == 0:
                self.queue.append(json.dumps({"data": [{"service": "CHART_EQUITY", "timestamp": ms + 900, "command": "SUBS", "content": [
                    {"key": "SPY", "1": 1.0, "2": 1.0, "3": 1.0, "4": 1.0, "5": 9.0, "7": ms}]}]}))
        elif rq["command"] == "LOGOUT":
            self.queue.append(self.answer(rq, 0, "SUCCESS"))

    def recv(self):
        self.t["m"] += 0.5
        if self.queue:
            return self.queue.pop(0)
        raise TimeoutError

    def settimeout(self, s):
        self.timeouts.append(s)

    def close(self):
        if self.bad_close:
            raise OSError("already gone")
        self.closed = True


def stream(names=("SPY", "AAPL", "ALRA"), info=INFO, **kw):
    t = {"m": 0.0}
    sock = Sock(t, **kw)
    opened = []

    def connect(url):
        opened.append(url)
        return sock
    rec, first = schwab_stream.run(info, ACCESS, list(names), connect=connect, clock=lambda: T0 + t["m"], mono=lambda: t["m"])
    return rec, first, sock, opened


def test_the_stream_test_is_one_bounded_session_logs_out_closes_and_keeps_no_price_token_or_identifier():
    rec, first, sock, opened = stream()
    assert opened == ["wss://streamer-api.schwab.com/ws"] and sock.closed and rec["closed"] is True and rec["status"] == "done"
    assert rec["sent"] == ["ADMIN LOGIN", "LEVELONE_EQUITIES SUBS", "CHART_EQUITY SUBS", "ADMIN LOGOUT"]
    assert [(r["service"], r["command"]) for r in sock.sent] == [tuple(x.split()) for x in rec["sent"]]
    assert sock.sent[0]["parameters"] == {"Authorization": ACCESS, "SchwabClientChannel": "N9", "SchwabClientFunctionId": "APIAPP"}
    assert all(ACCESS not in json.dumps(r) for r in sock.sent[1:]) and sock.sent[1]["parameters"]["keys"] == "SPY,AAPL,ALRA"
    assert (rec["login_code"], rec["permission"], rec["logout_code"], rec["subscriptions"]) == (0, "NP", 0, {"LEVELONE_EQUITIES": 0, "CHART_EQUITY": 0})
    # counts with their denominator: two of the three symbols asked for sent quotes (a key not asked for is ignored)
    assert (rec["asked"], rec["symbols_with_quote_updates"], rec["quote_updates"], rec["symbols_with_candles"]) == (3, 2, {"ALRA": 1, "SPY": 2}, 1)
    assert rec["heartbeats"] == 1 and rec["marked_delayed"] == {"true": 0, "false": 2} and 44.0 <= rec["listened_s"] <= 46.0
    assert rec["field_numbers"]["LEVELONE_EQUITIES"] == {"1": 3, "2": 2, "3": 2, "4": 2, "5": 2, "8": 2, "33": 2, "34": 2, "35": 2}
    assert rec["field_kinds"]["LEVELONE_EQUITIES"]["34"] == "time" and rec["field_kinds"]["LEVELONE_EQUITIES"]["33"] == "text"
    assert rec["field_kinds"]["CHART_EQUITY"] == {"1": "number", "2": "number", "3": "number", "4": "number", "5": "number", "7": "time"}
    assert rec["delivery_lag_s"]["n"] == 3 and rec["quote_time_lag_s"]["n"] == 2 and rec["first_data_s"] is not None
    text = json.dumps(rec)
    assert not any(x in text for x in (ACCESS, CUSTOMER, CORREL, "wss://", "1.02", "s0635dc6")) and rec["host"] == "streamer-api.schwab.com"
    # the first values go back in memory only, for the caller's comparison
    assert first == {"SPY": {"1": 1.0, "2": 1.02, "3": 1.01, "4": 300, "5": 500}, "ALRA": {"1": 1.0, "2": 1.02, "3": 1.01, "4": 300, "5": 500}}
    assert schwab_stream.ALLOWED == {("ADMIN", "LOGIN"), ("ADMIN", "LOGOUT"), ("LEVELONE_EQUITIES", "SUBS"), ("CHART_EQUITY", "SUBS")}
    assert schwab_stream.address({"streamerSocketUrl": "wss://streamer.api.schwabapi.com:443/ws"}) == ("wss://streamer.api.schwabapi.com/ws", "streamer.api.schwabapi.com")
    many, _f, sock, _o = stream(names=[f"SY{chr(65 + i)}" for i in range(15)] + ["bad sym", "SYA"])
    assert many["asked"] == schwab_stream.MAX_KEYS and len(sock.sent[1]["parameters"]["keys"].split(",")) == 10


@pytest.mark.parametrize("url", ["ws://streamer-api.schwab.com/ws", "wss://streamer-api.schwab.com.evil.example/ws", "wss://evil.example/ws",
                                 "wss://user:pw@streamer-api.schwab.com/ws", "wss://streamer-api.schwab.com:8443/ws", "wss://schwab.com.evil.example", "wss://schwab.com/ws", "wss://xschwabapi.com/ws", "wss://a.b.c.d.schwab.com/ws",
                                 "wss://streamer-api.schwab.com/ws?next=evil", "wss://streamer-api.schwab.com/../x y", 7, None, "wss://" + "a" * 300])
def test_the_token_is_never_sent_to_an_address_that_is_not_schwabs_own(url):
    rec, first, sock, opened = stream(info={**INFO, "streamerSocketUrl": url})
    assert opened == [] and sock.sent == [] and first == {} and rec["status"].startswith("address refused")


def test_the_real_socket_refuses_an_oversized_frame_inside_the_library(monkeypatch):
    import websockets.sync.client as client

    made = {}

    class Conn:
        def recv(self, timeout=None):
            made["timeout"] = timeout
            raise TimeoutError

        def send(self, text):
            made["sent"] = text

        def close(self):
            made["closed"] = True

    def connect(url, **kw):
        made.update(url=url, kw=kw)
        return Conn()
    monkeypatch.setattr(client, "connect", connect)
    sock = schwab_stream._open("wss://streamer-api.schwab.com/ws")
    assert made["kw"]["max_size"] == schwab_stream.MAX_FRAME_BYTES == 1_000_000 and made["kw"]["max_queue"] == 16
    assert made["kw"]["open_timeout"] == schwab_stream.ANSWER_S and made["kw"]["close_timeout"] == 5.0
    sock.settimeout(2.0)
    with pytest.raises(TimeoutError):
        sock.recv()
    sock.send("x")
    sock.close()
    assert (made["timeout"], made["sent"], made["closed"]) == (2.0, "x", True)


def test_each_stream_trouble_is_a_recorded_state_and_the_socket_is_still_closed():
    rec, _f, sock, _o = stream(login=3)
    assert rec["status"] == "login refused" and rec["login_code"] == 3 and rec["sent"] == ["ADMIN LOGIN"] and sock.closed
    assert rec["why"] == "token <hidden> is invalid?[31m" and ACCESS not in json.dumps(rec)
    rec, _f, sock, _o = stream(subs=11)
    assert rec["status"] == "done" and rec["subscriptions"] == {"LEVELONE_EQUITIES": 11, "CHART_EQUITY": 11} and rec["symbols_with_quote_updates"] == 0
    assert rec["sent"][-1] == "ADMIN LOGOUT" and sock.closed
    rec, _f, sock, _o = stream(quiet=True)
    assert rec["status"] == "done" and rec["subscriptions"] == {"LEVELONE_EQUITIES": None, "CHART_EQUITY": None} and rec["first_data_s"] is None and sock.closed
    rec, _f, sock, _o = stream(bad_close=True)
    assert rec["closed"] is False and rec["close_error"] == "OSError"
    assert schwab_stream.run({**INFO, "schwabClientCustomerId": None}, ACCESS, ["SPY"], connect=lambda u: 1 / 0)[0]["status"] == "no streamer details"
    assert schwab_stream.run(INFO, ACCESS, ["bad sym"], connect=lambda u: 1 / 0)[0]["status"] == "no symbols"

    def refused(url):
        raise ConnectionRefusedError
    assert schwab_stream.run(INFO, ACCESS, ["SPY"], connect=refused)[0] | {"sent": []} == {
        "status": "no connection", "error": "ConnectionRefusedError", "asked": 1, "frames": 0, "heartbeats": 0, "sent": [], "closed": False,
        "host": "streamer-api.schwab.com"}


def test_the_measurement_hands_the_streamer_details_to_the_stream_test_only_and_compares_in_memory(tmp_path):
    got = {}

    def fake(info, token, names):
        got.update(info=info, token=token, names=names)
        return ({"status": "done", "asked": len(names), "symbols_with_quote_updates": 2, "listened_s": 45.0, "closed": True,
                 "delivery_lag_s": {"n": 3, "median": 0.4, "max": 0.9}},
                {"SPY": {"1": 1.0, "2": 1.02, "3": 1.5, "4": 300, "5": 7}, "ALRA": {"1": 1.001, "2": "x"}, "ZZZZ": {"1": 5.0}})
    rec = run(Schwab(), symbols=("ALRA",), stream=fake)
    assert got["info"] == INFO and got["token"] == ACCESS and got["names"] == rec["symbols"]
    st = rec["stream"]
    # stream fields 1 / 2 / 3 against the request-answer bid / ask / last: within 2 %, counted, never stored
    assert (st["price_fields_agree"], st["price_fields_compared"], st["sizes_seen"]) == (3, 4, 2) and "sizes_multiple_of_100" not in st
    text = schwab_data.write(rec, tmp_path).read_text()
    assert not any(x in text for x in (CUSTOMER, CORREL, "wss://", ACCESS)) and json.loads(text)["summary"]["stream"]["status"] == "done"
    assert data_check.report_line("2026-12-14", tmp_path).split("; ")[-2] == \
        "stream test: logged in, quote updates for 2 of 9 symbols in 45.0 s (median delay 0.4 s), closed cleanly. A measurement of one day, not a decision"

    def broken(info, token, names):
        raise OSError("socket")
    assert run(Schwab(), stream=broken)["stream"] == {"status": "error", "error": "OSError"}
    assert run(Schwab(prefs=403), stream=fake)["stream"] == {"status": "not run", "why": "no streamer details in the preferences answer"}


# --- the runner command and the nightly line ---------------------------------------------------------------------------

def alert_log(path: Path, rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE alert_events(symbol TEXT, posted_at TEXT)")        # the only two columns the rule may read
    c.executemany("INSERT INTO alert_events VALUES(?, ?)", rows)
    c.commit()
    c.close()
    return path


def test_a_quiet_alert_name_is_told_apart_from_a_symbol_the_source_did_not_answer(tmp_path):
    """Owner 2026-12-14: a recently posted name may hardly trade now. The record says which names traded, which were
    answered and quiet, and which were not answered, and the figures on freshness are given for the ones that traded."""
    ctx = {"ALRA": {"alert_age_h": 2.04, "note": "text is dropped", "Bad Key": 1}, "ALRB": {"alert_age_h": 96.0}, "SPY": {"alert_age_h": 1.0}, "ALRC": "junk"}
    rec = run(Schwab(absent=("ALRC",), quiet=("ALRB",)), symbols=("ALRA", "ALRB", "ALRC"), context=ctx)
    assert rec["symbol_context"] == {"ALRA": {"alert_age_h": 2.0}, "ALRB": {"alert_age_h": 96.0}}      # numbers only, the caller's symbols only
    act = schwab_data.summarize(rec)["activity"]
    assert act["alert_counts"] == {"active": 1, "quiet": 1, "not answered": 1} and act["counts"]["active"] == 8
    rows = act["by_symbol"]
    assert (rows["ALRA"]["state"], rows["ALRA"]["min_trade_age_s"], rows["ALRA"]["volume_changes"], rows["ALRA"]["alert_age_h"]) == ("active", 2.0, 5, 2.0)
    assert (rows["ALRB"]["state"], rows["ALRB"]["min_trade_age_s"], rows["ALRB"]["volume_changes"], rows["ALRB"]["looks_answered"]) == ("quiet", 7200.0, 0, 6)
    assert (rows["ALRB"]["realtime_true"], rows["ALRB"]["two_sided"], rows["ALRB"]["alert_age_h"], rows["ALRB"]["candles_today"]) == (6, 6, 96.0, 100)
    assert (rows["ALRC"]["state"], rows["ALRC"]["looks_answered"], rows["ALRC"]["looks"], rows["ALRC"]["min_trade_age_s"]) == ("not answered", 0, 6, None)
    assert "alert_age_h" not in rows["SPY"] and rows["SPY"]["class"] == "reference"
    # the quiet name's hour-old quote stays out of the figures given for the names that traded
    assert (act["alert_active"]["looks"], act["alert_active"]["median_quote_age_s"]) == (6, 1.0)
    assert (act["alert_quiet"]["looks"], act["alert_quiet"]["median_quote_age_s"]) == (6, 3600.0) and "300 s" in act["rule"]
    schwab_data.write(rec, tmp_path)
    line = data_check.report_line("2026-12-14", tmp_path)
    assert ("3 alert name(s): 1 traded in the last 5 minutes, 1 quiet (answered, no recent trade: a quiet stock, not a failed answer), 1 not answered; "
            "on the ones that traded, two-sided on 6 of 6 looks, median spread 198.0 bp, median quote age 1.0 s;") in line
    # the boundary of the rule: a last trade exactly 300 s old at a look is active, one second older is quiet
    for age, state in ((300.0, "active"), (301.0, "quiet")):
        one = {"status": "done", "symbols": ["X"], "classes": {"X": "alert"}, "rounds": [{"quotes": {"X": {"trade_age_s": age}}}]}
        assert schwab_data.summarize(one)["activity"]["by_symbol"]["X"]["state"] == state
    # a record written before this rule has no such part: the line falls back to the looks of every alert name
    old = {"status": "done", "hours": "regular", "symbols_by_class": {"alert": 2}, "by_class": {"alert": {"looks": 4, "two_sided": 3}}}
    (tmp_path / "2026-12-11_1007.json").write_text(json.dumps({"summary": old}))
    assert "2 alert name(s): two-sided on 3 of 4 looks" in data_check.report_line("2026-12-11", tmp_path)


def test_the_alert_symbols_are_the_most_recently_posted_ones_and_nothing_but_symbol_and_time_is_read(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import broker_runner as br

    ago = lambda **kw: (NOW - timedelta(**kw)).isoformat()  # noqa: E731
    rows = [("OLDX", ago(days=9)), ("AAA", ago(days=3)), ("BBB", ago(hours=5)), ("AAA", ago(minutes=3)), ("CCC", ago(days=1)),
            ("DDD", ago(days=2)), ("EEE", ago(days=4)), ("FFF", ago(days=5)), ("GGG", ago(days=6)), ("NEXT", (NOW + timedelta(hours=1)).isoformat())]
    db = alert_log(tmp_path / "ops.db", rows)
    assert br.alert_names(NOW, db) == ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]            # newest first, once each, six, the last seven days
    assert br.alert_names(NOW, db, limit=2) == ["AAA", "BBB"] and br.alert_names(NOW, tmp_path / "none.db") == []
    (tmp_path / "junk.db").write_text("not a database")
    assert br.alert_names(NOW, tmp_path / "junk.db") == [] and not (tmp_path / "none.db").exists()   # read-only: nothing is created
    # the time posted goes along as context (hours since), and never changes which names are chosen
    got = br.alert_rows(NOW, db, limit=3)
    assert [s for s, _at in got] == ["AAA", "BBB", "CCC"]
    assert br.alert_context(got + [("ODD", "not a time")], NOW) == {"AAA": {"alert_age_h": 0.1}, "BBB": {"alert_age_h": 5.0}, "CCC": {"alert_age_h": 24.0}}
    src = (ROOT / "scripts/broker_runner.py").read_text()
    query = src[src.index("SELECT symbol, MAX(posted_at)"):src.index("LIMIT ?")]
    assert not any(w in query for w in ("channel", "status", "fade", "pnl", "message_id", "reason"))


def test_the_runner_command_ends_itself_needs_a_link_and_says_what_it_did(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import broker_runner as br

    class Store(MemorySecrets):
        def __init__(self, values, linked=True):
            super().__init__(values)
            self._linked = linked

        def linked(self, broker):
            return self._linked
    monkeypatch.setenv("SGT_SECRET_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.chdir(tmp_path)
    alert_log(tmp_path / "reports/ops/ops.db", [("ALRA", (NOW - timedelta(hours=1)).isoformat())])
    server, out, streamed = Schwab(), [], []

    def fake(info, token, names):
        streamed.append(names)
        return {"status": "done", "asked": len(names), "closed": True}, {}
    http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,), client=httpx.Client(transport=httpx.MockTransport(server)))
    clients = {"schwab_http": http, "schwab_token_client": httpx.AsyncClient(base_url=schwab.SCHWAB_BASE_URL, transport=httpx.MockTransport(server)),
               "feed": None, "root": tmp_path / "out", "stream": fake, "probe": {"sleep": lambda s: None, "rounds": 2}}
    assert br.data(Store(signed_in().values), NOW, out.append, clients) == 0
    assert out[-1].startswith("schwab data check: done; quotes on 2 of 2 looks, 9 symbols; stream done; record ")
    assert streamed == [["SPY", "AAPL", "ALRA", "ZZZA", "ZZZB", "ZZZC", "ZZZD", "ZZZE", "ZZZF"]]         # the alert log's symbol, from the real rule
    # the stream test's own switch: a file, read at every run, and the rest of the measurement goes on
    (tmp_path / "out" / "STREAM_OFF").write_text("")
    assert br.data(Store(signed_in().values), NOW + timedelta(minutes=1), out.append, clients) == 0 and len(streamed) == 1
    assert "stream not run; record " in out[-1]
    last = json.loads(sorted((tmp_path / "out").glob("*.json"))[-1].read_text())
    assert last["stream"] == {"status": "not run", "why": "switched off (STREAM_OFF file)"} and last["summary"]["rounds_served"] == 2
    before = len(server.seen)
    assert br.data(Store(signed_in().values, linked=False), NOW, out.append, clients) == 0 and "no Schwab link" in out[-1]
    late = datetime(2026, 12, 21, 15, 7, tzinfo=timezone.utc)                                   # the Monday after its last day
    assert br.data(Store(signed_in().values), late, out.append, clients) == 0 and "its last day was 2026-12-18" in out[-1]
    assert len(server.seen) == before                                                           # neither asked Schwab anything
    cron = [ln.split("/app")[0].strip() for ln in (ROOT / "deploy/fly/crontab").read_text().splitlines() if ln.rstrip().endswith("job schwabdata")]
    assert cron == ["7 10,14 * * 1-5", "35 7 * * 1-5", "37 16 * * 1-5"] and "broker_runner.py data" in (ROOT / "deploy/fly/entrypoint.sh").read_text()


def test_the_report_line_reads_records_only_prefers_a_regular_hours_run_and_a_bad_one_is_said(tmp_path):
    assert "brokers.connect" not in (ROOT / "src/sgt/brokers/data_check.py").read_text().replace("sgt.brokers.connect.schwab_data``", "")
    (tmp_path / "2026-12-14_1007.json").write_text(json.dumps({"status": "no token\x1b[31m", "summary": {"status": "no token"}}))
    assert data_check.report_line("2026-12-14", tmp_path) == "Schwab data check: ran 1 time(s) today, none completed (no token?[31m)"
    (tmp_path / "2026-12-13_1007.json").write_text(json.dumps({"summary": {"status": "done", "rounds": "many", "stream": "x", "by_class": 3}}))   # a record not ours
    (tmp_path / "2026-12-13_1407.json").write_text(json.dumps(["a list"]))
    line = data_check.report_line("2026-12-13", tmp_path)
    assert line.startswith("Schwab data check (1 of 1 run(s) completed; this one in hours not recorded): quotes answered for ? of ? symbol looks, "
                           "marked real time on ?; no alert name was in the check; candles for ? of ? symbols; stream test: not run.")
    day = {"status": "done", "looks": 5, "pairs_asked": 6, "realtime_true": 5, "candles_served": 1, "candles_asked": 1}
    for name, hours, extra in (("0735", "pre", {}), ("1007", "regular", {"looks": 6}), ("1637", "post", {"stream": {"status": "login refused\x1b[1m" + "x" * 80}})):
        (tmp_path / f"2026-12-15_{name}.json").write_text(json.dumps({"summary": {**day, "hours": hours, **extra}}))
    line = data_check.report_line("2026-12-15", tmp_path)
    assert line.startswith("Schwab data check (3 of 3 run(s) completed; this one in regular hours): quotes answered for 6 of 6 symbol looks")
    (tmp_path / "2026-12-15_1007.json").unlink()
    line = data_check.report_line("2026-12-15", tmp_path)
    assert "this one in post-market" in line and "stream test: login refused?[1mxxx" in line and "\x1b" not in line and len(line) < 520
    (tmp_path / "2026-12-14_1407.json").write_text("{not json")
    assert data_check.report_line("2026-12-14", tmp_path) == "Schwab data check: today's record could not be read"
