"""Broker connections, Webull and Robinhood, the one command, and the isolation of the whole package (2026-12-04)."""
from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from sgt.brokers.connect import callback as cb
from sgt.brokers.connect import core, robinhood, webull
from sgt.brokers.connect.core import MemorySecrets
from sgt.brokers.webull_client import PROD_HOST, SANDBOX_HOST, WebullClient

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
KEYS = {"webull_app_key": "WK" * 16, "webull_app_secret": "WS" * 16}
SANDBOX_KEYS = {"webull_sandbox_app_key": "PK" * 16, "webull_sandbox_app_secret": "PS" * 16}
TOKEN = "T" * 48


class Webull:
    """Webull's side: which host was asked, with which key, and a script for the token's status."""

    def __init__(self, statuses=("PENDING", "NORMAL"), auth=200, snapshot=200, reads=200, why=None):
        self.statuses, self.auth, self.snap, self.reads, self.seen, self.why = list(statuses), auth, snapshot, reads, [], why or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append((request.method, request.url.host, request.url.path, request.headers.get("x-app-key"),
                          request.headers.get("x-access-token")))
        if self.auth != 200:
            return httpx.Response(self.auth, json=self.why)
        path = request.url.path
        if path in (webull.P_CREATE, webull.P_CHECK):
            return httpx.Response(200, json={"token": TOKEN, "expires": 1797000000000, "status": self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]})
        if request.method != "GET":
            return httpx.Response(405)
        if path == "/market-data/stocks/snapshots/list":
            return httpx.Response(self.snap, json=[{"symbol": "AAPL"}] if self.snap == 200 else {"message": "no subscription"})
        if self.reads != 200:
            return httpx.Response(self.reads, json={})
        if path == "/trading/accounts/list":
            return httpx.Response(200, json=[{"account_id": "ACC123456789"}])
        return httpx.Response(200, json={"ok": True})


def factory_for(server):
    def make(**kw):
        return WebullClient(**kw, http_client=httpx.AsyncClient(transport=httpx.MockTransport(server)))
    return make


async def no_sleep(_s):
    return None


def test_webull_stages_and_the_token_is_stored_only_when_webull_marks_it_normal():
    assert webull.status(MemorySecrets(), NOW).stage == core.NEEDS_APP
    assert "one of the two" in webull.status(MemorySecrets({"webull_app_key": "x" * 8}), NOW).detail
    assert webull.status(MemorySecrets(KEYS), NOW).stage == core.NEEDS_LOGIN
    store, server, said, typed = MemorySecrets(), Webull(("PENDING", "PENDING", "NORMAL")), [], ["WK" * 16, "WS" * 16]
    ok = webull.connect(store, ask=lambda p: typed.pop(0), say=said.append, factory=factory_for(server), sleep=no_sleep)
    assert ok and store.get("webull_access_token") == TOKEN and store.get("webull_token_expires") == "1797000000000"
    assert [p for _m, _h, p, _k, _t in server.seen] == [webull.P_CREATE, webull.P_CHECK, webull.P_CHECK]
    assert all(h == PROD_HOST for _m, h, _p, _k, _t in server.seen)
    text = " ".join(said)
    assert "OpenAPI Notifications -> the newest message -> Check Now -> Authorize" in text and TOKEN not in text and "WS" * 16 not in text
    assert webull.status(store, NOW).stage == core.CONNECTED
    late = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert webull.status(MemorySecrets({**KEYS, "webull_access_token": TOKEN, "webull_token_expires": "1797000000000"}), late).stage == core.EXPIRED


def test_the_tokens_expiry_is_stored_under_either_name_webull_gives_it():
    """Webull's FAQ (read 2026-12-06) names the expiry ``expires_at``; its SDK reads ``expires``. With only the first
    in the answer the date used to be stored empty, so the token's end was never known."""
    class Renamed(Webull):
        def __call__(self, request):
            r = super().__call__(request)
            if request.url.path in (webull.P_CREATE, webull.P_CHECK) and r.status_code == 200:
                body = r.json()
                body["expires_at"] = body.pop("expires")
                return httpx.Response(200, json=body)
            return r
    store = MemorySecrets()
    typed = ["WK" * 16, "WS" * 16]
    assert webull.connect(store, ask=lambda p: typed.pop(0), say=lambda t: None, factory=factory_for(Renamed(("PENDING", "NORMAL"))), sleep=no_sleep)
    assert store.get("webull_token_expires") == "1797000000000" and webull.status(store, NOW).expires_at is not None


@pytest.mark.parametrize("statuses,words", [(("PENDING", "EXPIRED"), "was not approved (Webull says: EXPIRED)"),
                                            (("PENDING",), "was not approved (Webull says: PENDING)")])
def test_a_token_nobody_approved_is_not_stored(statuses, words):
    store, said = MemorySecrets(KEYS), []
    ok = webull.connect(store, ask=lambda p: "", say=said.append, factory=factory_for(Webull(statuses)), sleep=no_sleep, approve_s=15)
    assert not ok and store.get("webull_access_token") is None and words in " ".join(said)


