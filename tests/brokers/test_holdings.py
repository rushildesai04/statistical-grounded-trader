"""What the owner's broker accounts hold, read-only, for the owner's own page (owner brief 2026-12-18 #69):

"A disabled SGT order switch does not establish that my broker accounts have no holdings. For supported connections,
show authorized read-only account and position information, with source and freshness. Where the runner cannot
access a connection, display 'unavailable' or 'local connection only', rather than empty balances or positions.
Distinguish existing broker holdings, SGT-managed positions, and whether SGT may submit orders."
"""
from __future__ import annotations

import json
import stat
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from test_connect_schwab import ACCOUNT, Schwab, http_for, signed_in, token_client
from test_runner_link import NOW, SECRETS, clients, schwab_bundle, store  # noqa: F401 - `store` is a fixture

from sgt.brokers import holdings_state, link_state
from sgt.brokers.connect import core, runner, schwab
from sgt.ops import books_page

ACCOUNTS = [
    {"securitiesAccount": {"type": "CASH", "accountNumber": ACCOUNT,
                           "currentBalances": {"cashBalance": 1500.25, "cashAvailableForTrading": 1400.0,
                                               "liquidationValue": 98765.43},      # no buyingPower / equity: a cash account
                           "positions": [
                               {"longQuantity": 12, "shortQuantity": 0, "marketValue": 8700.5, "averagePrice": 610.2,
                                "instrument": {"assetType": "EQUITY", "symbol": "SPY"}},
                               {"longQuantity": 0, "shortQuantity": 2, "marketValue": -410.0, "averagePrice": 2.1,
                                "instrument": {"assetType": "OPTION", "symbol": "SPY   270108C00711000"}}]}},
    {"securitiesAccount": {"type": "CASH", "accountNumber": "0000000077", "currentBalances": {}, "positions": []}},
]


class SchwabWith(Schwab):
    """The fake of the connection tests, answering the accounts read with ``body``."""

    def __init__(self, body, **kw):
        super().__init__(**kw)
        self.body = body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/trader/v1/accounts" and self.reads == 200:
            self.seen.append(("GET", request.url.path, {}))
            return httpx.Response(200, json=self.body)
        return super().__call__(request)


# --- the parser ---------------------------------------------------------------------------------------------------
def test_an_account_is_named_by_two_digits_and_an_absent_figure_is_not_given_never_zero():
    a, b = schwab.holdings(ACCOUNTS)
    assert a["label"] == f"account ending {ACCOUNT[-2:]}" and a["type"] == "CASH"
    assert (a["cash"], a["available"], a["value"]) == (1500.25, 1400.0, 98765.43)
    spy, call = a["positions"]
    assert spy == {"symbol": "SPY", "asset": "EQUITY", "qty": 12.0, "value": 8700.5, "avg_price": 610.2}
    assert call["symbol"] == "SPY 270108C00711000" and call["qty"] == -2.0 and call["asset"] == "OPTION"   # signed: a short is negative
    assert (b["cash"], b["available"], b["value"], b["positions"]) == (None, None, None, [])               # not given, never 0
    text = json.dumps([a, b])
    assert ACCOUNT not in text and "0000000077" not in text and "hashValue" not in text


@pytest.mark.parametrize("body", [None, {}, "x", [1, "a", {"securitiesAccount": 5}], [{"other": {}}]])
def test_a_wrong_shaped_answer_gives_no_account_and_never_raises(body):
    assert schwab.holdings(body) == []


def test_hostile_values_are_bounded_and_a_non_number_is_not_given():
    body = [{"securitiesAccount": {"type": "X" * 500, "accountNumber": {"a": 1},
                                   "currentBalances": {"cashBalance": "1500", "liquidationValue": float("inf"),
                                                       "cashAvailableForTrading": True},
                                   "positions": [{"longQuantity": "many", "marketValue": float("nan"),
                                                  "instrument": {"symbol": "<script>" + "A" * 200, "assetType": None}},
                                                 {"no": "instrument"}, 7]
                                   + [{"longQuantity": 1, "instrument": {"symbol": "T"}}] * 500}}] * 50
    got = schwab.holdings(body)
    assert len(got) == schwab.MAX_ACCOUNTS
    a = got[0]
    assert len(a["type"]) <= 20 and a["label"] == "account (ending not given)"
    assert (a["cash"], a["available"], a["value"]) == (None, None, None)
    assert len(a["positions"]) <= schwab.MAX_POSITIONS and a["more_positions"] == 503 - schwab.MAX_POSITIONS
    first = a["positions"][0]
    assert len(first["symbol"]) <= 32 and first["qty"] is None and first["value"] is None and first["asset"] == "not given"


