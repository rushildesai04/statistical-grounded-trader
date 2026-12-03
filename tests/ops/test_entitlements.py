"""Entitlement checks (src/sgt/ops/entitlements.py): the three feeds are judged apart; a refusal is "no", an answer
that cannot show it is "unknown" and never a pass; only GETs; the locate request endpoint is never called."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sgt.ops import entitlements as en

NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def get(self, base, path, **params):
        self.calls.append((base, path, params))
        for (b, p, feed), reply in self.answers.items():
            if (b, p) == (base, path) and (feed is None or params.get("feed") == feed):
                return reply(params) if callable(reply) else reply
        return 0, None


def quote(age_s, bid=100.0, ask=100.1):
    return {"bp": bid, "ap": ask, "t": (NOW - timedelta(seconds=age_s)).isoformat().replace("+00:00", "Z")}


def test_today_free_plan_every_paid_feed_is_no_and_nothing_reads_as_a_pass():
    """As measured on the runner on 2026-12-02: recent full-tape stock data 403, option exchange feed 403, locate
    quotes 404 on paper keys."""
    api = Fake({("data", "/v2/stocks/quotes/latest", "sip"): (403, None),
                ("data", "/v2/stocks/trades/latest", "sip"): (403, None),
                ("data", "/v2/stocks/bars", "sip"): (403, None),
                ("trading", "/v2/options/contracts", None): (200, {"option_contracts": [{"symbol": "AAPL261218C00250000"}]}),
                ("data", "/v1beta1/options/quotes/latest", "opra"): (403, None),
                ("data", "/v1beta1/options/trades/latest", "opra"): (403, None),
                ("trading", "/v1/locates/quotes", None): (404, None)})
    lines = en.report(api, ["AAPL", "MSFT"], NOW)
    assert len(lines) == 7 and all(x.startswith("NO ") for x in lines)
    assert "not available in paper trading" in lines[-1]
    assert all(base in ("data", "trading") for base, _p, _q in api.calls) and len(api.calls) == 8
    assert not any(path == "/v1/locates" for _b, path, _q in api.calls)          # the request endpoint: never


def test_an_entitled_feed_is_yes_with_its_age_and_the_usable_count_is_counted_not_assumed():
    names = ["AAPL", "MSFT", "JPM", "WMT"]
    quotes = {"AAPL": quote(1), "MSFT": quote(2), "JPM": quote(30), "WMT": quote(1, bid=100.0, ask=103.0)}
    api = Fake({("data", "/v2/stocks/quotes/latest", "sip"): (200, {"quotes": quotes}),
                ("data", "/v2/stocks/trades/latest", "sip"): (200, {"trades": {"AAPL": {"t": "x"}}}),
                ("data", "/v2/stocks/bars", "sip"): (200, {"bars": {}}),                 # outside the session: empty
                ("trading", "/v2/options/contracts", None): (200, {"option_contracts": [{"symbol": "C1"}]}),
                ("data", "/v1beta1/options/quotes/latest", "opra"): (200, {"quotes": {"C1": quote(3)}}),
                ("data", "/v1beta1/options/trades/latest", "opra"): (0, None),
                ("trading", "/v1/locates/quotes", None): (200, {"quotes": [], "errors": []})})
    lines = en.report(api, names, NOW)
    assert lines[0] == "YES     stock full tape: latest quote: newest quote 1.0 s old"
    assert lines[2] == "UNKNOWN stock full tape: bars under 15 minutes old: served, empty"
    assert lines[3] == "YES     stock full tape: usable quotes across the model names: 2 of 4 names with a usable " \
                       "quote (in session only)"                                           # one stale, one wide
    assert lines[4] == "YES     option exchange feed: latest quote: 3 s old" and "100" not in lines[4]   # no price
    assert lines[5].startswith("UNKNOWN option exchange feed: latest trade")
    assert lines[6] == "YES     short locate quotes: served"


def test_no_contract_to_ask_about_is_unknown_not_no():
    api = Fake({("trading", "/v2/options/contracts", None): (200, {"option_contracts": []})})
    assert en.option_feed(api, NOW) == [("option exchange feed", en.UNKNOWN,
                                         "no contract to ask about (contract list HTTP 200)")]