def test_wrong_keys_and_an_outage_are_told_apart_and_store_nothing_more():
    store, said = MemorySecrets(KEYS), []
    assert not webull.connect(store, ask=lambda p: "", say=said.append, factory=factory_for(Webull(auth=401)), sleep=no_sleep)
    assert "refused the app key or secret" in said[-1] and store.get("webull_access_token") is None
    assert not webull.connect(store, ask=lambda p: "", say=said.append, factory=factory_for(Webull(auth=503)), sleep=no_sleep)
    assert "not reachable right now" in said[-1]
    st = webull.verify(MemorySecrets({**KEYS, "webull_access_token": TOKEN}), NOW, factory=factory_for(Webull(auth=429)))
    assert st.stage == core.CONNECTED and st.capabilities == {"checked": "not verified"}          # a rate limit is not a refusal
    st = webull.verify(MemorySecrets({**KEYS, "webull_access_token": TOKEN}), NOW, factory=factory_for(Webull(auth=401)))
    assert st.stage == core.REFUSED and "connect webull" in st.next_action                        # revoked or reset key


def test_webull_verify_is_read_only_names_what_is_missing_and_never_mixes_sandbox_and_live_keys():
    store = MemorySecrets({**KEYS, **SANDBOX_KEYS, "webull_access_token": TOKEN})
    live = Webull(snapshot=403)
    st = webull.verify(store, NOW, factory=factory_for(live))
    assert st.stage == core.CONNECTED and st.environment == "live"
    assert st.capabilities["account identity"] == "yes: 1 account(s) answered (ids not shown)"
    assert st.capabilities["positions and balances"] == "yes: balance and positions served"
    assert st.capabilities["market data"].startswith("unavailable: refused") and "Nasdaq Basic" in st.capabilities["market data"]
    assert st.capabilities["shortable / locate"].startswith("unavailable") and "refuses place, replace and cancel" in st.capabilities["orders"]
    assert all(m == "GET" and h == PROD_HOST and k == "WK" * 16 and t == TOKEN for m, h, _p, k, t in live.seen)
    paper = Webull()
    st = webull.verify(store, NOW, sandbox=True, factory=factory_for(paper))
    assert st.environment.startswith("sandbox") and "15 minutes delayed" in st.capabilities["market data"]
    assert all(h == SANDBOX_HOST and k == "PK" * 16 and t is None for _m, h, _p, k, t in paper.seen)   # never the live key or token
    assert "ACC123456789" not in json.dumps(st.capabilities)
    c = factory_for(Webull())(app_key="a", app_secret="b", sandbox=False, orders="none")
    with pytest.raises(Exception, match="switched off"):
        asyncio.run(c.call("POST", "/trading/orders/place", body={}))


def test_a_webull_refusal_carries_webulls_own_reason_and_is_a_state_never_a_traceback():
    # 2026-12-13: a 401 that says only "refused" cannot tell a production key pasted at the paper prompt from a bad
    # signature. Webull's reason is shown (bounded, printable, the key replaced); no token is created in the sandbox
    store = MemorySecrets(dict(SANDBOX_KEYS))
    paper = Webull(auth=401, why={"error_code": "INVALID_APP_KEY", "message": "app key " + "PK" * 16})
    st = webull.verify(store, NOW, sandbox=True, factory=factory_for(paper))
    assert st.stage == core.REFUSED and "Webull says: INVALID_APP_KEY: app key <hidden>" in st.detail and "PK" * 16 not in st.detail
    assert "paperTrade" in st.next_action and "disconnect webull --sandbox" in st.next_action
    assert [(m, p) for m, _h, p, _k, _t in paper.seen] == [("GET", "/trading/accounts/list")] and set(store.values) == set(SANDBOX_KEYS)
    st = webull.verify(store, NOW, sandbox=True, factory=factory_for(Webull(auth=403, why={"message": "bad\x1b[31m signature"})))
    assert st.stage == core.REFUSED and "\x1b" not in st.detail and "signature" in st.detail
    # an answer that is neither served nor an authorization refusal (Webull's 417): said with its reason, not raised
    st = webull.verify(store, NOW, sandbox=True, factory=factory_for(Webull(reads=417)))
    assert st.stage == core.REFUSED and "did not serve the account list: HTTP 417" in st.detail and "verify webull --sandbox" in st.next_action
    live = Webull(auth=401)
    st = webull.verify(MemorySecrets({**KEYS, "webull_access_token": TOKEN}), NOW, factory=factory_for(live))
    assert st.stage == core.REFUSED and st.next_action == "Run: broker_setup.py connect webull" and len(live.seen) == 1
    st = webull.verify(MemorySecrets({**KEYS, "webull_access_token": TOKEN}), NOW, factory=factory_for(Webull(reads=417)))
    assert st.stage == core.REFUSED and "HTTP 417" in st.detail


def test_webull_disconnect_keeps_or_forgets_the_app_as_asked():
    store = MemorySecrets({**KEYS, **SANDBOX_KEYS, "webull_access_token": TOKEN, "webull_token_expires": "1"})
    webull.disconnect(store)
    assert set(store.values) == set(KEYS) | set(SANDBOX_KEYS)
    webull.disconnect(store, sandbox=True)
    assert set(store.values) == set(KEYS)
    webull.disconnect(store, forget_app=True)
    assert store.values == {}


# --- Robinhood: the published agent endpoint ---------------------------------------------------------------------------