# --- the read-only check hands them over, from the request it already makes -----------------------------------------
def test_the_check_hands_over_what_the_accounts_answer_holds_and_keeps_it_out_of_the_status():
    s, got = SchwabWith(ACCOUNTS), []
    st = schwab.verify(signed_in(), http_for(s), NOW, token_client=token_client(s), holdings_sink=got.append)
    assert st.stage == core.CONNECTED and len(got) == 1 and got[0] == schwab.holdings(ACCOUNTS)
    assert sum(1 for m, p, _ in s.seen if p == "/trader/v1/accounts") == 1          # no extra request for the page
    assert {m for m, p, _ in s.seen if p != "/v1/oauth/token"} == {"GET"}
    shown = json.dumps(st.as_dict())
    assert "8700.5" not in shown and "98765.43" not in shown and "270108C" not in shown   # printed / saved: no holding in it


def test_without_a_sink_nothing_changes_and_a_failed_read_hands_over_nothing():
    s = SchwabWith(ACCOUNTS)
    assert schwab.verify(signed_in(), http_for(s), NOW, token_client=token_client(s)).stage == core.CONNECTED
    bad, got = SchwabWith(ACCOUNTS, reads=500), []
    schwab.verify(signed_in(), http_for(bad), NOW, token_client=token_client(bad), holdings_sink=got.append)
    assert got == []


# --- the runner's snapshot file ---------------------------------------------------------------------------------------
def snapshot(tmp_path):
    return json.loads((tmp_path / link_state.STATE.parent / runner.HOLDINGS_NAME).read_text())


def test_the_scheduled_check_writes_an_owner_only_snapshot_with_source_time_and_no_identifier(store, tmp_path):  # noqa: F811
    assert store.adopt("schwab", schwab_bundle()) == ""
    runner.run(store, NOW, clients=clients(SchwabWith(ACCOUNTS)))
    path = tmp_path / link_state.STATE.parent / runner.HOLDINGS_NAME
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    text = path.read_text()
    assert not any(s in text for s in SECRETS) and "hashValue" not in text and "H" * 16 not in text
    snap = json.loads(text)
    assert set(snap["brokers"]) == {"schwab"}                       # webull: not linked, robinhood: not supported -> no entry
    e = snap["brokers"]["schwab"]
    assert e["refreshed"] is True and e["as_of"] == "2026-12-07T15:00:00+00:00" and e["source"] == schwab.HOLDINGS_SOURCE
    assert e["accounts"] == schwab.holdings(ACCOUNTS)
    # the link state the site already reads is unchanged by this: still no digit, no holding
    link_text = (tmp_path / link_state.STATE).read_text()
    assert "8700.5" not in link_text and "account ending" not in link_text


def test_a_check_that_cannot_read_keeps_the_last_read_with_its_own_time_and_says_it_was_not_refreshed(store, tmp_path):  # noqa: F811
    assert store.adopt("schwab", schwab_bundle()) == ""
    runner.run(store, NOW, clients=clients(SchwabWith(ACCOUNTS)))
    later = NOW + timedelta(hours=10)
    runner.run(store, later, clients=clients(SchwabWith(ACCOUNTS, reads=500)))
    e = snapshot(tmp_path)["brokers"]["schwab"]
    assert e["refreshed"] is False and e["as_of"] == "2026-12-07T15:00:00+00:00" and e["checked_at"].startswith("2026-12-08T01:00")
    assert e["accounts"] == schwab.holdings(ACCOUNTS) and e["why"]


def test_a_link_never_read_has_an_entry_that_says_why_and_holds_no_account(store, tmp_path):  # noqa: F811
    assert store.adopt("schwab", schwab_bundle()) == ""
    runner.run(store, NOW, clients=clients(SchwabWith(ACCOUNTS, reads=500)))
    e = snapshot(tmp_path)["brokers"]["schwab"]
    assert e["as_of"] is None and e["accounts"] == [] and e["refreshed"] is False and e["why"]


def test_a_removed_link_drops_its_snapshot_so_no_stale_copy_is_shown(store, tmp_path):  # noqa: F811
    assert store.adopt("schwab", schwab_bundle()) == ""
    runner.run(store, NOW, clients=clients(SchwabWith(ACCOUNTS)))
    assert store.forget("schwab")
    runner.run(store, NOW + timedelta(hours=1), clients=clients(SchwabWith(ACCOUNTS)))
    assert snapshot(tmp_path)["brokers"] == {}


