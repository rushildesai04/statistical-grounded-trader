"""Broker connections, Schwab and the shared parts (owner 2026-12-04): stages read from what is stored; the sign-in
stores a token only when Schwab issues one; verification is read-only and names each capability; nothing sensitive
is printed, stored in the capability record, or sent anywhere but Schwab's token endpoint."""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from sgt.brokers.connect import callback as cb
from sgt.brokers.connect import core, schwab
from sgt.brokers.connect.core import MemorySecrets, ReadOnlyHttp

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
APP = {"schwab_app_key": "K" * 32, "schwab_app_secret": "S" * 16}
REFRESH, ACCESS = "R" * 60, "A" * 60
ACCOUNT = "12345678"


def signed_in(days_ago=1.0, **more):
    at = (NOW - timedelta(days=days_ago)).isoformat()
    return MemorySecrets({**APP, "schwab_refresh_token": REFRESH, "schwab_refresh_issued_at": at, "schwab_login_at": at, **more})


class Schwab:
    """Schwab's side: the token endpoint and the read endpoints, with a switch for each kind of trouble."""

    def __init__(self, token=200, reads=200, quote_realtime=True, market_data=200):
        self.token, self.reads, self.rt, self.md, self.seen = token, reads, quote_realtime, market_data, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append((request.method, request.url.path, dict(parse_qs(request.content.decode())) if request.content else {}))
        path = request.url.path
        if path == "/v1/oauth/token":
            if self.token != 200:
                return httpx.Response(self.token, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 1800})
        if request.method != "GET":
            return httpx.Response(405)
        if path.startswith("/marketdata") and self.md != 200:
            return httpx.Response(self.md, json={})
        if self.reads != 200:
            return httpx.Response(self.reads, json={})
        if path == "/trader/v1/accounts/accountNumbers":
            return httpx.Response(200, json=[{"accountNumber": ACCOUNT, "hashValue": "H" * 64}])
        if path == "/trader/v1/accounts":
            return httpx.Response(200, json=[{"securitiesAccount": {"type": "MARGIN", "accountNumber": ACCOUNT,
                                                                     "positions": [{"longQuantity": 5}]}}])
        if path == "/marketdata/v1/quotes":
            return httpx.Response(200, json={"AAPL": {"realtime": self.rt, "quote": {"quoteTime": int(NOW.timestamp() * 1000) - 2000},
                                                      "reference": {"isShortable": True, "isHardToBorrow": False}}})
        if path == "/marketdata/v1/chains":
            return httpx.Response(200, json={"status": "SUCCESS"})
        return httpx.Response(404)


def http_for(server) -> ReadOnlyHttp:
    return ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,), client=httpx.Client(transport=httpx.MockTransport(server)))


def token_client(server) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=schwab.SCHWAB_BASE_URL, transport=httpx.MockTransport(server))


# --- stages: partial setup, expiry -------------------------------------------------------------------------------------

def test_the_stage_is_read_from_what_is_stored_and_partial_setup_is_named():
    assert schwab.status(MemorySecrets(), NOW).stage == core.NEEDS_APP
    half = schwab.status(MemorySecrets({"schwab_app_key": "K" * 32}), NOW)
    assert half.stage == core.NEEDS_APP and "one of the app's two credentials" in half.detail
    assert "https://127.0.0.1:8182" in half.next_action and "not verified here" in half.next_action
    st = schwab.status(MemorySecrets(APP), NOW)
    assert st.stage == core.NEEDS_LOGIN and st.next_action.startswith("Run: broker_setup.py connect schwab")
    ok = schwab.status(signed_in(1), NOW)
    assert ok.stage == core.CONNECTED and ok.next_action == "" and ok.expires_at.startswith("2026-12-13T15:00")
    assert "within 36 hours" in schwab.status(signed_in(6), NOW).detail              # day six: said before it lapses
    gone = schwab.status(signed_in(7.01), NOW)
    assert gone.stage == core.EXPIRED and "every 7 days" in gone.next_action
    assert schwab.status(MemorySecrets({**APP, "schwab_refresh_token": REFRESH}), NOW).stage == core.NEEDS_LOGIN   # no date