META = {"authorization_endpoint": "https://robinhood.com/oauth", "token_endpoint": "https://api.robinhood.com/oauth2/token/",
        "registration_endpoint": "https://agent.robinhood.com/oauth/trading/register", "code_challenge_methods_supported": ["S256"],
        "grant_types_supported": ["authorization_code", "refresh_token"], "issuer": robinhood.RESOURCE}
RO = {"readOnlyHint": True}
NEEDS = {"type": "object", "required": ["account_number"]}
# the shape the real endpoint listed at the first sign-in (2026-12-13): the account list takes no argument, the
# portfolio and position reads require the account number
TOOLS = [{"name": "get_accounts", "inputSchema": {"type": "object"}, "annotations": RO},
         {"name": "get_portfolio", "inputSchema": NEEDS, "annotations": RO},
         {"name": "get_equity_positions", "inputSchema": NEEDS, "annotations": RO},
         {"name": "get_equity_quotes", "inputSchema": {"type": "object", "required": ["symbols"]}, "annotations": RO},
         {"name": "get_option_chains", "inputSchema": {"type": "object", "required": ["symbol"]}, "annotations": RO},
         {"name": "get_option_positions", "inputSchema": NEEDS, "annotations": RO},
         # a name that LOOKS like a read, marked read-only by the server, needing no argument: still never called
         {"name": "get_and_cancel_open_orders", "inputSchema": {"type": "object"}, "annotations": RO},
         {"name": "place_equity_order", "inputSchema": {"type": "object", "required": ["symbol"]}},
         {"name": "\x1b[31mevil name", "inputSchema": "junk"}, "not a tool", {"name": 7}]
ACCOUNTS = [{"account_number": "555666777", "agentic_allowed": False, "deactivated": False},
            {"account_number": "888999042", "agentic_allowed": True, "deactivated": False},
            {"account_number": "111222333", "agentic_allowed": False, "deactivated": True},
            {"account_number": "12 34; cancel_order", "agentic_allowed": True}, {"account_number": 7}, "not an account"]


class Robinhood:
    def __init__(self, meta=None, register=201, token=200, refresh=True, mcp=200, sse=False, tools=None, accounts=None, fail=(), plain=None):
        self.plain = plain
        self.meta, self.register, self.token, self.refresh, self.mcp, self.sse, self.seen = meta or META, register, token, refresh, mcp, sse, []
        self.tools, self.accounts, self.fail = TOOLS if tools is None else tools, ACCOUNTS if accounts is None else accounts, fail

    def call(self, params: dict) -> dict:
        name, args = params.get("name"), params.get("arguments") or {}
        known = [a["account_number"] for a in self.accounts if isinstance(a, dict)]
        if name in self.fail or (name != "get_accounts" and args.get("account_number") not in known):
            return {"isError": True, "content": [{"type": "text", "text": "account_number is required"}]}
        got = ({"data": {"accounts": self.accounts}, "guide": "x"} if name == "get_accounts" else
               {"data": {"total_value": "98765.43", "positions": [{"symbol": "ZZZQ", "quantity": "7"}]}, "guide": "x"})
        # the protocol may carry the answer either way: the event-stream variant here sends the text form only
        return {"content": [{"type": "text", "text": json.dumps(got)}], **({} if self.sse else {"structuredContent": got})}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        body = request.content.decode()
        self.seen.append((request.method, url, body))
        if url == robinhood.META:
            return httpx.Response(200, json=self.meta)
        if url == META["registration_endpoint"]:
            return httpx.Response(self.register, json={"client_id": "client-abc"} if self.register in (200, 201) else {})
        if url == META["token_endpoint"]:
            if self.token != 200:
                return httpx.Response(self.token, json={"error": "invalid_grant"})
            out = {"access_token": "RA" * 30, "token_type": "Bearer"}
            if self.refresh:
                out["refresh_token"] = "RR" * 30
            return httpx.Response(200, json=out)
        if url == robinhood.RESOURCE:
            if self.plain is not None:                    # a refusal that is not JSON and repeats what it was sent
                return httpx.Response(self.mcp, text=self.plain + request.headers.get("authorization", ""))
            if self.mcp != 200 or request.headers.get("authorization") != "Bearer " + "RA" * 30:
                return httpx.Response(self.mcp if self.mcp != 200 else 401, json={"error": {"message": "slow down\x1b[31m"}})
            msg = json.loads(body)
            result = {"initialize": {"serverInfo": {"name": "rh"}}, "tools/list": {"tools": self.tools},
                      "tools/call": self.call(msg.get("params") or {}) if msg["method"] == "tools/call" else {}}.get(msg["method"], {})
            payload = {"jsonrpc": "2.0", "id": msg.get("id"), "result": result}
            if self.sse:
                return httpx.Response(200, text="event: message\ndata: " + json.dumps(payload) + "\n\n",
                                      headers={"content-type": "text/event-stream", "mcp-session-id": "sess-1"})
            return httpx.Response(200, json=payload, headers={"mcp-session-id": "sess-1"})
        return httpx.Response(404)


def wire_for(server) -> robinhood.Wire:
    return robinhood.Wire(httpx.Client(transport=httpx.MockTransport(server)))