def test_an_answer_whose_text_looks_like_an_identifier_is_not_written_and_a_large_value_is_not_mistaken_for_one(store, tmp_path):  # noqa: F811
    assert store.adopt("schwab", schwab_bundle()) == ""
    big = [{"securitiesAccount": {"type": "CASH", "accountNumber": ACCOUNT, "currentBalances": {"liquidationValue": 123456789.0},
                                  "positions": [{"longQuantity": 20000000, "marketValue": 987654321.0,
                                                 "instrument": {"assetType": "EQUITY", "symbol": "SPY"}}]}}]
    runner.run(store, NOW, clients=clients(SchwabWith(big)))
    e = snapshot(tmp_path)["brokers"]["schwab"]
    assert e["refreshed"] is True and e["accounts"][0]["value"] == 123456789.0        # eight digits of money is not a number of an account
    leak = [{"securitiesAccount": {"type": "CASH", "accountNumber": ACCOUNT, "positions": [
        {"longQuantity": 1, "instrument": {"assetType": "EQUITY", "symbol": "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"}}]}}]
    runner.run(store, NOW + timedelta(hours=1), clients=clients(SchwabWith(leak)))
    e = snapshot(tmp_path)["brokers"]["schwab"]
    assert e["accounts"] == [] and e["refreshed"] is False and "not written" in e["why"]


# --- the reader: what the page is told ----------------------------------------------------------------------------------
def links(schwab_stage=link_state.CONNECTED, order_path="off"):
    return {"written_at": NOW.isoformat(), "order_path": order_path,
            "links": {"schwab": {"stage": schwab_stage, "checked_at": NOW.isoformat()},
                      "webull": {"stage": link_state.NOT_LINKED}, "robinhood": {"stage": link_state.NOT_SUPPORTED}}}


def snap(as_of=NOW, refreshed=True, why="", accounts=None):
    return {"written_at": NOW.isoformat(), "brokers": {"schwab": {
        "source": schwab.HOLDINGS_SOURCE, "as_of": as_of.isoformat() if as_of else None, "checked_at": NOW.isoformat(),
        "refreshed": refreshed, "why": why, "accounts": schwab.holdings(ACCOUNTS) if accounts is None else accounts}}}


def by_broker(rows):
    return {r["broker"]: r for r in rows}


def test_a_read_account_shows_its_holdings_source_and_time_and_the_others_say_why_they_are_not_shown():
    r = by_broker(holdings_state.rows(snap(), links(), NOW + timedelta(hours=2), {"SPY": 3}))
    s = r["schwab"]
    assert s["access"] == holdings_state.READ and s["current"] is True and s["why"] == ""
    assert s["source"] == schwab.HOLDINGS_SOURCE and s["as_of"] == "Mon 12-07 10:00 ET" and s["age_hours"] == 2.0
    spy = s["accounts"][0]["positions"][0]
    assert (spy["symbol"], spy["qty"], spy["sgt_qty"]) == ("SPY", 12.0, 3.0)          # the broker's figure, with ours beside it
    assert s["accounts"][0]["positions"][1]["sgt_qty"] == 0.0
    assert s["accounts"][1]["cash"] is None and s["accounts"][1]["positions"] == []   # not given stays not given
    assert r["robinhood"]["access"] == holdings_state.LOCAL_ONLY and "not zero" in r["robinhood"]["why"]
    assert r["webull"]["access"] == holdings_state.NOT_LINKED and "not zero" in r["webull"]["why"]
    assert r["robinhood"]["accounts"] == [] and r["webull"]["accounts"] == []


def test_an_old_or_unrefreshed_read_is_shown_with_its_age_and_marked_not_current():
    old = by_broker(holdings_state.rows(snap(), links(), NOW + timedelta(hours=31)))["schwab"]
    assert old["current"] is False and old["why"].startswith("NOT CURRENT") and old["accounts"]
    failed = by_broker(holdings_state.rows(snap(refreshed=False, why="expired: the sign-in lapsed"), links(link_state.EXPIRED),
                                           NOW + timedelta(hours=1)))["schwab"]
    assert failed["current"] is False and "expired" in failed["why"] and failed["as_of"] == "Mon 12-07 10:00 ET"