# --- the sign-in -------------------------------------------------------------------------------------------------------

def run_connect(store, server, *, typed=(), redirect_with=None, wait=None):
    said, opened, prompts = [], [], []
    answers = list(typed)

    def ask(prompt):
        prompts.append(prompt)
        return answers.pop(0)

    def fake_wait(redirect, state, on_ready=None, **k):
        on_ready()
        assert opened.pop() == cb.start_address(redirect)      # the browser is opened at this machine's own address first
        url = k["start_url"]                                   # ... which sends it on to Schwab's page
        opened.append(url)
        assert parse_qs(urlparse(url).query)["state"] == [state]
        return redirect_with(state) if redirect_with else cb.Result(None, "no sign-in arrived within 300 s")
    ok = schwab.connect(store, http_for(server), ask=ask, say=said.append, open_browser=opened.append, wait=wait or fake_wait, now=NOW)
    return ok, said, opened, prompts


def test_a_full_sign_in_stores_the_token_and_prints_nothing_secret():
    store, server = MemorySecrets(), Schwab()
    ok, said, opened, prompts = run_connect(store, server, typed=["K" * 32, "S" * 16],
                                            redirect_with=lambda state: cb.Result("CODE123", "received"))
    assert ok and store.get("schwab_refresh_token") == REFRESH and store.get("schwab_login_at") == NOW.isoformat()
    q = parse_qs(urlparse(opened[0]).query)
    assert opened[0].startswith("https://api.schwabapi.com/v1/oauth/authorize?") and q["redirect_uri"] == ["https://127.0.0.1:8182"]
    assert "S" * 16 not in opened[0]                                                 # the secret is never in an address
    (method, path, form), = server.seen
    assert (method, path) == ("POST", "/v1/oauth/token") and form["grant_type"] == ["authorization_code"] and form["code"] == ["CODE123"]
    text = " ".join(said + prompts)
    for secret in ("K" * 32, "S" * 16, REFRESH, ACCESS, "CODE123"):
        assert secret not in text
    assert "input is hidden" in prompts[0]


@pytest.mark.parametrize("token_status,words", [(400, "already used or has expired"), (401, "Schwab refused the sign-in"),
                                                (0, "did not answer"), (503, "was not usable")])
def test_a_sign_in_schwab_does_not_complete_stores_no_token(token_status, words):
    def server(request):
        if token_status == 0:
            raise httpx.ConnectError("down")
        return httpx.Response(token_status, json={})
    store = MemorySecrets(APP)
    ok, said, _o, _p = run_connect(store, server, redirect_with=lambda state: cb.Result("CODE123", "received"))
    assert not ok and store.get("schwab_refresh_token") is None and words in " ".join(said)
    assert schwab.status(store, NOW).stage == core.NEEDS_LOGIN                       # as before the attempt


def test_an_interrupted_sign_in_falls_back_to_the_hidden_paste_and_refuses_another_sign_ins_address():
    store, server = MemorySecrets(APP), Schwab()
    ok, said, opened, prompts = run_connect(store, server, typed=["https://127.0.0.1:8182/?code=ZZZ&state=someone-elses"])
    assert not ok and "belongs to another sign-in" in " ".join(said) and server.seen == []
    assert store.get("schwab_refresh_token") is None and "ZZZ" not in " ".join(said)
    ok, said, opened, prompts = run_connect(store, server, typed=["not an address"])
    assert not ok and "no authorization code" in " ".join(said)
    assert schwab.code_from_pasted("https://127.0.0.1:8182/?code=GOOD&state=abc", "abc") == "GOOD"
    assert schwab.code_from_pasted("https://127.0.0.1:8182/?code=GOOD&session=x", "abc") == "GOOD"     # no state echoed