def sign_in(server, store, redirect_code="CODE9"):
    said, opened = [], []

    def wait(redirect, state, on_ready=None, **k):
        on_ready()
        q = parse_qs(urlparse(opened[-1]).query)
        assert q["state"] == [state] and q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == [redirect]
        return cb.Result(redirect_code, "received") if redirect_code else cb.Result(None, "no sign-in arrived within 300 s")
    token = robinhood.connect(store, wire_for(server), say=said.append, open_browser=opened.append, wait=wait, port=lambda: 54321, now=NOW)
    return token, said, opened


def test_robinhood_sign_in_registers_once_uses_pkce_and_keeps_only_the_renewable_sign_in():
    store, server = MemorySecrets(), Robinhood()
    token, said, opened = sign_in(server, store)
    assert token == "RA" * 30 and store.get("robinhood_refresh_token") == "RR" * 30 and store.get("robinhood_client_id") == "client-abc"
    assert store.get("robinhood_redirect_uri") == "http://127.0.0.1:54321/callback" and "robinhood_access_token" not in store.values
    assert opened[0].startswith("https://robinhood.com/oauth?") and "RA" * 30 not in " ".join(said) and "RR" * 30 not in " ".join(said)
    form = parse_qs(server.seen[-1][2])
    assert form["grant_type"] == ["authorization_code"] and form["code"] == ["CODE9"] and len(form["code_verifier"][0]) >= 43
    assert robinhood.challenge(form["code_verifier"][0]) == parse_qs(urlparse(opened[0]).query)["code_challenge"][0]
    before = len([1 for _m, u, _b in server.seen if u == META["registration_endpoint"]])
    sign_in(server, store)
    assert len([1 for _m, u, _b in server.seen if u == META["registration_endpoint"]]) == before       # registered once
    assert robinhood.status(store, NOW).stage == core.CONNECTED


@pytest.mark.parametrize("kw,words", [({"register": 403}, "did not register this client"), ({"token": 400}, "did not complete the sign-in"),
                                      ({"meta": {**META, "token_endpoint": "https://evil.example/token"}}, "not on robinhood.com"),
                                      ({"meta": {**META, "code_challenge_methods_supported": ["plain"]}}, "no longer offers the PKCE method")])
def test_robinhood_sign_in_that_cannot_complete_stores_no_sign_in_and_never_talks_to_another_host(kw, words):
    store, server = MemorySecrets(), Robinhood(**kw)
    token, said, _o = sign_in(server, store)
    assert token is None and store.get("robinhood_refresh_token") is None and words in " ".join(said)
    assert all("evil.example" not in u for _m, u, _b in server.seen)
    token, said, _o = sign_in(Robinhood(), MemorySecrets(), redirect_code=None)                          # interrupted
    assert token is None and "No sign-in was received" in " ".join(said)


def test_robinhood_registration_needs_no_person_is_done_once_and_a_refusal_says_robinhoods_own_reason():
    # 2026-12-13: the step before the owner's browser (metadata + public-client registration) stands alone
    store, server, said = MemorySecrets(), Robinhood(), []
    assert robinhood.register(store, wire_for(server), say=said.append, port=lambda: 54321) == "http://127.0.0.1:54321/callback"
    assert store.values == {"robinhood_client_id": "client-abc", "robinhood_redirect_uri": "http://127.0.0.1:54321/callback"}
    sent = json.loads([b for _m, u, b in server.seen if u == META["registration_endpoint"]][0])
    assert sent["token_endpoint_auth_method"] == "none" and sent["redirect_uris"] == ["http://127.0.0.1:54321/callback"]
    assert robinhood.register(store, wire_for(server), say=said.append, port=lambda: 1) == "http://127.0.0.1:54321/callback"
    assert len([1 for _m, u, _b in server.seen if u == META["registration_endpoint"]]) == 1 and said == []
    assert robinhood.status(store, NOW).stage == core.NEEDS_LOGIN                    # registered is not signed in
    token, said, _o = sign_in(Robinhood(token=400), MemorySecrets())
    assert token is None and "(HTTP 400; Robinhood says: invalid_grant)" in " ".join(said)
    assert robinhood._why({"error": "bad\x1b[31m", "error_description": "x" * 500}).count("x") < 130
    assert "\x1b" not in robinhood._why({"error": "bad\x1b[31m"}) and robinhood._why({"error": 7}) == "" and robinhood._why(None) == ""
    assert robinhood._why({"detail": "Forbidden"}) == "; Robinhood says: Forbidden" and robinhood._why("<html>denied") == "; Robinhood says: <html>denied"