def test_a_connected_link_with_no_read_yet_is_unavailable_never_an_empty_account():
    for snapshot_ in ({}, {"brokers": {}}, snap(as_of=None, refreshed=False, why="could not be verified: outage", accounts=[])):
        s = by_broker(holdings_state.rows(snapshot_, links(), NOW))["schwab"]
        assert s["access"] == holdings_state.UNAVAILABLE and s["accounts"] == [] and s["why"]
    assert "not zero" in by_broker(holdings_state.rows({}, links(), NOW))["schwab"]["why"]


def test_whether_sgt_may_submit_orders_is_said_per_broker_from_the_switch():
    off = by_broker(holdings_state.rows(snap(), links(), NOW))
    assert off["schwab"]["orders"].startswith("no: the real-order switch is off") and off["schwab"]["orders_on"] is False
    assert off["robinhood"]["orders"] == off["webull"]["orders"] == "no: SGT has no order path for this broker"
    on = by_broker(holdings_state.rows(snap(), links(order_path="on"), NOW))
    assert on["schwab"]["orders"].startswith("YES") and on["schwab"]["orders_on"] is True
    assert on["robinhood"]["orders_on"] is False                   # a switch for one broker opens no path at another


def test_the_snapshot_file_is_read_as_hostile_bytes(tmp_path):
    p = tmp_path / "holdings.json"
    assert holdings_state.read(p) == {}
    for raw in ("not json", "[]", '{"brokers": 5}', "x" * (holdings_state.MAX_BYTES + 1)):
        p.write_text(raw)
        assert holdings_state.read(p) == {}
    hostile = {"brokers": {"schwab": {"as_of": NOW.isoformat(), "refreshed": True, "source": "s" * 999, "accounts": [
        {"label": "<b>" + "9" * 400, "type": 7, "cash": "100", "value": float("1e300"), "more_positions": -4,
         "positions": [{"symbol": "\x00\x1b[31mSPY", "qty": "12", "value": True}, "junk"] + [{"symbol": "T"}] * 400}, "junk"] * 30}}}
    s = by_broker(holdings_state.rows(hostile, links(), NOW))["schwab"]
    assert len(s["source"]) <= 120 and len(s["accounts"]) <= holdings_state.MAX_ACCOUNTS
    a = s["accounts"][0]
    assert len(a["label"]) <= 40 and a["cash"] is None and a["value"] is None and len(a["positions"]) <= holdings_state.MAX_POSITIONS
    assert a["positions"][0]["symbol"].isprintable() and a["positions"][0]["qty"] is None and a["positions"][0]["value"] is None
    naive = {"brokers": {"schwab": {"as_of": "2026-12-07T15:00:00", "refreshed": True, "accounts": []}}}
    assert by_broker(holdings_state.rows(naive, links(), NOW))["schwab"]["access"] == holdings_state.UNAVAILABLE   # a time with no zone is no time


# --- the page -------------------------------------------------------------------------------------------------------------
def test_the_page_carries_the_broker_accounts_beside_what_sgt_itself_holds(tmp_path):
    folder = tmp_path / "brokers"
    folder.mkdir()
    (folder / "holdings.json").write_text(json.dumps(snap()))
    (folder / "runner_link.json").write_text(json.dumps(links()))
    now = NOW + timedelta(hours=1)
    got = books_page.broker_accounts(now, tmp_path, {"none": False, "positions": [{"strategy": "tom", "symbol": "SPY", "qty": 2}]})
    s = by_broker(got["rows"])["schwab"]
    assert s["accounts"][0]["positions"][0]["sgt_qty"] == 2.0 and "error" not in got
    empty = books_page.broker_accounts(now, tmp_path / "nowhere", None)       # no files: every broker still has a row that says why
    assert {r["access"] for r in empty["rows"]} <= {holdings_state.NOT_LINKED, holdings_state.UNAVAILABLE, holdings_state.LOCAL_ONLY}
    assert all(r["accounts"] == [] and r["why"] for r in empty["rows"])


def test_the_template_names_the_three_things_apart_and_prints_not_given_for_a_missing_figure():
    js = books_page.TEMPLATE.read_text()
    for words in ("SGT-managed positions (opened by this system)", "Broker accounts as this server last read them (read-only)",
                  "May SGT submit orders here: ", '"not given"', "Of which SGT-managed", "Qty at the broker"):
        assert words in js, words
    assert "DATA.broker_accounts" in js


def test_a_failing_reader_is_named_on_the_page_and_never_stops_it(tmp_path, monkeypatch):
    monkeypatch.setattr(holdings_state, "rows", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    got = books_page.broker_accounts(datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc), tmp_path, None)
    assert got == {"rows": [], "error": "the broker accounts could not be read for this build"}