def test_the_registered_callback_is_checked_and_stored_exactly_and_used_for_the_sign_in():
    for good in ("https://127.0.0.1:8182", "https://127.0.0.1", "https://127.0.0.1:8182/callback", "https://example.org/cb/"):
        assert schwab.registered_callback(f"  {good} ") == good                      # stored as registered: nothing normalised
    for bad in ("", "http://127.0.0.1:8182", "127.0.0.1:8182", "https://", "https://a b.example", "https://x.example/#f",
                "https://x.example/?code=1", "https://user:pw@x.example", "https://x.example:port", "https://x.example/" + "a" * 200):
        with pytest.raises(ValueError) as e:
            schwab.registered_callback(bad)
        assert bad.strip() == "" or bad not in str(e.value)                          # the value is never repeated
    store, server = MemorySecrets({**APP, "schwab_callback_url": "https://127.0.0.1:9443/cb"}), Schwab()
    seen = {}

    def wait(redirect, state, on_ready=None, start_url=None):
        seen["redirect"] = redirect
        on_ready()
        assert opened.pop() == "https://127.0.0.1:9443/sgt-start"
        opened.append(start_url)
        return cb.Result("CODE123", "received")
    opened = []
    said = []
    ok = schwab.connect(store, http_for(server), ask=lambda p: "", say=said.append, open_browser=opened.append, wait=wait, now=NOW)
    assert ok and seen["redirect"] == "https://127.0.0.1:9443/cb" and "redirect_uri=https%3A%2F%2F127.0.0.1%3A9443%2Fcb" in opened[0]
    assert "Callback address in use: https://127.0.0.1:9443/cb" in " ".join(said)
    # an address this machine cannot receive (no port) goes straight to the hidden paste
    store = MemorySecrets({**APP, "schwab_callback_url": "https://127.0.0.1"})
    ok, said, opened, prompts = run_connect(store, Schwab(), typed=["not an address"])
    assert not ok and "Fallback" in " ".join(said) and "short-lived" in " ".join(said)


def test_a_redirect_without_the_state_ends_the_wait_at_once_and_is_still_refused():
    port = cb.free_port()
    out = {}
    ready = threading.Event()
    t = threading.Thread(target=lambda: out.update(r=cb.wait_for_code(f"http://127.0.0.1:{port}/", "STATE", timeout_s=30,
                                                                         on_ready=ready.set, tls=False, stateless_grace_s=1.0)))
    t.start()
    assert ready.wait(5)
    began = time.monotonic()
    assert get(f"http://127.0.0.1:{port}/?code=ABC&session=x")[0] == 400
    t.join(15)
    r = out["r"]
    assert r.code is None and r.reason == cb.NO_STATE and r.refused == 1 and time.monotonic() - began < 10
    # a valid redirect that follows the stateless one inside the grace is still taken
    port = cb.free_port()
    ready.clear()
    t = threading.Thread(target=lambda: out.update(r=cb.wait_for_code(f"http://127.0.0.1:{port}/", "STATE", timeout_s=30,
                                                                         on_ready=ready.set, tls=False, stateless_grace_s=5.0)))
    t.start()
    assert ready.wait(5)
    assert get(f"http://127.0.0.1:{port}/?code=ABC")[0] == 400 and get(f"http://127.0.0.1:{port}/?code=REAL&state=STATE")[0] == 200
    t.join(15)
    assert out["r"].code == "REAL" and out["r"].reason == "received"
    # a request with another sign-in's state, or with nothing, still does not end the wait
    port = cb.free_port()
    ready.clear()
    t = threading.Thread(target=lambda: out.update(r=cb.wait_for_code(f"http://127.0.0.1:{port}/", "STATE", timeout_s=3,
                                                                         on_ready=ready.set, tls=False)))
    t.start()
    assert ready.wait(5)
    assert get(f"http://127.0.0.1:{port}/?code=ABC&state=other")[0] == 400 and get(f"http://127.0.0.1:{port}/")[0] == 400
    t.join(10)
    assert out["r"].code is None and out["r"].reason.startswith("no sign-in arrived") and out["r"].refused == 2