@pytest.mark.parametrize("sse", [False, True])
def test_robinhood_verify_calls_read_tools_only_and_says_what_exists(sse, tmp_path):
    store = MemorySecrets({"robinhood_client_id": "client-abc", "robinhood_redirect_uri": "http://127.0.0.1:54321/callback",
                           "robinhood_refresh_token": "RR" * 30, "robinhood_token_issued_at": NOW.isoformat()})
    server = Robinhood(sse=sse)
    st = robinhood.verify(store, wire_for(server), now=NOW)
    caps = st.capabilities
    # three accounts read back (the two whose "number" is not a plain one are never counted or sent); last two characters only
    assert st.stage == core.CONNECTED and caps["account identity"] == (
        "yes: 3 account(s) answered, ending in 33, 42, 77; Robinhood marks 1 of them open to agent trading (ending in 42); "
        "this sign-in can read the others too")
    assert caps["positions and balances"] == (
        "yes: get_portfolio answered for 2 of 2 account(s); get_equity_positions answered for 2 of 2 account(s); "
        "get_option_positions answered for 2 of 2 account(s); 1 other account(s) not asked (deactivated, or past the first 6); "
        "no value is kept or shown")
    assert "get_equity_quotes" in caps["market data"] and "get_option_chains" in caps["options data"]
    assert caps["shortable / locate"].startswith("unavailable")
    assert caps["tools listed"] == "7 named get_*, 1 other, 3 with an unreadable name"
    assert "1 other tool(s) exist on the endpoint and the request guard refuses them" in caps["orders"]
    assert "not read-only (Robinhood offers one scope)" in caps["orders"] and "\x1b" not in json.dumps(caps)
    called = [(json.loads(b)["params"]["name"], json.loads(b)["params"]["arguments"]) for m, u, b in server.seen
              if u == robinhood.RESOURCE and json.loads(b)["method"] == "tools/call"]
    # the reviewed names only (not the look-alike); the one argument is a number the endpoint itself listed; the
    # deactivated account and the two that are not plain numbers are never asked about
    assert called == [("get_accounts", {})] + [(n, {"account_number": a}) for n in robinhood.NEEDS_ACCOUNT for a in ("555666777", "888999042")]
    shown = json.dumps(caps) + json.dumps(st.detail)
    assert not any(x in shown for x in ("555666777", "888999042", "111222333", "98765.43", "ZZZQ", "cancel_order", "RA" * 30))
    core.save_capabilities("robinhood", caps, tmp_path, NOW)


def test_the_robinhood_guard_refuses_a_trading_tool_and_any_other_address_before_sending():
    server = Robinhood()
    w = wire_for(server)
    assert w.discover() == ""
    for body in ({"method": "tools/call", "params": {"name": "place_equity_order", "arguments": {}}},
                 {"method": "tools/call", "params": {"name": "get_and_cancel_open_orders", "arguments": {}}},   # a prefix is not trust
                 {"method": "tools/call", "params": {"name": "get_portfolio", "arguments": {"cancel": True}}},  # no other argument, ever
                 {"method": "tools/call", "params": {"name": "get_portfolio", "arguments": {"account_number": "555666777"}}},  # not listed yet
                 {"method": "tools/call", "params": "get_portfolio"},
                 {"method": "tools/call", "params": {"name": "cancel_order"}}, {"method": "resources/write"}):
        with pytest.raises(robinhood.Refused):
            w.post(robinhood.RESOURCE, body=body)
    with pytest.raises(robinhood.Refused):
        w.post("https://api.robinhood.com/orders/", body={})
    assert all(m == "GET" for m, _u, _b in server.seen)                                  # nothing but the metadata went out


def test_the_only_argument_ever_sent_to_robinhood_is_an_account_number_its_own_list_returned():
    server = Robinhood()
    w = wire_for(server)
    assert w.discover() == ""
    code, out, _h = w.post(robinhood.RESOURCE, body={"method": "tools/call", "params": {"name": "get_accounts", "arguments": {}}},
                           headers={"Authorization": "Bearer " + "RA" * 30})
    assert code == 200 and [a["account_number"] for a in robinhood.account_rows(out)] == ["555666777", "888999042", "111222333"]
    sent = len(server.seen)
    ok = {"method": "tools/call", "params": {"name": "get_portfolio", "arguments": {"account_number": "888999042"}}}
    assert w.post(robinhood.RESOURCE, body=ok, headers={"Authorization": "Bearer " + "RA" * 30})[0] == 200 and len(server.seen) == sent + 1
    for name, args in (("get_portfolio", {"account_number": "000000000"}),                    # a number the list did not return
                       ("get_portfolio", {"account_number": "12 34; cancel_order"}),          # listed, but not a plain number
                       ("get_portfolio", {"account_number": "888999042", "cancel": True}),    # one argument, never two
                       ("get_portfolio", {"account_number": ["888999042"]}), ("get_portfolio", {"symbol": "888999042"}),
                       ("get_accounts", {"account_number": "888999042"}),                     # the list itself takes none
                       ("get_equity_quotes", {"account_number": "888999042"}),                # read-only at the broker, not reviewed here
                       ("place_equity_order", {"account_number": "888999042"}), ("get_and_cancel_open_orders", {"account_number": "888999042"})):
        with pytest.raises(robinhood.Refused):
            w.post(robinhood.RESOURCE, body={"method": "tools/call", "params": {"name": name, "arguments": args}})
    assert len(server.seen) == sent + 1
    for body in ([ok], [], None, "tools/call"):                 # a batch, or anything that is not one request: refused, not sent
        with pytest.raises(robinhood.Refused):
            w.post(robinhood.RESOURCE, body=body)
    with pytest.raises(robinhood.Refused):
        w.post(robinhood.RESOURCE, form={"method": "tools/call"})
    extra = {"method": "tools/call", "params": {"name": "get_portfolio", "arguments": {"account_number": "888999042"}, "confirm": True, "_meta": {"x": 1}}}
    assert w.post(robinhood.RESOURCE, body=extra, headers={"Authorization": "Bearer " + "RA" * 30})[0] == 200
    assert json.loads(server.seen[-1][2])["params"] == {"name": "get_portfolio", "arguments": {"account_number": "888999042"}}   # only the checked fields go out
    sent = len(server.seen) - 1
    w2 = wire_for(server)                                    # what one connection was told does not carry to another
    assert w2.discover() == ""
    with pytest.raises(robinhood.Refused):
        w2.post(robinhood.RESOURCE, body=ok)
    assert not hasattr(w, "accounts") and not [n for n in vars(robinhood.Wire) if "learn" in n or "allow_account" in n]


