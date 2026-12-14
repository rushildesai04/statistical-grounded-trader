"""The Schwab market-data measurement (2026-12-13): read-only, bounded, and a record that holds market data, statuses
and field names only. One fresh quote is not a data solution: the record keeps every look and its denominators."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from sgt.brokers import data_check
from sgt.brokers.connect import schwab, schwab_data
from sgt.brokers.connect.core import MemorySecrets, ReadOnlyHttp

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 14, 15, 7, tzinfo=timezone.utc)                     # Monday 10:07 New York
T0 = NOW.timestamp()
ACCESS, REFRESH, CUSTOMER = "A" * 40, "R" * 40, "CUSTOMER-ID-9988776655"
APP = {"schwab_app_key": "K" * 32, "schwab_app_secret": "S" * 16, "schwab_callback_url": "https://127.0.0.1:8182"}


def signed_in() -> MemorySecrets:
    at = (NOW - timedelta(days=1)).isoformat()
    return MemorySecrets({**APP, "schwab_refresh_token": REFRESH, "schwab_refresh_issued_at": at, "schwab_login_at": at})


class Schwab:
    def __init__(self, token=200, quotes=200, movers=200, prefs=200, history=200, odd=False):
        self.token, self.quotes, self.movers, self.prefs, self.history, self.odd, self.seen, self.looks = token, quotes, movers, prefs, history, odd, [], 0

    def __call__(self, rq: httpx.Request) -> httpx.Response:
        self.seen.append((rq.method, rq.url.path, dict(rq.url.params)))
        path = rq.url.path
        if path == "/v1/oauth/token":
            return httpx.Response(self.token, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 1800} if self.token == 200 else {"error": "invalid_grant"})
        if rq.method != "GET" or rq.headers.get("authorization") != "Bearer " + ACCESS:
            return httpx.Response(401)
        if path == "/marketdata/v1/markets":
            return httpx.Response(200, json={"equity": {"EQ": {"isOpen": True, "sessionHours": {}}}})
        if path == "/trader/v1/userPreference":
            return httpx.Response(self.prefs, json={"accounts": [{"accountNumber": "123456789"}], "offers": [{"level2Permissions": True, "mktDataPermission": "NP"}],
                                                    "streamerInfo": [{"streamerSocketUrl": "wss://x", "schwabClientCustomerId": CUSTOMER}]} if self.prefs == 200 else {})
        if path == "/marketdata/v1/movers/EQUITY_ALL":
            rows = [{"symbol": s, "lastPrice": 2.0} for s in ("ZZZA", "ZZZB", "bad sym; rm", "ZZZC", "ZZZD", "ZZZE", "ZZZF", "ZZZG", "ZZZH")] + ["junk", {"symbol": 7}]
            return httpx.Response(self.movers, json={"screeners": rows} if self.movers == 200 else {})
        if path == "/marketdata/v1/quotes":
            self.looks += 1
            if self.quotes != 200:
                return httpx.Response(self.quotes, json={})
            if self.odd:
                return httpx.Response(200, json={"SPY": "text", "AAPL": {"quote": {"quoteTime": "soon", "bidSize": True, "lastMICId": "\x1b[31mXNAS" * 9}, "realtime": "yes"}})
            ms = int((T0 + 20 * (self.looks - 1)) * 1000)
            return httpx.Response(200, json={s: {"realtime": True, "quote": {
                "quoteTime": ms - 1000, "tradeTime": ms - 2000, "bidPrice": 1.0, "askPrice": 1.02, "bidSize": 300, "askSize": 500, "lastPrice": 1.01,
                "lastSize": 100, "totalVolume": 1000 * self.looks, "lastMICId": "XNAS", "bidMICId": "ARCX", "askMICId": "XNAS", "securityStatus": "Normal"},
                "reference": {"exchangeName": "NASDAQ", "isShortable": True, "isHardToBorrow": False, "cusip": "037833100"}}
                for s in rq.url.params["symbols"].split(",")})
        if path == "/marketdata/v1/pricehistory":
            bars = [{"datetime": int((T0 - 60 * k) * 1000), "open": 1, "close": 1, "high": 1, "low": 1, "volume": 5} for k in range(100, 0, -1)]
            return httpx.Response(self.history, json={"candles": bars, "symbol": rq.url.params["symbol"], "empty": False} if self.history == 200 else {})
        return httpx.Response(404)


def run(server, feed="default", **kw):
    clock = {"t": T0}

    def sleep(s: float) -> None:
        clock["t"] += s

    def free(names):                                   # the free feed: an older trade, a twentieth of the volume
        when = datetime.fromtimestamp(clock["t"] - 90, timezone.utc).isoformat().replace("+00:00", "Z")
        return 200, {s: {"latestTrade": {"t": when, "p": 1.0, "s": 100}, "dailyBar": {"v": 250}} for s in names if s != "AAPL"}
    http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,), client=httpx.Client(transport=httpx.MockTransport(server)))
    tc = httpx.AsyncClient(base_url=schwab.SCHWAB_BASE_URL, transport=httpx.MockTransport(server))
    return schwab_data.probe(signed_in(), http, feed=free if feed == "default" else feed, token_client=tc, now=NOW,
                             sleep=sleep, clock=lambda: clock["t"], **kw)


def test_the_measurement_is_bounded_read_only_and_keeps_every_look_with_its_denominators(tmp_path):
    server = Schwab()
    rec = run(server)
    s = schwab_data.summarize(rec)
    assert rec["status"] == "done" and rec["session_open"] is True
    assert rec["symbols"] == ["SPY", "AAPL", "ZZZA", "ZZZB", "ZZZC", "ZZZD", "ZZZE", "ZZZF"]         # two references + six plain movers
    assert (s["rounds_served"], s["rounds"], s["looks"], s["realtime_true"], s["sizes_present"]) == (6, 6, 48, 48, 48)
    assert s["median_quote_age_s"] == 1.0 and s["median_trade_age_s"] == 2.0 and s["venues"] == ["ARCX", "XNAS"]
    # against the feed in use: compared only where both answered (AAPL is missing there), Schwab newer on every one
    assert (s["compared"], s["schwab_trade_newer"], s["feed_trade_newer"]) == (42, 42, 0)
    assert s["feed_volume_share_median"] == round(250 / 6000, 3) and s["feed_volume_share_n"] == 7
    assert (s["volume_moved_between_looks"], s["volume_moved_of"]) == (40, 40)
    assert s["candles"]["SPY"] == {"code": 200, "count": 100, "newest_age_s": 160.0, "pre_market_today": 63} and "ZZZA" in s["candles"]   # 63 of the 100 minutes fall before 09:30
    assert (s["streamer_offered"], s["level_two"], s["market_data_permission"]) == (True, True, "NP")
    gets = [p for m, p, _q in server.seen if m == "GET"]
    assert len(gets) == 4 + 6 + 1 and all(m == "GET" or p == "/v1/oauth/token" for m, p, _q in server.seen)      # bounded, and no other verb
    assert not [p for p in gets if "order" in p.lower() or "accounts" in p]
    path = schwab_data.write(rec, tmp_path)
    text = path.read_text()
    assert path.name == "2026-12-14_1007.json" and json.loads(text)["summary"]["looks"] == 48
    # what is kept: market data, statuses, field NAMES. Never a token, an account, a customer id or an instrument id value
    assert not any(x in text for x in (ACCESS, REFRESH, CUSTOMER, "123456789", "037833100", "wss://"))
    assert "cusip" in rec["endpoints"]["quotes"]["reference_fields"] and "streamerInfo" in rec["endpoints"]["preferences"]["fields"]
    line = data_check.report_line("2026-12-14", tmp_path)
    assert line.startswith("Schwab data check (1 of 1 run(s) completed; session open): quotes on 6 of 6 looks, marked real time on 48 of 48; "
                           "its last trade was newer than our feed's on 42 of 42 looks.") and line.endswith("not a decision")
    assert data_check.report_line("2026-12-15", tmp_path) is None                                    # a line only on a day it ran


@pytest.mark.parametrize("kw,check", [
    ({"token": 400}, lambda r, s: r["status"] == "no token" and s["status"] == "no token" and not r["rounds"]),
    ({"quotes": 403}, lambda r, s: (s["rounds_served"], s["rounds"], s["looks"]) == (0, 6, 0) and s["median_quote_age_s"] is None),
    ({"movers": 500}, lambda r, s: r["symbols"] == ["SPY", "AAPL"] and s["statuses"]["movers"] == 500 and s["rounds_served"] == 6),
    ({"prefs": 403}, lambda r, s: s["streamer_offered"] is None and s["market_data_permission"] is None and s["rounds_served"] == 6),
    ({"history": 404}, lambda r, s: s["candles"]["SPY"] == {"code": 404, "count": 0, "newest_age_s": None, "pre_market_today": 0}),
    ({"odd": True}, lambda r, s: s["looks"] == 6 and s["realtime_true"] == 0 and s["sizes_present"] == 0 and s["venues"] == ["?[31mXNAS?[3"]),
])
def test_each_kind_of_trouble_is_a_recorded_state_and_never_an_exception(kw, check, tmp_path):
    server = Schwab(**kw)
    rec = run(server)
    assert check(rec, schwab_data.summarize(rec)), schwab_data.summarize(rec)
    assert "\x1b" not in schwab_data.write(rec, tmp_path).read_text()
    assert len([1 for m, _p, _q in server.seen if m == "GET"]) <= 4 + 6 + 2


def test_the_comparison_feed_is_an_extra_its_failure_is_recorded_and_nothing_stops():
    def broken(names):
        raise httpx.ConnectError("no route")
    rec = run(Schwab(), feed=broken)
    s = schwab_data.summarize(rec)
    assert s["rounds_served"] == 6 and s["compared"] == 0 and rec["rounds"][0]["feed_error"] == "ConnectError"
    assert schwab_data.summarize(run(Schwab(), feed=None))["compared"] == 0
    assert run(Schwab(), rounds=99)["rounds"].__len__() == 12 and run(Schwab(), symbols=("QQQ", "bad sym", "TOOLONGX"))["symbols"][:3] == ["SPY", "AAPL", "QQQ"]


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
    server, out = Schwab(), []
    http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,), client=httpx.Client(transport=httpx.MockTransport(server)))
    clients = {"schwab_http": http, "schwab_token_client": httpx.AsyncClient(base_url=schwab.SCHWAB_BASE_URL, transport=httpx.MockTransport(server)),
               "feed": None, "root": tmp_path / "out", "probe": {"sleep": lambda s: None, "rounds": 2}}
    assert br.data(Store(signed_in().values), NOW, out.append, clients) == 0
    assert out[-1].startswith("schwab data check: done; quotes on 2 of 2 looks, 8 symbols; record ") and len(list((tmp_path / "out").glob("*.json"))) == 1
    before = len(server.seen)
    assert br.data(Store(signed_in().values, linked=False), NOW, out.append, clients) == 0 and "no Schwab link" in out[-1]
    late = datetime(2026, 12, 21, 15, 7, tzinfo=timezone.utc)                                   # the Monday after its last day
    assert br.data(Store(signed_in().values), late, out.append, clients) == 0 and "its last day was 2026-12-18" in out[-1]
    assert len(server.seen) == before                                                           # neither asked Schwab anything
    assert "schwabdata" in (ROOT / "deploy/fly/crontab").read_text() and "broker_runner.py data" in (ROOT / "deploy/fly/entrypoint.sh").read_text()


def test_the_report_line_reads_records_only_and_a_bad_one_is_said(tmp_path):
    assert "brokers.connect" not in (ROOT / "src/sgt/brokers/data_check.py").read_text().replace("sgt.brokers.connect.schwab_data``", "")
    (tmp_path / "2026-12-14_1007.json").write_text(json.dumps({"status": "no token\x1b[31m", "summary": {"status": "no token"}}))
    assert data_check.report_line("2026-12-14", tmp_path) == "Schwab data check: ran 1 time(s) today, none completed (no token?[31m)"
    (tmp_path / "2026-12-13_1007.json").write_text(json.dumps({"summary": {"status": "done", "rounds": "many"}}))          # a record not ours
    (tmp_path / "2026-12-13_1407.json").write_text(json.dumps(["a list"]))
    assert data_check.report_line("2026-12-13", tmp_path).startswith("Schwab data check (1 of 1 run(s) completed; session not confirmed open): quotes on ? of ? looks")
    (tmp_path / "2026-12-14_1407.json").write_text("{not json")
    assert data_check.report_line("2026-12-14", tmp_path) == "Schwab data check: today's record could not be read"