def test_the_sign_in_starts_at_this_machine_so_the_certificate_warning_comes_before_the_brokers_code():
    assert cb.start_address("https://127.0.0.1:8182") == "https://127.0.0.1:8182/sgt-start"
    assert cb.start_address("https://127.0.0.1") is None and cb.start_address("https://example.org:8182") is None
    port = cb.free_port()
    out, ready = {}, threading.Event()
    go = "https://api.schwabapi.com/v1/oauth/authorize?client_id=K&state=STATE"
    t = threading.Thread(target=lambda: out.update(r=cb.wait_for_code(f"http://127.0.0.1:{port}/", "STATE", timeout_s=20,
                                                                         on_ready=ready.set, tls=False, start_url=go)))
    t.start()
    assert ready.wait(5)

    class NoFollow(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    try:
        urllib.request.build_opener(NoFollow).open(f"http://127.0.0.1:{port}/sgt-start", timeout=5)
        raise AssertionError("no redirect")
    except urllib.error.HTTPError as e:
        assert e.code == 302 and e.headers["Location"] == go and e.headers["Cache-Control"] == "no-store"
    assert get(f"http://127.0.0.1:{port}/other")[0] == 404
    assert get(f"http://127.0.0.1:{port}/?code=REAL&state=STATE")[0] == 200       # the broker's return is taken as before
    t.join(10)
    assert out["r"].code == "REAL" and out["r"].refused == 0
    # without a start address the path is not served at all
    port = cb.free_port()
    ready.clear()
    t = threading.Thread(target=lambda: out.update(r=cb.wait_for_code(f"http://127.0.0.1:{port}/", "STATE", timeout_s=2,
                                                                         on_ready=ready.set, tls=False)))
    t.start()
    assert ready.wait(5) and get(f"http://127.0.0.1:{port}/sgt-start")[0] == 404
    t.join(10)


def test_a_browser_that_drops_the_connection_at_the_certificate_warning_prints_nothing(capfd):
    import ssl

    port = cb.free_port()
    out, ready = {}, threading.Event()
    t = threading.Thread(target=lambda: out.update(r=cb.wait_for_code(f"https://127.0.0.1:{port}", "STATE", timeout_s=20,
                                                                         on_ready=ready.set, start_url="https://example.org/go")))
    t.start()
    assert ready.wait(20)
    for _ in range(2):                                         # what a browser does before the owner chooses to continue
        with pytest.raises((ssl.SSLError, urllib.error.URLError)):
            urllib.request.urlopen(f"https://127.0.0.1:{port}/sgt-start", timeout=5)       # noqa: S310 - loopback, test only
    trusting = ssl.create_default_context()
    trusting.check_hostname, trusting.verify_mode = False, ssl.CERT_NONE                   # the owner chose to continue
    with urllib.request.urlopen(f"https://127.0.0.1:{port}/?code=REAL&state=STATE", timeout=5, context=trusting) as r:  # noqa: S310
        assert r.status == 200
    t.join(15)
    assert out["r"].code == "REAL"
    err = capfd.readouterr().err
    assert "Traceback" not in err and "Exception occurred" not in err


def test_a_bad_app_credential_is_refused_at_the_prompt_and_never_echoed():
    store = MemorySecrets()
    ok, said, _o, _p = run_connect(store, Schwab(), typed=["has a space"])
    assert not ok and store.values == {} and "has a space" not in " ".join(said)


# --- the loopback listener: duplicates, wrong state, another code ------------------------------------------------------

def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:      # noqa: S310 - loopback, test only
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_the_listener_takes_the_first_valid_code_answers_duplicates_and_refuses_the_rest():
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    base, seen = f"http://127.0.0.1:{port}/", {}

    def browser():
        def go():
            seen["wrong_state"] = get(base + "?code=EVIL&state=other")
            seen["no_state"] = get(base + "?code=EVIL2")
            seen["elsewhere"] = get(f"http://127.0.0.1:{port}/other?code=X&state=good")
            seen["first"] = get(base + "?code=REAL&state=good")
            seen["again"] = get(base + "?code=REAL&state=good")
            seen["another"] = get(base + "?code=LATER&state=good")
        threading.Thread(target=go, daemon=True).start()
    got = cb.wait_for_code(f"https://127.0.0.1:{port}/", "good", timeout_s=10, on_ready=browser, tls=False)
    assert got.code == "REAL" and got.reason == "received" and got.duplicates == 1 and got.refused == 3
    assert seen["first"] == (200, cb.OK_PAGE.decode()) and seen["again"] == (200, cb.DUP_PAGE.decode())
    assert seen["wrong_state"][0] == 400 and seen["no_state"][0] == 400 and seen["another"][0] == 400 and seen["elsewhere"][0] == 404
    for status, page in seen.values():
        assert "REAL" not in page and "EVIL" not in page and "good" not in page      # no query value is ever echoed


def test_the_listener_gives_up_cleanly_and_reports_a_denial_and_knows_what_it_cannot_serve():
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    assert cb.wait_for_code(f"https://127.0.0.1:{port}/", "x", timeout_s=0.3, tls=False).reason.startswith("no sign-in arrived")
    seen = {}

    def denied():
        def go():
            # an "error" with no state, or with escape characters, from anything on this machine: not believed
            seen["forged"] = get(f"http://127.0.0.1:{port}/?error=%1b%5b2J%1b%5b31mFAKE")
            seen["real"] = get(f"http://127.0.0.1:{port}/?error=access_denied%1b%5b31m&state=x")
        threading.Thread(target=go, daemon=True).start()
    got = cb.wait_for_code(f"https://127.0.0.1:{port}/", "x", timeout_s=5, tls=False, on_ready=denied)
    assert got.code is None and got.reason == "the broker reported: access_denied??31m" and got.refused == 1
    assert seen["forged"][0] == 400 and "\x1b" not in got.reason
    for bad in ("https://127.0.0.1", "http://127.0.0.1:8182", "https://example.com:8182", "https://127.0.0.1:443"):
        assert cb.loopback_port(bad) is None
    assert cb.loopback_port("https://127.0.0.1:8182") == 8182


# --- verification: capabilities, expired, revoked, outage, rate limit --------------------------------------------------

def test_verify_names_every_capability_and_sends_only_reads_and_one_token_request(tmp_path):
    store, server = signed_in(1), Schwab()
    st = schwab.verify(store, http_for(server), NOW, token_client=token_client(server))
    caps = st.capabilities
    assert st.stage == core.CONNECTED
    assert caps["account identity"] == "yes: 1 account(s) linked to this sign-in, ending in 78 (numbers not shown)"
    assert caps["positions and balances"] == "yes: 1 account(s), type MARGIN, 1 position(s)"
    assert caps["market data"] == "yes: quote served (real time; 2 s old)"
    assert caps["shortable / locate"] == "fields present on a quote: isShortable, isHardToBorrow (a broker's flag, not a locate)"
    assert caps["options data"] == "yes: option chain served" and "no order request" in caps["orders"]
    assert "every 7 days" in caps["sign-in"] and caps["environment"].startswith("live: real account")
    methods = [(m, p) for m, p, _f in server.seen]
    assert methods[0] == ("POST", "/v1/oauth/token") and all(m == "GET" for m, _p in methods[1:]) and len(methods) == 5
    path = core.save_capabilities("schwab", caps, tmp_path, NOW)
    text = path.read_text()
    assert ACCOUNT not in text and ACCESS not in text and REFRESH not in text and "H" * 64 not in text
    assert core.load_capabilities("schwab", tmp_path)["market data"].startswith("yes")


def test_a_login_that_works_proves_nothing_else_each_missing_capability_is_said():
    store, server = signed_in(1), Schwab(market_data=403, quote_realtime=False)
    caps = schwab.verify(store, http_for(server), NOW, token_client=token_client(server)).capabilities
    assert caps["account identity"].startswith("yes") and caps["market data"].startswith("unavailable (HTTP 403)")
    assert caps["shortable / locate"] == "not verified" and caps["options data"] == "unavailable (HTTP 403)"
    delayed = Schwab(quote_realtime=False)
    caps = schwab.verify(signed_in(1), http_for(delayed), NOW, token_client=token_client(delayed)).capabilities
    assert "NOT marked real time" in caps["market data"]


@pytest.mark.parametrize("token_status,stage,words", [(401, core.REFUSED, "rejected the stored sign-in"),
                                                      (400, core.REFUSED, "revoked"),
                                                      (429, core.CONNECTED, "not available right now (HTTP 429)"),
                                                      (503, core.CONNECTED, "not available right now (HTTP 503)")])
def test_a_revoked_sign_in_is_refused_and_an_outage_or_rate_limit_is_not_called_a_refusal(token_status, stage, words):
    store, server = signed_in(1), Schwab(token=token_status)
    st = schwab.verify(store, http_for(server), NOW, token_client=token_client(server))
    assert st.stage == stage and words in st.detail
    assert store.get("schwab_refresh_token") == REFRESH                              # nothing is deleted by a failed check
    if stage == core.REFUSED:
        assert st.next_action == "Run: broker_setup.py connect schwab"
    else:
        assert st.capabilities == {"checked": "not verified"}


def test_an_expired_sign_in_sends_no_request_at_all():
    server = Schwab()
    st = schwab.verify(signed_in(8), http_for(server), NOW, token_client=token_client(server))
    assert st.stage == core.EXPIRED and server.seen == []


def test_disconnect_deletes_the_sign_in_and_keeps_the_app_unless_asked():
    store = signed_in(1, schwab_callback_url="https://127.0.0.1:8182")
    assert "deleted from this machine" in schwab.disconnect(store)
    assert set(store.values) == {"schwab_app_key", "schwab_app_secret", "schwab_callback_url"}
    assert schwab.status(store, NOW).stage == core.NEEDS_LOGIN
    schwab.disconnect(store, forget_app=True)
    assert store.values == {} and schwab.status(store, NOW).stage == core.NEEDS_APP


# --- the shared guards -------------------------------------------------------------------------------------------------

def test_the_http_helper_cannot_send_anything_but_reads_and_a_token_request():
    sent = []

    def server(request):
        sent.append(request.method)
        return httpx.Response(200, json={})
    h = ReadOnlyHttp("https://api.example", token_paths=("/v1/oauth/token",), client=httpx.Client(transport=httpx.MockTransport(server)))
    with pytest.raises(PermissionError):
        h.post_token("/trader/v1/accounts/x/orders", headers={})
    for verb in ("PUT", "DELETE", "PATCH"):
        with pytest.raises(PermissionError):
            h._send(verb, "/x", {})
    assert sent == [] and h.get("/x")[0] == 200 and h.post_token("/v1/oauth/token", headers={})[0] == 200


def test_broker_text_is_made_printable_and_the_capability_record_refuses_secrets(tmp_path):
    assert core.printable("ok \x1b[2J\x1b[31mRED\x07 caf\u00e9") == "ok ?[2J?[31mRED? caf?" and len(core.printable("x" * 999)) == 400
    for leak in ({"x": ACCESS}, {"x": f"account {ACCOUNT}"}):
        with pytest.raises(ValueError, match="looks like a credential or an account number"):
            core.save_capabilities("schwab", leak, tmp_path, NOW)
    assert not list(tmp_path.glob("*.json"))
    with pytest.raises(ValueError):
        core.clean_secret("", "x")


@pytest.mark.parametrize("encoding", ["gzip", "deflate", None])
def test_a_compressed_answer_is_read_not_reported_as_no_answer(encoding):
    import gzip
    import zlib

    body = json.dumps({"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 1800}).encode()
    wire = {"gzip": gzip.compress, "deflate": zlib.compress, None: lambda b: b}[encoding](body)

    def server(request):
        h = {"Content-Type": "application/json", **({"Content-Encoding": encoding} if encoding else {})}
        return httpx.Response(200, headers=h, content=wire)
    http = http_for(server)
    assert http.post_token(schwab.TOKEN_PATH, headers={"Authorization": "Basic x"}, data={"grant_type": "authorization_code"}) == \
        (200, {"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 1800})
    assert http.get("/trader/v1/accounts/accountNumbers", headers={})[0] == 200
    # the whole sign-in against a server that compresses its token answer, as a real one does
    store = MemorySecrets(APP)
    ok, said, _o, _p = run_connect(store, server, redirect_with=lambda state: cb.Result("CODE123", "received"))
    assert ok and store.get("schwab_refresh_token") == REFRESH and "did not answer" not in " ".join(said)
    # a compressed answer past the size limit is still dropped while it is read
    big = gzip.compress(b"0" * (core.MAX_BYTES + 10))
    http = http_for(lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, content=big))
    assert http.get("/x", headers={})[0] == 413


def test_the_http_helper_refuses_a_path_that_could_name_another_host_and_drops_an_oversized_answer():
    sent = []

    def server(request):
        sent.append(str(request.url))
        return httpx.Response(200, content=b"x" * (core.MAX_BYTES + 5)) if request.url.path == "/big" else httpx.Response(200, json=[[[[1]]]])
    h = ReadOnlyHttp("https://api.example", client=httpx.Client(transport=httpx.MockTransport(server)))
    for bad in ("@evil.example/x", "//evil.example/x", "https://evil.example/x", "/a/../b", "x", "/a?b=1", "/a b"):
        with pytest.raises(PermissionError):
            h.get(bad)
    assert sent == [] and h.get("/big") == (413, None) and h.get("/trader/v1/accounts")[0] == 200


def test_answers_of_the_wrong_shape_never_crash_the_check():
    """Hostile or broken bytes: every field is checked for its type before it is used."""
    def weird(request):
        path = request.url.path
        if path == "/v1/oauth/token":
            return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 1800})
        if path == "/trader/v1/accounts/accountNumbers":
            return httpx.Response(200, json=[1, "x", {"accountNumber": None}])
        if path == "/trader/v1/accounts":
            return httpx.Response(200, json=[{"securitiesAccount": "text"}, {"securitiesAccount": {"type": "\x1b[31mX", "positions": 7}}, 5])
        if path == "/marketdata/v1/quotes":
            return httpx.Response(200, json={"AAPL": {"quote": "none", "reference": [1], "realtime": "yes"}})
        return httpx.Response(200, json=["not", "a", "chain"])
    st = schwab.verify(signed_in(1), http_for(weird), NOW, token_client=token_client(weird))
    caps = st.capabilities
    assert st.stage == core.CONNECTED and caps["account identity"].startswith("yes: 3 account(s)")
    assert "\x1b" not in json.dumps(caps) and caps["positions and balances"] == "yes: 1 account(s), type ?[31mX, 0 position(s)"
    assert caps["market data"] == "yes: quote served (real time; age not given)" or "quote served" in caps["market data"]
    assert caps["options data"].startswith("unavailable")


def test_the_sign_in_survives_a_restart_and_a_rotated_token_is_kept_before_it_is_used():
    """A new process has only what the keychain holds. Schwab may hand back a new refresh token on a refresh: it is
    stored at once, so the next process starts from the new one."""
    store = signed_in(1)

    def rotating(request):
        if request.url.path == "/v1/oauth/token":
            return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": "N" * 60, "expires_in": 1800})
        return Schwab()(request)
    st = schwab.verify(store, http_for(rotating), NOW, token_client=token_client(rotating))
    assert st.stage == core.CONNECTED and store.get("schwab_refresh_token") == "N" * 60
    seen = []

    def second_process(request):
        if request.url.path == "/v1/oauth/token":
            seen.append(parse_qs(request.content.decode())["refresh_token"][0])
        return Schwab()(request)
    again = MemorySecrets(dict(store.values))                                # what a restarted process reads
    assert schwab.verify(again, http_for(second_process), NOW, token_client=token_client(second_process)).stage == core.CONNECTED
    assert seen == ["N" * 60]