@pytest.mark.parametrize("kw,identity,balances", [
    ({"tools": [t for t in TOOLS if not (isinstance(t, dict) and t.get("name") == "get_accounts")]},
     "the account list (get_accounts) is not offered AND marked read-only", "not verified (no account to ask about)"),
    ({"tools": [{"name": "get_accounts", "inputSchema": {"type": "object"}}] + TOOLS[1:]},           # offered, not marked read-only
     "the account list (get_accounts) is not offered AND marked read-only", "not verified (no account to ask about)"),
    ({"tools": [{"name": "get_accounts", "inputSchema": {"type": "object", "required": ["confirm"]}, "annotations": RO}] + TOOLS[1:]},
     "the account list (get_accounts) is not offered AND marked read-only", "not verified (no account to ask about)"),
    ({"fail": ("get_accounts",)}, "the account list (get_accounts) was asked and did not answer", "not verified (no account to ask about)"),
    ({"accounts": [{"account_number": "x; y"}] * 400}, "answered with no account this check can read back", "not verified (no account to ask about)"),
    ({"fail": robinhood.NEEDS_ACCOUNT}, "yes: 3 account(s) answered", "not verified: asked for 2 account(s), none answered"),
    ({"fail": ("get_portfolio",)}, "yes: 3 account(s) answered", "partly: get_portfolio answered for 0 of 2 account(s); get_equity_positions answered for 2 of 2"),
    ({"tools": [TOOLS[0], {"name": "get_portfolio", "inputSchema": {"type": "object", "required": ["account_number", "confirm"]}, "annotations": RO},
                {"name": "get_equity_positions", "inputSchema": NEEDS, "annotations": {"readOnlyHint": True, "destructiveHint": True}}]},
     "yes: 3 account(s) answered", "not verified (no account to ask about)"),
    ({"accounts": [{"account_number": f"A{i:08d}", "agentic_allowed": False} for i in range(70)]},
     "yes: 50 account(s) answered", "44 other account(s) not asked"),
])
def test_robinhood_verify_says_exactly_how_far_it_got_and_a_strange_list_is_bounded(kw, identity, balances):
    store = MemorySecrets({"robinhood_client_id": "c", "robinhood_redirect_uri": "http://127.0.0.1:1/callback", "robinhood_refresh_token": "RR" * 30})
    server = Robinhood(**kw)
    st = robinhood.verify(store, wire_for(server), now=NOW)
    caps = st.capabilities
    assert st.stage == core.CONNECTED and identity in caps["account identity"] and balances in caps["positions and balances"]
    calls = [json.loads(b)["params"] for m, u, b in server.seen if u == robinhood.RESOURCE and json.loads(b)["method"] == "tools/call"]
    assert len(calls) <= 1 + robinhood.MAX_ACCOUNTS * len(robinhood.NEEDS_ACCOUNT) and all(c["name"] in robinhood.REVIEWED_READS for c in calls)
    assert all(c["arguments"] == {} or re.fullmatch(robinhood.ACCOUNT, c["arguments"]["account_number"]) for c in calls)
    assert "x; y" not in json.dumps(caps) and "\x1b" not in json.dumps(caps)


def test_a_withdrawn_robinhood_sign_in_is_refused_and_an_outage_is_not():
    stored = {"robinhood_client_id": "c", "robinhood_redirect_uri": "http://127.0.0.1:1/callback", "robinhood_refresh_token": "RR" * 30}
    st = robinhood.verify(MemorySecrets(stored), wire_for(Robinhood(token=400)), now=NOW)
    assert st.stage == core.REFUSED and "connect robinhood" in st.next_action
    st = robinhood.verify(MemorySecrets(stored), wire_for(Robinhood(token=503)), now=NOW)
    assert st.stage == core.CONNECTED and st.capabilities == {"checked": "not verified"}
    assert robinhood.verify(MemorySecrets(), wire_for(Robinhood()), now=NOW).stage == core.NEEDS_LOGIN
    # the agent endpoint: 401 is the sign-in refused; one 403 is not (2026-12-13: a 403 was followed by a served request)
    st = robinhood.verify(MemorySecrets(stored), wire_for(Robinhood(mcp=401)), now=NOW)
    assert st.stage == core.REFUSED and "connect robinhood" in st.next_action and "Robinhood says: slow down?[31m" in st.detail
    server = Robinhood(mcp=403)
    st = robinhood.verify(MemorySecrets(stored), wire_for(server), now=NOW)
    assert st.stage == core.CONNECTED and st.capabilities == {"checked": "not verified"} and "HTTP 403" in st.detail
    assert st.next_action.startswith("Run again: broker_setup.py verify robinhood") and "\x1b" not in st.detail
    assert len([1 for _m, u, _b in server.seen if u == robinhood.RESOURCE]) == 1                    # asked once, never again
    st = robinhood.verify(MemorySecrets(stored), wire_for(Robinhood(mcp=403, plain="<html>Access \x1b[31mdenied " + "z" * 400)), now=NOW)
    assert "(HTTP 403); Robinhood says: <html>Access ?[31mdenied zzz" in st.detail and len(st.detail) < 420
    st = robinhood.verify(MemorySecrets(stored), wire_for(Robinhood(mcp=403, plain="no for ")), now=NOW)       # the answer echoes the token
    assert "Robinhood says: no for Bearer <hidden>" in st.detail and "RA" * 30 not in st.detail
    w = wire_for(Robinhood())
    assert w.discover() == ""
    w._http = httpx.Client(transport=httpx.MockTransport(lambda rq: httpx.Response(400, text="bad " + rq.content.decode())))
    code, body, _h = w.post(META["token_endpoint"], form={"grant_type": "refresh_token", "refresh_token": "RR" * 30})
    assert code == 400 and "RR" * 30 not in body and "refresh_token=<hidden>" in body           # a token sent as a form field is hidden too
    # the day shown is the New York day of the stored instant, not the UTC date
    late = MemorySecrets({**stored, "robinhood_token_issued_at": "2026-12-14T00:05:00+00:00"})
    assert robinhood.status(late, NOW).detail.startswith("signed in 2026-12-13 ET;")
    assert robinhood.status(MemorySecrets({**stored, "robinhood_token_issued_at": "junk\x1b[31m and more"}), NOW).detail.startswith("signed in junk?[31m ;")
    store = MemorySecrets(stored)
    robinhood.disconnect(store)
    assert "robinhood_refresh_token" not in store.values and store.get("robinhood_client_id") == "c"


# --- the one command ---------------------------------------------------------------------------------------------------

def test_the_command_shows_real_state_one_checklist_and_never_prints_a_stored_secret(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import broker_setup as bs

    monkeypatch.chdir(tmp_path)
    out: list[str] = []
    store = MemorySecrets()
    assert bs.main([], store=store, say=out.append) == 0
    text = "\n".join(out)
    assert "SCHWAB     needs app credentials" in text and "WEBULL     needs app credentials" in text
    assert "ROBINHOOD  needs authorization" in text and text.count("NEXT:") == 3
    assert "Your checklist:" in text and "  3. robinhood:" in text
    assert "not an unattended integration, until it is handed to the cloud runner" in text and "No book reads a broker" in text
    assert bs.main(["connect"], store=store, say=out.append) == 2                         # one broker at a time
    store.put("schwab_app_key", "K" * 32)
    assert bs.scrub("the key is " + "K" * 32, store) == "the key is <hidden>"
    out.clear()
    assert bs.main(["disconnect", "schwab", "--forget-app"], store=store, say=out.append) == 0 and store.values == {}
    with pytest.raises(SystemExit):
        bs.main(["connect", "etrade"], store=store, say=out.append)


def test_the_guided_pass_does_nothing_without_a_typed_yes_and_one_brokers_failure_never_stops_the_others(tmp_path, monkeypatch):
    """Owner 2026-12-05: one streamlined flow for all three. It signs in, asks for a key and stores nothing unless the
    owner types "y"; a broker that fails is said and the pass goes on. The broker's own page for the step that is the
    owner's opens without a question (owner, same day: "do not repeatedly ask permission to open routine setup pages
    already authorized"); --no-open leaves the browser alone. Nothing here reaches the cloud runner (no ``call``)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import broker_setup as bs

    monkeypatch.chdir(tmp_path)
    out, asked, opened, hidden = [], [], [], []
    store = MemorySecrets()
    kw = dict(store=store, say=out.append, ask=lambda q: hidden.append(q) or "", open_browser=opened.append)
    assert bs.main(["setup"], confirm=lambda q: asked.append(q) or "n", **kw) == 1
    text = "\n".join(out)
    assert len(asked) == 3 and hidden == [] and store.values == {}                        # offered; nothing signed in or stored
    assert not [q for q in asked if q.startswith("Open ")]                                # a page is never a question
    assert opened == ["https://developer.schwab.com", "https://developer.webull.com",
                      "https://robinhood.com/us/en/support/articles/agentic-trading-overview/"]
    assert text.count("in your browser.") == 3 and "Cloud runner links" not in text       # no way to the runner: not asked
    opened.clear()
    out_quiet: list[str] = []
    assert bs.main(["setup", "--no-open"], confirm=lambda q: "n", **{**kw, "say": out_quiet.append}) == 1
    assert opened == [] and "in your browser." not in "\n".join(out_quiet)
    assert "callback exactly https://127.0.0.1:8182" in text
    assert text.count("left as it is. NEXT:") == 3 and "Your checklist:" in text and "  3. robinhood:" in text
    assert [ln for ln in out if ln.startswith("\n--- ")] == [
        "\n--- SCHWAB: needs app credentials (no developer app is stored)",
        "\n--- WEBULL: needs app credentials (no app key is stored)",
        "\n--- ROBINHOOD: needs authorization (no sign-in is stored)"]
    # yes to all: the first broker blows up, the second and third are still tried
    tried = []

    def connect(broker, *a, **k):
        tried.append(broker)
        if broker == "schwab":
            raise RuntimeError("K" * 40)                                                   # a message that must not print
        return False, None
    monkeypatch.setattr(bs, "do_connect", connect)
    out.clear()
    assert bs.main(["setup"], confirm=lambda q: "Y", **kw) == 1
    text = "\n".join(out)
    assert tried == ["schwab", "webull", "robinhood"] and "K" * 40 not in text
    assert opened == ["https://developer.schwab.com", "https://developer.webull.com",
                      "https://robinhood.com/us/en/support/articles/agentic-trading-overview/"]
    opened.clear()
    assert "schwab: stopped (RuntimeError); nothing was stored for it in this step. The others continue." in text
    # a connected broker is checked read-only, never signed in again
    checked = []
    store.put("robinhood_refresh_token", "R" * 40)
    monkeypatch.setattr(bs, "do_verify", lambda b, *a, **k: checked.append(b) or bs.Status(b, core.CONNECTED, "live", "ok", ""))
    out.clear()
    tried.clear()
    assert bs.main(["setup"], confirm=lambda q: "n", **kw) == 1
    assert checked == ["robinhood"] and tried == [] and "R" * 40 not in "\n".join(out)


def test_preflight_sends_no_credential_and_says_what_it_did_not_check(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import broker_setup as bs

    monkeypatch.chdir(tmp_path)
    server = Robinhood()
    wire = wire_for(server)                                # built before the name is replaced
    monkeypatch.setattr(bs.robinhood, "Wire", lambda: wire)
    out: list[str] = []
    assert bs.main(["preflight"], store=MemorySecrets(), say=out.append) == 0
    text = "\n".join(out)
    assert "robinhood  sign-in page found (discovery only; this is NOT a sign-in)" in text and "State stays: needs authorization" in text
    assert "Not checked: whether your account may register" in text
    assert "schwab     not checked" in text and "webull     not checked" in text
    assert [m for m, u, b in server.seen] == ["GET"] and all("authorization" not in str(b).lower() for m, u, b in server.seen)

    class Down:
        def discover(self):
            raise OSError("no network")

        def close(self):
            pass
    monkeypatch.setattr(bs.robinhood, "Wire", Down)
    out.clear()
    assert bs.main(["preflight"], store=MemorySecrets(), say=out.append) == 1
    assert "robinhood  NOT usable now: the request failed (OSError)" in "\n".join(out)


# --- isolation: no book, study or report can be changed by a connection -------------------------------------------------

def test_nothing_in_the_trading_path_imports_the_connection_package_and_it_has_no_order_call():
    hits = []
    for folder in ("src/sgt/fast", "src/sgt/megacap", "src/sgt/ops", "src/sgt/options", "src/sgt/pilot", "src/sgt/allocation"):
        for f in (ROOT / folder).rglob("*.py"):
            if "brokers.connect" in f.read_text() or "broker_setup" in f.read_text():
                hits.append(str(f.relative_to(ROOT)))
    assert hits == []
    src = "".join(f.read_text() for f in (ROOT / "src/sgt/brokers/connect").glob("*.py"))
    for forbidden in (".place(", ".cancel(", ".submit(", "/orders", "OpsStore", "reports/ops", "book_orders"):
        assert forbidden not in src, forbidden
    assert 'orders="none"' in (ROOT / "src/sgt/brokers/connect/webull.py").read_text()


def test_a_reviewed_tool_the_endpoint_does_not_mark_read_only_is_not_called():
    stored = {"robinhood_client_id": "c", "robinhood_redirect_uri": "http://127.0.0.1:1/callback", "robinhood_refresh_token": "RR" * 30}
    unmarked = [{**t, "annotations": {}} if isinstance(t, dict) else t for t in TOOLS]
    destructive = [{**t, "annotations": {"readOnlyHint": True, "destructiveHint": True}} if isinstance(t, dict) else t for t in TOOLS]
    for tools in (unmarked, destructive):
        import sgt.brokers.connect.robinhood as rh

        server = Robinhood(tools=tools)
        st = rh.verify(MemorySecrets(stored), wire_for(server), now=NOW)
        assert st.stage == core.CONNECTED and "not verified beyond that" in st.capabilities["account identity"]
        assert not [1 for m, u, b in server.seen if u == rh.RESOURCE and json.loads(b)["method"] == "tools/call"]


@pytest.mark.parametrize("url,ok", [("https://robinhood.com/oauth", True), ("https://api.robinhood.com/oauth2/token/", True),
                                    ("https://agent.robinhood.com:443/x", True), ("http://robinhood.com/oauth", False),
                                    ("https://robinhood.com.evil.example/x", False), ("https://evilrobinhood.com/x", False),
                                    ("https://evil.example\\@agent.robinhood.com/a", False), ("https://user@robinhood.com/x", False),
                                    ("https://robinhood.com:8443/x", False), ("https://r\u043ebinhood.com/x", False),
                                    ("https://robinhood.com/a b", False), (None, False), ("https://robinhood.com:x/", False)])
def test_only_a_plainly_written_robinhood_address_is_ever_used(url, ok):
    assert robinhood._ours(url) is ok


def test_the_webull_module_sends_nothing_but_the_token_endpoints_through_the_generic_call():
    c = factory_for(Webull())(app_key="a", app_secret="b", sandbox=False, orders="none")
    for path in ("/trading/orders/preview", "/trading/orders/place", "/anything/else"):
        with pytest.raises(PermissionError):
            asyncio.run(webull._token_call(c, path, {}))
