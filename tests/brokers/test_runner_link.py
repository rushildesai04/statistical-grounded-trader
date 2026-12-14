"""The cloud runner's read-only broker links (owner 2026-12-05): a sign-in is handed over on standard input, kept in a
store of its own that the order path does not read, verified and renewed by one scheduled check, and reported with
no secret; expiry, refusal and failure are said; a broker whose own pages do not support the access gets no link."""
from __future__ import annotations

import io
import json
import os
import re
import stat
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_connect_others import KEYS, TOKEN, Webull, factory_for
from test_connect_schwab import ACCESS, ACCOUNT, APP, REFRESH, Schwab, http_for, token_client

from sgt.brokers import link_state, schwab_token_store
from sgt.brokers.connect import core, runner
from sgt.brokers.connect.core import MemorySecrets

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
SECRETS = (REFRESH, ACCESS, APP["schwab_app_key"], APP["schwab_app_secret"], TOKEN, KEYS["webull_app_key"],
           KEYS["webull_app_secret"], ACCOUNT)


def schwab_bundle(days_ago=1.0):
    at = (NOW - timedelta(days=days_ago)).isoformat()
    return {**APP, "schwab_refresh_token": REFRESH, "schwab_refresh_issued_at": at, "schwab_login_at": at}


def webull_bundle():
    return {**KEYS, "webull_access_token": TOKEN, "webull_token_expires": "1797000000000"}


def clients(schwab_server=None, webull_server=None):
    c = {}
    if schwab_server is not None:
        c.update(schwab_http=http_for(schwab_server), schwab_token_client=token_client(schwab_server))
    if webull_server is not None:
        c["webull_factory"] = factory_for(webull_server)
    return c


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(runner.STORE_ENV, str(tmp_path / "secrets"))
    monkeypatch.delenv(runner.PILOT_ENV, raising=False)
    return runner.FileSecrets(tmp_path / "secrets")


def no_secret(text: str) -> bool:
    return not any(s in text for s in SECRETS)


# --- the hand-over is checked whole before anything is stored ----------------------------------------------------------

def test_a_hand_over_is_exactly_the_brokers_own_names_or_it_is_refused_whole():
    assert runner.check_bundle("schwab", schwab_bundle()) == "" and runner.check_bundle("webull", webull_bundle()) == ""
    assert "do not belong" in runner.check_bundle("schwab", {**schwab_bundle(), "webull_app_key": "x"})
    assert "do not belong" in runner.check_bundle("schwab", {**schwab_bundle(), "charts_token": "x" * 40})
    lack = {k: v for k, v in schwab_bundle().items() if k != "schwab_refresh_token"}
    assert runner.check_bundle("schwab", lack) == "the hand-over lacks schwab_refresh_token"
    for bad in ("has space", "tab\there", "line\nbreak", "", "x" * (runner.MAX_VALUE + 1), 7, None):
        why = runner.check_bundle("schwab", {**schwab_bundle(), "schwab_app_secret": bad})
        assert why and "schwab_app_secret" in why and (not isinstance(bad, str) or len(bad) < 5 or bad not in why)
    for not_a_set in ([], "text", None, {}, 3):
        assert runner.check_bundle("schwab", not_a_set) == "the hand-over is not a set of named values"
    assert "no runner link is built" in runner.check_bundle("robinhood", {"robinhood_refresh_token": "R" * 40})
    assert "no runner link is built" in runner.check_bundle("etrade", schwab_bundle())
    assert no_secret(runner.check_bundle("schwab", {**schwab_bundle(), REFRESH: "x"}))     # a secret as a NAME is not echoed


def test_robinhood_gets_no_runner_link_and_the_reason_is_what_its_own_pages_document():
    built, why = runner.SUPPORT["robinhood"]
    assert built is False and "not a documented client" in why and "any localhost platform" in why   # read 2026-12-12
    assert runner.NAMES["robinhood"] == () and runner.bundle_from(MemorySecrets({"robinhood_refresh_token": "R" * 40}), "robinhood") == (None, why)
    assert runner.SUPPORT["schwab"][0] and runner.SUPPORT["webull"][0] and "every 7 days" in runner.SUPPORT["schwab"][1]
    assert "own server" in runner.STORAGE["webull"] and "NOT verified" in runner.STORAGE["schwab"]


# --- the store: private files, its own folder, never the one the order path reads --------------------------------------

def test_the_store_is_private_files_in_its_own_folder_and_a_renewal_never_creates_a_link(store, tmp_path):
    assert store.get("schwab_refresh_token") is None and not store.linked("schwab")
    with pytest.raises(ValueError):
        store.put("schwab_refresh_token", "x")                       # not linked: a renewal cannot make a link
    with pytest.raises(ValueError):
        store.put("charts_token", "x")
    assert store.adopt("schwab", {**schwab_bundle(), "extra": "1"}) != "" and not store.linked("schwab")
    assert store.adopt("schwab", schwab_bundle()) == "" and store.linked("schwab")
    folder = tmp_path / "secrets" / runner.FOLDER
    assert stat.S_IMODE((tmp_path / "secrets").stat().st_mode) == 0o700          # the store itself, made when missing
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700 and stat.S_IMODE((folder / "schwab.json").stat().st_mode) == 0o600
    assert sorted(p.name for p in folder.iterdir()) == ["schwab.json"]
    assert store.get("schwab_refresh_token") == REFRESH and store.get("webull_app_key") is None and store.get("nope") is None
    store.put("schwab_refresh_token", "N" * 60)
    assert store.get("schwab_refresh_token") == "N" * 60 and store.get("schwab_app_key") == APP["schwab_app_key"]
    store.delete("schwab_callback_url")                              # absent: nothing happens
    assert store.forget("schwab") is True and store.forget("schwab") is False and store.get("schwab_app_key") is None


def test_a_link_gives_the_order_path_no_sign_in(store, tmp_path, monkeypatch):
    """The order-capable code reads Schwab's sign-in from the environment and from schwab_token.json in the secret
    store. A hand-over writes neither: with a link in place that code still finds nothing."""
    assert store.adopt("schwab", schwab_bundle()) == ""
    for name in runner.NAMES["schwab"]:
        monkeypatch.delenv("SGT_SECRET_" + name.upper(), raising=False)
    get, _put = schwab_token_store.secret_io()                       # what SchwabTokenManager uses on this machine
    assert get("schwab_refresh_token", required=False) is None and get("schwab_login_at", required=False) is None
    assert not (tmp_path / "secrets" / schwab_token_store.FILE).exists()
    assert runner.FOLDER != "" and not any(p.is_file() for p in (tmp_path / "secrets").iterdir())   # only its own folder
    src = (ROOT / "src/sgt/brokers/connect/runner.py").read_text() + (ROOT / "scripts/broker_runner.py").read_text()
    for forbidden in (".place(", ".cancel(", ".submit(", "/orders", "sgt.pilot", "import sgt.brokers.schwab\n", "fly secrets"):
        assert forbidden not in src.replace("``sgt.pilot``", ""), forbidden
    pilot = "".join(f.read_text() for f in (ROOT / "src/sgt/pilot").glob("*.py"))
    assert "broker_link" not in pilot and "connect.runner" not in pilot and "link_state" not in pilot


# --- the scheduled check: verifies, renews, reports with no secret -----------------------------------------------------

def test_the_check_verifies_read_only_and_writes_a_state_with_no_secret(store, tmp_path):
    assert store.adopt("schwab", schwab_bundle()) == "" and store.adopt("webull", webull_bundle()) == ""
    s, w = Schwab(), Webull(statuses=("NORMAL",))
    said = []
    state = runner.run(store, NOW, clients=clients(s, w), say=said.append)
    rows = state["links"]
    assert rows["schwab"]["stage"] == core.CONNECTED and rows["webull"]["stage"] == core.CONNECTED
    assert rows["robinhood"]["stage"] == link_state.NOT_SUPPORTED and rows["robinhood"]["last_ok_at"] is None
    assert rows["schwab"]["last_ok_at"] == "2026-12-07T15:00:00+00:00" and rows["schwab"]["fails"] == 0
    assert rows["schwab"]["expires_at"].startswith("2026-12-13T15:00")                       # the weekly sign-in, dated
    assert rows["schwab"]["capabilities"] == {"account identity": "yes", "positions and balances": "yes", "market data": "yes",
                                              "options data": "yes", "shortable / locate": "not verified", "orders": "disabled here"}
    text = (tmp_path / link_state.STATE).read_text()
    assert no_secret(text) and no_secret("\n".join(said)) and ACCOUNT[-2:] not in json.dumps(rows["schwab"]["capabilities"])
    assert state["order_path"] == "off" and json.loads(text) == state
    # every request was a read, or the broker's own token request
    assert {(m, p) for m, p, _b in s.seen if m != "GET"} == {("POST", "/v1/oauth/token")}
    assert {m for m, *_ in w.seen} == {"GET"}


def test_a_rotated_refresh_token_is_stored_in_the_link_before_anything_else_uses_it(store):
    class Rotating(Schwab):
        def __call__(self, request):
            r = super().__call__(request)
            if request.url.path == "/v1/oauth/token":
                import httpx
                return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": "N" * 60, "expires_in": 1800})
            return r
    assert store.adopt("schwab", schwab_bundle()) == ""
    assert runner.run(store, NOW, only="schwab", clients=clients(Rotating()))["links"]["schwab"]["stage"] == core.CONNECTED
    assert store.get("schwab_refresh_token") == "N" * 60 and store.get("schwab_login_at") == schwab_bundle()["schwab_login_at"]


@pytest.mark.parametrize("bundle_days,server_kw,stage,fails", [
    (7.5, {}, core.EXPIRED, 1),                                       # the 7 days are over: no request is even sent
    (1.0, {"token": 401}, core.REFUSED, 1),                           # revoked at the broker, or the app changed
    (1.0, {"token": 503}, link_state.UNVERIFIED, 1),                  # an outage is not a refusal
])
def test_expiry_refusal_and_an_outage_are_told_apart_and_the_last_success_is_kept(store, bundle_days, server_kw, stage, fails):
    assert store.adopt("schwab", schwab_bundle(1.0)) == ""
    ok = runner.run(store, NOW - timedelta(hours=10), only="schwab", clients=clients(Schwab()))["links"]["schwab"]
    assert ok["stage"] == core.CONNECTED
    assert store.adopt("schwab", schwab_bundle(bundle_days)) == ""
    server = Schwab(**server_kw)
    row = runner.run(store, NOW, only="schwab", clients=clients(server))["links"]["schwab"]
    assert row["stage"] == stage and row["fails"] == fails and row["capabilities"] == {}
    assert row["last_ok_at"] == ok["last_ok_at"]                     # when it last worked is not forgotten
    if stage == core.EXPIRED:
        assert server.seen == []
    again = runner.run(store, NOW + timedelta(hours=10), only="schwab", clients=clients(Schwab(**server_kw)))["links"]["schwab"]
    assert again["fails"] == 2
    assert store.linked("schwab")                                    # the check never deletes a link: the owner decides


def test_one_brokers_crash_is_its_own_row_and_the_other_is_still_checked(store, monkeypatch):
    assert store.adopt("schwab", schwab_bundle()) == "" and store.adopt("webull", webull_bundle()) == ""

    def boom(*a, **k):
        raise RuntimeError(REFRESH)                                  # a message that must never be written
    monkeypatch.setattr(runner.schwab, "verify", boom)
    state = runner.run(store, NOW, clients=clients(None, Webull(statuses=("NORMAL",))))
    assert state["links"]["schwab"]["stage"] == link_state.UNVERIFIED and state["links"]["schwab"]["detail"] == "the check stopped (RuntimeError)"
    assert state["links"]["webull"]["stage"] == core.CONNECTED and no_secret(json.dumps(state))


def test_a_row_that_looks_like_it_holds_a_credential_is_never_written(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rows = {"schwab": {"broker": "schwab", "stage": core.CONNECTED, "detail": "token " + "Z" * 44, "fails": 0, "last_ok_at": None},
            "webull": {"broker": "webull", "stage": core.CONNECTED, "detail": "account 123456789", "fails": 2, "last_ok_at": None}}
    state = runner.write_state(rows, NOW)
    text = (tmp_path / link_state.STATE).read_text()
    assert "Z" * 44 not in text and "123456789" not in text
    assert all(r["stage"] == link_state.UNVERIFIED and "not written" in r["detail"] for r in state["links"].values())
    assert state["links"]["webull"]["fails"] == 2
    monkeypatch.setenv(runner.PILOT_ENV, "1")
    assert runner.write_state({}, NOW)["order_path"] == "on"          # said, never hidden


@pytest.mark.parametrize("text,secret", [
    ("K" * 32, True), ("aB3+dEf/gH1=jKl+mN0/pQr=sTu+vWx/", True), ("eyJhbGciOi.eyJzdWIiOiIx.SflKxwRJSMeKKF2Q", True),
    ("account 123456789", True), ("Z" * 44, True),
    ("2026-12-05T23:20:10+00:00", False), ("signed in 2026-12-05; the next sign-in is due by 2026-12-12 15:00 UTC", False),
    ("Webull refused the key, the signature or the token (HTTP 401/403)", False),
    ("the check stopped (BrokerUnavailableError)", False), ("reports/brokers/runner_link.json", False),
    ("api.webull.com/openapi/account/list answered 503", False),
])
def test_the_backstop_knows_the_shapes_tokens_come_in_and_leaves_ordinary_words_alone(text, secret):
    assert runner.looks_secret(text) is secret


def test_every_row_the_real_checks_write_passes_the_backstop_unchanged(store):
    """The backstop must not eat honest rows: a connected, an expired, a refused and an unverified row are written
    as they are (a row it replaced would say "not written")."""
    assert store.adopt("schwab", schwab_bundle()) == "" and store.adopt("webull", webull_bundle()) == ""
    for s_kw, w_kw in (({}, {"statuses": ("NORMAL",)}), ({"token": 401}, {"statuses": ("NORMAL",), "auth": 401}),
                       ({"token": 503}, {"statuses": ("NORMAL",), "reads": 503})):
        state = runner.run(store, NOW, clients=clients(Schwab(**s_kw), Webull(**w_kw)))
        assert not [r for r in state["links"].values() if "not written" in str(r.get("detail"))], state["links"]
    assert store.adopt("schwab", schwab_bundle(8)) == ""
    assert "not written" not in runner.run(store, NOW, only="schwab", clients=clients(Schwab()))["links"]["schwab"]["detail"]


def test_with_no_link_the_check_asks_no_broker_anything(store, tmp_path):
    state = runner.run(store, NOW, clients={})                        # no client given: a request would fail loudly
    assert [state["links"][b]["stage"] for b in runner.BROKERS] == [link_state.NOT_LINKED, link_state.NOT_LINKED, link_state.NOT_SUPPORTED]
    assert link_state.needs(state, NOW) == []                         # never linked is setup, not an alert


# --- the runner's command: adopt from standard input, revoke, state -----------------------------------------------------

def runner_cmd():
    sys.path.insert(0, str(ROOT / "scripts"))
    import broker_runner
    return broker_runner


def test_adopt_reads_standard_input_stores_verifies_and_never_echoes(store, tmp_path):
    br, out = runner_cmd(), []
    rc = br.main(["adopt", "schwab"], stdin=io.StringIO(json.dumps(schwab_bundle())), say=out.append, now=NOW, clients=clients(Schwab()))
    assert rc == 0 and out == ["broker link: schwab: LINKED and verified read-only from this machine; next sign-in due by 2026-12-13 15:00 UTC"]
    assert store.linked("schwab") and no_secret("\n".join(out))
    out.clear()
    assert br.main(["state"], say=out.append, now=NOW) == 0
    assert json.loads(out[0])["links"]["schwab"]["stage"] == core.CONNECTED and no_secret(out[0])
    out.clear()
    assert br.main(["revoke", "schwab"], say=out.append, now=NOW, clients={}) == 0
    assert out == ["broker link: schwab: this machine's copy of the link was deleted; now not linked. The authorization at "
                   "the broker itself is not withdrawn by this"] and not store.linked("schwab")       # the first name still works
    assert br.main(["revoke", "schwab"], say=out.append, now=NOW, clients={}) == 0 and "there was no link" in out[-1]


@pytest.mark.parametrize("payload,words", [
    ("not json", "could not be read"), ("x" * 20_000, "larger than a hand-over can be"),
    (json.dumps({"schwab_app_key": "K" * 32}), "refused: the hand-over lacks"),
    (json.dumps({**APP, "schwab_refresh_token": REFRESH, "schwab_login_at": "2026-12-06T15:00:00+00:00", "other": "v"}), "refused: the hand-over carries 1 name(s)"),
])
def test_a_bad_hand_over_stores_nothing_and_says_why_without_repeating_it(store, payload, words):
    br, out = runner_cmd(), []
    assert br.main(["adopt", "schwab"], stdin=io.StringIO(payload), say=out.append, now=NOW, clients={}) == 1
    assert words in out[-1] and "nothing was stored" in out[-1] and not store.linked("schwab") and no_secret("\n".join(out))


def test_a_hand_over_the_broker_does_not_accept_is_deleted_again(store):
    br, out = runner_cmd(), []
    rc = br.main(["adopt", "schwab"], stdin=io.StringIO(json.dumps(schwab_bundle())), say=out.append, now=NOW, clients=clients(Schwab(token=401)))
    assert rc == 1 and "NOT linked" in out[-1] and "the copy sent here was deleted" in out[-1] and not store.linked("schwab")
    assert link_state.read()["links"]["schwab"]["stage"] == link_state.NOT_LINKED


def test_the_command_refuses_to_run_without_the_private_store_and_takes_no_other_broker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(runner.STORE_ENV, raising=False)
    br, out = runner_cmd(), []
    assert br.main(["check"], say=out.append, now=NOW) == 2 and "is not set" in out[-1]
    assert br.main(["adopt", "schwab"], stdin=io.StringIO(json.dumps(schwab_bundle())), say=out.append, now=NOW) == 2
    with pytest.raises(SystemExit):
        br.main(["adopt", "etrade"], say=out.append)
    assert not list(tmp_path.rglob("*.json"))


# --- the Mac's side: hand over only on a typed yes, forget only after the runner verified ------------------------------

def setup_cmd():
    sys.path.insert(0, str(ROOT / "scripts"))
    import broker_setup
    return broker_setup


def mac_store():
    return MemorySecrets({**schwab_bundle(), "schwab_callback_url": "https://127.0.0.1:8182"})


def test_nothing_leaves_the_mac_without_a_typed_yes_and_the_storage_note_is_shown_first():
    bs, out, calls = setup_cmd(), [], []
    store = mac_store()
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "n", call=lambda a, s=None: calls.append((a, s)) or (0, "")) is False
    text = "\n".join(out)
    assert calls == [] and "NOT verified" in text and "not sent" in text and store.get("schwab_refresh_token") == REFRESH
    assert no_secret(text)


def test_a_verified_hand_over_leaves_one_holder_and_a_failed_one_changes_nothing_on_the_mac():
    bs, out, calls = setup_cmd(), [], []
    store = mac_store()

    def refuse(args, stdin=None):
        calls.append((args, stdin))
        return 1, "broker link: schwab: NOT linked: the broker did not accept it from this machine (refused by the broker: x); the copy sent here was deleted"
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "y", call=refuse) is False
    assert store.get("schwab_refresh_token") == REFRESH and store.get(runner.MARK.format("schwab")) is None
    assert "NOT handed over. This Mac keeps its schwab sign-in" in "\n".join(out)

    def accept(args, stdin=None):
        calls.append((args, stdin))
        return 0, "broker link: schwab: LINKED and verified read-only from this machine; next sign-in due by 2026-12-13 15:00 UTC"
    out.clear()
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: " Y ", call=accept) is True
    args, sent = calls[-1]
    assert args == ["adopt", "schwab"] and json.loads(sent) == {**schwab_bundle(), "schwab_callback_url": "https://127.0.0.1:8182"}
    assert no_secret(" ".join(args))                                                  # the sign-in is never in the command
    assert [store.get(n) for n in runner.HANDED["schwab"]] == [None, None, None]      # the renewable part is gone here
    assert store.get("schwab_app_key") == APP["schwab_app_key"] and store.get(runner.MARK.format("schwab")) == NOW.isoformat()
    assert no_secret("\n".join(out)) and "one holder" in "\n".join(out)
    st = {s.broker: s for s in bs.statuses(store, NOW)}["schwab"]
    assert st.stage == bs.HANDED and st.next_action == "" and "the cloud runner holds this sign-in" in st.detail


def test_robinhood_is_never_sent_and_an_unknown_runner_word_is_never_run(monkeypatch):
    bs, out, calls = setup_cmd(), [], []
    store = MemorySecrets({"robinhood_refresh_token": "R" * 40, "robinhood_client_id": "c"})
    assert bs.handover("robinhood", store, NOW, say=out.append, confirm=lambda q: "y", call=lambda *a: calls.append(a) or (0, "")) is False
    assert calls == [] and "no runner link" in out[0] and "not a documented client" in out[0]
    ran = []
    monkeypatch.setattr(bs.subprocess, "run", lambda *a, **k: ran.append((a, k)) or (_ for _ in ()).throw(AssertionError("ran")))
    monkeypatch.setattr(bs.shutil, "which", lambda name: "/usr/local/bin/fly")
    for bad in (["adopt", "schwab; rm -rf /"], ["sh"], ["adopt", "$(id)"], ["state", "--help"]):
        with pytest.raises(ValueError):
            bs.runner_call(bad)
    assert ran == []


def test_the_runner_call_sends_the_hand_over_on_standard_input_and_returns_only_its_own_lines(monkeypatch):
    bs, seen = setup_cmd(), {}

    class Done:
        returncode = 0
        stdout = "Connecting to fdaa:0:1::2... someone@example.com\nbroker link: schwab: LINKED and verified\nnoise\n"
        stderr = "Warning: account someone@example.com"

    def run(cmd, **kw):
        seen.update(cmd=cmd, kw=kw)
        return Done()
    monkeypatch.setattr(bs.subprocess, "run", run)
    monkeypatch.setattr(bs.shutil, "which", lambda name: "/usr/local/bin/fly")
    rc, out = bs.runner_call(["adopt", "schwab"], json.dumps(schwab_bundle()))
    assert (rc, out) == (0, "broker link: schwab: LINKED and verified")              # no address, no account, no noise
    assert seen["cmd"] == ["/usr/local/bin/fly", "ssh", "console", "-a", "sgt-runner", "-C", "/app/deploy/entrypoint.sh brokerlink adopt schwab"]
    assert json.loads(seen["kw"]["input"]) == schwab_bundle() and no_secret(" ".join(seen["cmd"]))
    Done.stdout, Done.stderr, Done.returncode = "something else entirely\n", "", 0
    rc, out = bs.runner_call(["state"])
    assert rc == 1 and out.startswith("broker link: the runner gave no answer")
    # 2026-12-12: the fly command's own failures are named, with the command that clears them, and none of its text
    for stdout, stderr, words in (
            ("Error: not logged in\n", "", "is not signed in to Fly"),
            ("", "Error: your flyctl session has expired. Run `fly auth login` to log in again (someone@example.com)", "Run: fly auth login"),
            ("", "Error: No access token available. Please login with 'flyctl auth login'", "is not signed in to Fly"),
            ("", 'Error: tunnel unavailable: Error contacting Fly.io API when probing "personal": timed out', "Run: fly agent restart")):
        Done.stdout, Done.stderr, Done.returncode = stdout, stderr, 1
        rc, out = bs.runner_call(["adopt", "schwab"], json.dumps(schwab_bundle()))
        assert rc == 1 and out.startswith(bs.NOT_REACHED) and words in out and "nothing was sent" in out
        assert "example.com" not in out and "personal" not in out and "\n" not in out
    Done.stdout, Done.stderr, Done.returncode = "broker link: schwab: LINKED and verified\n", "Error: tunnel unavailable", 0
    assert bs.runner_call(["state"]) == (0, "broker link: schwab: LINKED and verified")     # the runner's own answer wins
    monkeypatch.setattr(bs.shutil, "which", lambda name: None)
    monkeypatch.setattr(bs.os.path, "exists", lambda p: False)
    assert bs.runner_call(["state"])[0] == 127


def test_the_command_without_a_way_to_the_runner_sends_nothing(tmp_path, monkeypatch):
    bs, out = setup_cmd(), []
    monkeypatch.chdir(tmp_path)
    store = mac_store()
    for argv in (["handover", "schwab"], ["runner"], ["disconnect", "schwab", "--runner"]):
        assert bs.main(argv, store=store, say=out.append, confirm=lambda q: "y") == 2
    assert store.get("schwab_refresh_token") == REFRESH and "no way to the cloud runner" in out[-1]
    assert bs.main(["handover"], store=store, say=out.append, confirm=lambda q: "y", call=lambda *a: (0, "")) == 2   # name one


def test_removing_the_runners_copy_says_it_does_not_end_the_sign_in_at_the_broker(tmp_path, monkeypatch):
    bs, out, calls = setup_cmd(), [], []
    monkeypatch.chdir(tmp_path)
    store = MemorySecrets({**APP, runner.MARK.format("schwab"): NOW.isoformat()})
    call = lambda args, stdin=None: calls.append(args) or (0, "broker link: schwab: this machine's copy of the link was deleted; now not linked")  # noqa: E731
    assert bs.main(["disconnect", "schwab", "--runner"], store=store, say=out.append, call=call) == 0
    assert calls == [["forget", "schwab"]] and store.get(runner.MARK.format("schwab")) is None
    assert "our copy only: the authorization at schwab itself is NOT withdrawn" in "\n".join(out) and store.get("schwab_app_key") == APP["schwab_app_key"]


# --- what the site and the report say -----------------------------------------------------------------------------------

def link(stage, **more):
    return {"broker": "schwab", "stage": stage, "checked_at": "2026-12-07T13:20:00+00:00", "last_ok_at": "2026-12-06T23:20:00+00:00",
            "fails": 0, "expires_at": None, "capabilities": {}, "detail": "", **more}


def test_the_stage_words_are_the_connection_packages_own():
    assert (link_state.CONNECTED, link_state.EXPIRED, link_state.REFUSED) == (core.CONNECTED, core.EXPIRED, core.REFUSED)
    assert "import" not in [ln.split()[0] for ln in (ROOT / "src/sgt/brokers/link_state.py").read_text().splitlines()
                            if ln.startswith(("from sgt", "import sgt"))]            # it imports nothing of ours


def test_only_a_link_that_exists_and_needs_the_owner_is_an_alert():
    fresh = "2026-12-07T13:20:00+00:00"
    def needs(row):  # noqa: E306
        return link_state.needs({"written_at": fresh, "links": {"schwab": row}}, NOW)
    assert needs(link(link_state.NOT_LINKED)) == [] and needs(link(link_state.NOT_SUPPORTED)) == []
    assert needs(link(core.CONNECTED, expires_at="2026-12-12T15:00:00+00:00")) == []          # five days left: quiet
    due = needs(link(core.CONNECTED, expires_at="2026-12-08T20:00:00+00:00"))
    assert due == ["Charles Schwab sign-in due by Tue 12-08 15:00 ET. On the Mac: python scripts/broker_setup.py connect schwab "
                   "(it hands the new sign-in to the runner)."]
    assert needs(link(core.EXPIRED))[0].startswith("Charles Schwab runner link: the sign-in lapsed. On the Mac:")
    assert "refused the stored sign-in" in needs(link(core.REFUSED))[0] and "no book reads a broker" in needs(link(core.REFUSED))[0]
    assert needs(link(link_state.UNVERIFIED, fails=2)) == []                                   # two blips: not yet
    assert needs(link(link_state.UNVERIFIED, fails=3)) == ["Charles Schwab runner link: not verified for 3 checks in a row "
                                                           "(last good Sun 12-06 18:20 ET). Trades are unaffected: no book reads a broker."]
    stale = link_state.needs({"written_at": "2026-12-05T13:20:00+00:00", "links": {"schwab": link(core.CONNECTED)}}, NOW)
    assert stale == ["broker link check has not run since Sat 12-05 08:20 ET: the links are not being renewed. Trades are "
                     "unaffected: no book reads a broker."]
    assert link_state.needs({"written_at": "2026-12-01T13:20:00+00:00", "links": {"schwab": link(link_state.NOT_LINKED)}}, NOW) == []
    for junk in ({}, {"links": []}, {"links": {"schwab": "x"}}, {"links": {"other": link(core.EXPIRED)}}):
        assert link_state.needs(junk, NOW) == []


def test_the_site_rows_carry_a_verdict_never_a_sentence_or_an_account_digit(tmp_path):
    state = {"written_at": "2026-12-07T13:20:00+00:00", "order_path": "off", "links": {
        "schwab": link(core.CONNECTED, expires_at="2026-12-12T15:00:00+00:00", detail="signed in 2026-12-05; text from the broker \x1b[31m",
                       capabilities={"account identity": "yes: 1 account(s) linked to this sign-in, ending in 78 (numbers not shown)",
                                     "orders": "disabled here: this check sends no order request", "made up": "x"}),
        "webull": link(core.REFUSED, detail="Webull refused the key"), "robinhood": link(link_state.NOT_SUPPORTED, detail="why")}}
    head, s, w, r = link_state.rows(state, NOW)
    assert head == {"written": "Mon 12-07 08:20 ET", "order_path": "off", "ever": True}
    assert s["words"] == "connected, read-only" and s["tone"] == "ok" and s["due"] == "Sat 12-12 10:00 ET" and s["detail"] == ""
    assert s["caps"] == [["account identity", "yes"], ["orders", "disabled here"]]
    assert (w["tone"], w["detail"], w["due"], w["caps"]) == ("bad", "Webull refused the key", None, [])
    assert r["words"] == link_state.NOT_SUPPORTED and r["tone"] == "plain"
    assert "78" not in json.dumps(link_state.rows(state, NOW)) and "\x1b" not in json.dumps(link_state.rows(state, NOW))
    soon = link_state.rows({**state, "links": {"schwab": link(core.CONNECTED, expires_at="2026-12-08T15:00:00+00:00")}}, NOW)[1]
    assert soon["tone"] == "wait" and soon["words"] == "connected; sign-in due soon"
    never = link_state.rows({}, NOW)
    assert never[0]["ever"] is False and [x["stage"] for x in never[1:]] == [link_state.NOT_LINKED] * 3
    assert {(x["words"], x["detail"]) for x in never[1:]} == {("not linked", "no sign-in has been handed to this server")}
    assert max(len(x["words"]) for st in (state, {}) for x in link_state.rows(st, NOW)[1:]) <= 28     # a status fits a phone
    p = tmp_path / "s.json"
    p.write_text("x" * (link_state.MAX_STATE + 1))
    assert link_state.read(p) == {} and link_state.read(tmp_path / "missing.json") == {}
    p.write_text("[1, 2]")
    assert link_state.read(p) == {}


def test_the_runner_is_wired_one_scheduled_job_its_own_log_and_no_text_for_a_hand_typed_command():
    entry = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    assert 'brokerlink) mkdir -p reports/brokers; run reports/brokers/run.log python /app/scripts/broker_runner.py check\n' in entry
    by_hand = entry.split('if [ "${1:-}" = "brokerlink" ]; then')[1].split("\nfi\n")[0]
    assert "ops_notify" not in by_hand and "!!! exit" not in by_hand and "broker_runner.py \"$@\"" in by_hand
    cron = (ROOT / "deploy/fly/crontab").read_text()
    assert "20 8,18 * * *  /app/deploy/entrypoint.sh job brokerlink" in cron
    assert '"brokerlink": ("read-only broker link check"' in (ROOT / "scripts/ops_notify.py").read_text()
    toml = (ROOT / "deploy/fly/fly.toml").read_text()
    assert 'SGT_SECRET_STORE_DIR = "/data/sgt/secrets"' in toml and "SGT_PILOT_SCHWAB" not in toml     # the order path stays off
    assert os.path.exists(ROOT / "scripts/broker_runner.py")


# --- owner 2026-12-06: hand-over safety, reads between the scheduled checks, one refresh at a time ---------------------
# "Confirm runner verification completes before the Mac's renewable copy is deleted. If transfer or verification
# fails, preserve a recoverable valid credential state and report the failure without exposing secrets."
# "Prevent concurrent refreshes from invalidating the stored grant."

class SingleUse(Schwab):
    """Schwab's token endpoint under the strictest reading of it (not verified on Schwab's own pages: its portal
    refuses automated reading): every renewal returns a NEW refresh token and the one just used never works again."""

    def __init__(self, first=REFRESH, crash_reads=False, slow=0.0, **kw):
        super().__init__(**kw)
        self.valid, self.renewals, self.reused, self.crash_reads, self.slow = first, 0, 0, crash_reads, slow

    def __call__(self, request):
        import httpx
        from urllib.parse import parse_qs
        if request.url.path == "/v1/oauth/token" and self.token == 200:
            sent = parse_qs(request.content.decode()).get("refresh_token", [""])[0]
            self.seen.append(("POST", request.url.path, {}))
            if self.slow:                        # the request is on its way: time for another reader to pick up the same token
                import time
                time.sleep(self.slow)
            if sent != self.valid:
                self.reused += 1
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.renewals += 1
            self.valid = f"R{self.renewals:03d}" + "n" * 56
            return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": self.valid, "expires_in": 1800})
        if self.crash_reads and request.method == "GET":
            raise RuntimeError("the read stopped half way")
        return super().__call__(request)


def adopt(server, bundle, out, broker="schwab", now=NOW):
    return runner_cmd().main(["adopt", broker], stdin=io.StringIO(json.dumps(bundle)), say=out.append, now=now,
                             clients=clients(server) if broker == "schwab" else clients(None, server))


def test_a_sign_in_the_runner_renewed_is_kept_even_when_the_read_check_after_it_stops(store):
    """Once the broker has renewed the sign-in for the runner, the copy the Mac holds may be spent: the runner's is
    then the only one known to be current, so it is never the one deleted."""
    server, out = SingleUse(crash_reads=True), []
    assert adopt(server, schwab_bundle(), out) == 0
    assert "schwab: HELD" in out[-1] and "not verified" in out[-1] and no_secret("\n".join(out))
    assert store.linked("schwab") and store.get("schwab_refresh_token") == server.valid and server.renewals == 1
    assert link_state.read()["links"]["schwab"]["stage"] == link_state.UNVERIFIED
    server.crash_reads = False                                   # the next check, with the reads working again
    assert runner.run(store, NOW + timedelta(hours=3), only="schwab", clients=clients(server))["links"]["schwab"]["stage"] == core.CONNECTED
    assert server.reused == 0


def test_sending_the_same_sign_in_again_never_replaces_the_copy_the_runner_renewed(store):
    """A hand-over repeated after an answer that never arrived: the runner already holds that sign-in, renewed. The
    older copy in the repeat is not stored and is never sent to the broker."""
    server, out = SingleUse(), []
    assert adopt(server, schwab_bundle(), out) == 0 and "schwab: LINKED" in out[-1]
    held = store.get("schwab_refresh_token")
    assert held == server.valid != REFRESH
    assert adopt(server, schwab_bundle(), out, now=NOW + timedelta(minutes=5)) == 0
    assert "schwab: LINKED" in out[-1] and "already" in out[-1]
    assert server.reused == 0 and store.get("schwab_refresh_token") == server.valid and store.linked("schwab")


def test_an_older_sign_in_never_replaces_a_newer_one(store):
    server, out = SingleUse(), []
    assert adopt(server, schwab_bundle(1.0), out) == 0
    old = {**schwab_bundle(3.0), "schwab_refresh_token": "O" * 60}
    assert adopt(server, old, out) == 1
    assert "newer sign-in" in out[-1] and "nothing changed" in out[-1]
    assert store.get("schwab_refresh_token") == server.valid and server.reused == 0


@pytest.mark.parametrize("token,word", [(401, "did not accept"), (503, "could not be verified")])
def test_a_new_sign_in_that_is_not_accepted_leaves_the_link_that_was_working(store, token, word):
    good, out = SingleUse(), []
    assert adopt(good, schwab_bundle(2.0), out) == 0
    kept, row = store.get("schwab_refresh_token"), link_state.read()["links"]["schwab"]
    newer = {**schwab_bundle(1.0), "schwab_refresh_token": "B" * 60}
    assert adopt(Schwab(token=token), newer, out, now=NOW + timedelta(hours=1)) == 1
    assert "schwab: NOT linked" in out[-1] and word in out[-1] and "the link held before was kept" in out[-1]
    assert store.get("schwab_refresh_token") == kept and store.get("schwab_login_at") == schwab_bundle(2.0)["schwab_login_at"]
    assert link_state.read()["links"]["schwab"] == row                   # its row too: one failed hand-over is not its failure
    assert runner.run(store, NOW + timedelta(hours=2), only="schwab", clients=clients(good))["links"]["schwab"]["stage"] == core.CONNECTED
    assert no_secret("\n".join(out)) and "B" * 20 not in "\n".join(out)


def test_a_link_put_back_with_no_row_of_its_own_is_checked_rather_than_shown_as_the_failed_one(store, tmp_path):
    good, out = SingleUse(), []
    assert adopt(good, schwab_bundle(2.0), out) == 0
    (tmp_path / link_state.STATE).unlink()                               # the state file was lost
    newer = {**schwab_bundle(1.0), "schwab_refresh_token": "B" * 60}
    assert adopt(Schwab(token=401), newer, out) == 1 and "the link held before was kept" in out[-1]
    row = link_state.read()["links"]["schwab"]
    assert store.get("schwab_login_at") == schwab_bundle(2.0)["schwab_login_at"]
    assert row["stage"] == core.REFUSED and "B" * 20 not in json.dumps(row)   # asked with the test's refusing server: the kept link's own answer


def test_an_outage_during_a_first_hand_over_keeps_nothing_on_the_runner_and_says_what_the_mac_should_do(store):
    out = []
    assert adopt(Schwab(token=503), schwab_bundle(), out) == 1
    assert "schwab: NOT linked" in out[-1] and "the copy sent here was deleted" in out[-1] and not store.linked("schwab")
    assert "sign in again" in out[-1]                                   # in case the failed request spent the copy


def test_a_webull_hand_over_that_fails_changes_nothing_webull_holds(store):
    out, good = [], Webull(statuses=("NORMAL",))
    assert adopt(good, webull_bundle(), out, broker="webull") == 0 and "webull: LINKED" in out[-1]
    other = {**webull_bundle(), "webull_access_token": "W" * 40}
    assert adopt(Webull(statuses=("NORMAL",), auth=401), other, out, broker="webull") == 1
    assert "the link held before was kept" in out[-1] and store.get("webull_access_token") == TOKEN


def test_reads_between_the_scheduled_checks_each_renew_once_and_never_reuse_a_spent_token(store):
    """The access token lives about 30 minutes and is never stored: any read, at any hour, renews first. Every such
    read goes through the one check, so the renewed sign-in is stored before the next read starts."""
    server, out = SingleUse(), []
    assert adopt(server, schwab_bundle(0.1), out) == 0
    for hours in (0.2, 3, 9.5, 27):                              # between 08:20 and 18:20, and across a night
        row = runner.run(store, NOW + timedelta(hours=hours), only="schwab", clients=clients(server))["links"]["schwab"]
        assert row["stage"] == core.CONNECTED and store.get("schwab_refresh_token") == server.valid
    assert server.renewals == 5 and server.reused == 0
    assert store.get("schwab_login_at") == schwab_bundle(0.1)["schwab_login_at"]      # renewing never moves the 7 days


def _race(tmp_path, server, n=4):
    import threading
    rows, errors = [], []

    def one():
        try:
            rows.append(runner.run(runner.FileSecrets(tmp_path / "secrets"), NOW + timedelta(hours=1), only="schwab",
                                   clients=clients(server))["links"]["schwab"]["stage"])
        except Exception as exc:  # noqa: BLE001 - the test reports it
            errors.append(exc)
    threads = [threading.Thread(target=one) for _ in range(n)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return rows, errors


def test_two_checks_at_once_never_spend_the_same_sign_in(store, tmp_path):
    """Four checks start together against a token endpoint that takes its time and refuses any refresh token used
    twice. Security review 2026-12-06 (low): the first form of this test passed with every lock removed (nothing
    made the readers overlap), so the second half shows this set-up DOES see the collision once the locks are gone."""
    server, out = SingleUse(slow=0.1), []
    assert adopt(server, schwab_bundle(), out) == 0
    rows, errors = _race(tmp_path, server)
    assert errors == [] and rows == [core.CONNECTED] * 4
    assert server.reused == 0 and server.renewals == 5 and store.get("schwab_refresh_token") == server.valid
    assert json.loads((tmp_path / link_state.STATE).read_text())["links"]["schwab"]["stage"] == core.CONNECTED


def test_without_the_locks_the_same_race_does_spend_a_sign_in_twice(store, tmp_path, monkeypatch):
    """The control of the test above: the link's lock and the token manager's lock both taken away, the same four
    checks send one refresh token more than once. If this ever stops failing-without-locks, the test above proves nothing."""
    import contextlib

    from sgt.brokers.schwab_auth import SchwabTokenManager
    server, out = SingleUse(slow=0.1), []
    assert adopt(server, schwab_bundle(), out) == 0
    monkeypatch.setattr(runner, "locked", lambda root: contextlib.nullcontext())
    monkeypatch.setattr(SchwabTokenManager, "_acquire_file_lock", lambda self: None)
    _race(tmp_path, server)
    assert server.reused >= 1


@pytest.mark.parametrize("gone", ["link", "manager"])
def test_either_lock_alone_still_keeps_checks_from_spending_a_sign_in_twice(store, tmp_path, monkeypatch, gone):
    import contextlib

    from sgt.brokers.schwab_auth import SchwabTokenManager
    server, out = SingleUse(slow=0.1), []
    assert adopt(server, schwab_bundle(), out) == 0
    if gone == "link":
        monkeypatch.setattr(runner, "locked", lambda root: contextlib.nullcontext())
    else:
        monkeypatch.setattr(SchwabTokenManager, "_acquire_file_lock", lambda self: None)
    _race(tmp_path, server)
    assert server.reused == 0 and server.renewals == 5


def test_one_broker_can_be_checked_by_hand_and_the_runner_word_for_removal_says_what_it_does(store):
    br, out = runner_cmd(), []
    server = SingleUse()
    assert adopt(server, schwab_bundle(), out) == 0
    assert br.main(["check", "schwab"], say=out.append, now=NOW + timedelta(hours=2), clients=clients(server)) == 0
    assert any(line.startswith("broker link: schwab: connected") for line in out) and not any("webull" in line for line in out[-2:])
    out.clear()
    assert br.main(["forget", "schwab"], say=out.append, now=NOW, clients={}) == 0
    assert "this machine's copy of the link was deleted" in out[-1] and "not withdrawn" in out[-1] and not store.linked("schwab")


# --- the Mac's side of a hand-over that fails or is never answered -----------------------------------------------------

def test_the_mac_notes_a_hand_over_before_it_sends_and_an_unanswered_one_is_unresolved_not_failed():
    bs, out, seen = setup_cmd(), [], []
    store = mac_store()

    def silent(args, stdin=None):
        seen.append(store.get(runner.PENDING.format("schwab")))
        return 1, "broker link: the runner did not answer (TimeoutExpired); nothing is known to have changed there"
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "y", call=silent) is False
    text = "\n".join(out)
    assert seen == [NOW.isoformat()]                                        # noted before anything left the Mac
    assert store.get(runner.PENDING.format("schwab")) == NOW.isoformat() and store.get("schwab_refresh_token") == REFRESH
    assert "NOT KNOWN" in text and "holds nothing new" not in text and "safe to repeat" in text and no_secret(text)
    st = {s.broker: s for s in bs.statuses(store, NOW)}["schwab"]
    assert st.stage == bs.UNRESOLVED and "handover schwab" in st.next_action
    # the copy that may be spent is not used from the Mac: verify leaves it alone and says why
    out.clear()
    assert bs.main(["verify", "schwab"], store=store, say=out.append, now=NOW) == 1
    assert bs.UNRESOLVED in "\n".join(out) and store.get("schwab_refresh_token") == REFRESH

    def already(args, stdin=None):                                          # the repeat: the runner had it all along
        return 0, "broker link: schwab: LINKED and verified read-only from this machine (this sign-in was already here; its renewed copy was kept)"
    out.clear()
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "y", call=already) is True
    assert store.get(runner.PENDING.format("schwab")) is None and store.get("schwab_refresh_token") is None
    assert store.get(runner.MARK.format("schwab")) == NOW.isoformat()


def test_a_hand_over_that_never_reached_the_runner_is_not_unresolved_and_the_sign_in_stays_usable():
    bs, out = setup_cmd(), []
    store = mac_store()
    answer = bs.FLY_FAILURES[0][1]
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "y", call=lambda a, s=None: (1, answer)) is False
    text = "\n".join(out)
    assert "fly auth login" in text and "NOT handed over: the runner was never reached" in text and "NOT KNOWN" not in text
    assert store.get(runner.PENDING.format("schwab")) is None and store.get("schwab_refresh_token") == REFRESH
    st = {s.broker: s for s in bs.statuses(store, NOW)}["schwab"]
    assert st.stage != bs.UNRESOLVED and no_secret(text)
    # an EARLIER hand-over that is still unanswered stays unresolved when the repeat cannot reach the runner
    earlier = "2026-12-06T10:00:00+00:00"
    store.put(runner.PENDING.format("schwab"), earlier)
    out.clear()
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "y", call=lambda a, s=None: (1, answer)) is False
    assert store.get(runner.PENDING.format("schwab")) == earlier and "still unanswered" in "\n".join(out)
    assert {s.broker: s for s in bs.statuses(store, NOW)}["schwab"].stage == bs.UNRESOLVED
    store.delete(runner.PENDING.format("schwab"))
    out.clear()
    assert bs.main(["runner"], store=store, say=out.append, call=lambda a, s=None: (1, bs.FLY_FAILURES[1][1])) == 1
    assert "fly agent restart" in "\n".join(out)


def test_the_callback_option_stores_the_registered_address_for_schwab_only():
    bs, out = setup_cmd(), []
    store = MemorySecrets()
    assert bs.main(["status", "--callback", "https://127.0.0.1"], store=store, say=out.append) == 2
    assert bs.main(["connect", "webull", "--callback", "https://127.0.0.1"], store=store, say=out.append) == 2
    assert bs.main(["connect", "schwab", "--callback", "http://127.0.0.1:8182"], store=store, say=out.append) == 2
    assert store.values == {} and "Callback not stored" in "\n".join(out)
    out.clear()
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return "has a space"                                              # stops at the first hidden prompt: nothing else runs
    assert bs.main(["connect", "schwab", "--callback", "https://127.0.0.1"], store=store, say=out.append, ask=ask,
                   open_browser=lambda u: None) == 1
    assert store.values == {"schwab_callback_url": "https://127.0.0.1"} and len(asked) == 1
    text = "\n".join(out)
    assert "App already approved" in text and "--callback <that URL>" in text       # the next step names both cases


def test_a_sign_in_the_runner_holds_unverified_leaves_the_mac_and_is_said_to_be_unverified():
    bs, out = setup_cmd(), []
    store = mac_store()

    def held(args, stdin=None):
        return 0, ("broker link: schwab: HELD, not verified: the broker renewed this sign-in for this machine, but the read "
                   "check after it did not complete (could not be verified: x). This machine keeps it")
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "y", call=held) is False
    text = "\n".join(out)
    assert [store.get(n) for n in runner.HANDED["schwab"]] == [None, None, None] and store.get(runner.PENDING.format("schwab")) is None
    assert store.get(runner.MARK.format("schwab")) == NOW.isoformat() and "NOT verified" in text and "broker_setup.py runner" in text


def test_a_refused_hand_over_keeps_the_mac_copy_and_claims_only_what_the_runner_said():
    bs, out = setup_cmd(), []
    store = mac_store()

    def refuse(args, stdin=None):
        return 1, "broker link: schwab: NOT linked: the broker did not accept it from this machine (refused by the broker: x); the copy sent here was deleted"
    assert bs.handover("schwab", store, NOW, say=out.append, confirm=lambda q: "y", call=refuse) is False
    assert store.get("schwab_refresh_token") == REFRESH and store.get(runner.PENDING.format("schwab")) is None
    assert {s.broker: s for s in bs.statuses(store, NOW)}["schwab"].stage == core.CONNECTED


def test_removing_a_copy_is_never_called_withdrawing_the_brokers_authorization():
    from sgt.brokers.connect import schwab as cs
    from sgt.brokers.connect import webull as cw
    for text in (cs.disconnect(MemorySecrets()), cw.disconnect(MemorySecrets())):
        assert "from this machine" in text and "withdraw" in text.lower()
    assert "not verified" in cs.disconnect(MemorySecrets())            # where Schwab lists it was never read on its pages
    runbook = (ROOT / "docs/runbooks/broker_connections.md").read_text()
    assert "deletes our copy" in runbook and "does not withdraw" in runbook


def test_no_wording_calls_a_check_twice_a_day_a_continuous_connection():
    texts = [runner.SUPPORT["schwab"][1], runner.SUPPORT["webull"][1], (ROOT / "src/sgt/ops/templates/books.html").read_text(),
             (ROOT / "docs/runbooks/broker_connections.md").read_text()]
    for t in texts:
        assert "keeps the sign-in alive" not in t and "continuously" not in t.replace("not continuously", "")
    page = texts[2]
    assert "one moment" in page and "08:20 and 18:20 ET" in page


def test_the_page_is_rebuilt_after_a_link_changes_so_a_weekend_hand_over_is_not_shown_stale():
    sh = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    block = sh[sh.index('if [ "${1:-}" = "brokerlink" ]'):sh.index('if [ "${1:-}" = "job" ]')]
    assert "adopt|forget|revoke|check)" in block and '"$0" job books' in block
    job = next(line for line in sh.splitlines() if line.strip().startswith("brokerlink)"))
    assert "broker_runner.py check" in job
    after = sh[sh.index(job):sh.index(job) + 400]
    assert '"$0" job books' in after                 # the page's own job: a failed build is named as the page's, not the link's


# --- owner 2026-12-14: the link file keeps its user and its mode, on every path that can write it ----------------------
# "Verify the regular refresh job, setup flow, hand-over, and diagnostic helper all preserve the required user and
# permissions. Add a focused regression check if this path is not covered. Do not rely on a future deployment restart
# to repair ownership." (A script run as root over a shell at 08:07 ET replaced the link file; the 08:20 ET check, run
# as the job user, stopped with PermissionError.)

def _as_user(monkeypatch, uid):
    from sgt.brokers import store_owner
    monkeypatch.setattr(store_owner.os, "geteuid", lambda: uid)


def test_a_hand_over_a_renewal_and_a_check_each_leave_the_link_file_this_users_and_private(store, tmp_path):
    folder, me = tmp_path / "secrets" / runner.FOLDER, os.geteuid()

    def file():
        s = (folder / "schwab.json").stat()
        return s.st_uid, stat.S_IMODE(s.st_mode)
    assert store.adopt("schwab", schwab_bundle()) == "" and file() == (me, 0o600)                     # the hand-over
    store.put("schwab_refresh_token", "N" * 60)
    assert file() == (me, 0o600)                                                                       # a renewal
    br, out = runner_cmd(), []
    assert br.main(["check"], say=out.append, now=NOW, clients=clients(Schwab())) == 0                # the scheduled check
    assert file() == (me, 0o600) and stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert (folder / ".lock").stat().st_uid == me and stat.S_IMODE((folder / ".lock").stat().st_mode) == 0o600
    assert store.foreign("schwab") == "" and store.foreign("webull") == ""                             # webull: not there


def test_a_process_that_is_not_the_stores_user_reads_makes_and_writes_nothing(store, tmp_path, monkeypatch):
    from sgt.brokers import store_owner
    assert store.adopt("schwab", schwab_bundle()) == ""
    folder = tmp_path / "secrets" / runner.FOLDER
    before = {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in folder.iterdir()}
    real = os.geteuid()
    _as_user(monkeypatch, 0 if real else 1)                               # root, typed over a shell
    with pytest.raises(store_owner.WrongUser) as e:
        runner.FileSecrets(tmp_path / "secrets")
    assert "belongs to user id" in str(e.value) and "nothing was read or written" in str(e.value) and no_secret(str(e.value))
    with pytest.raises(store_owner.WrongUser):
        with runner.locked(tmp_path / "secrets"):
            pass
    with pytest.raises(store_owner.WrongUser):
        schwab_token_store.FileTokenStore(tmp_path / "secrets")
    # the command says it in words, asks no broker anything and writes no state
    br, out, s = runner_cmd(), [], Schwab()
    for argv, kw in ((["check"], {}), (["data"], {}), (["adopt", "schwab"], {"stdin": io.StringIO(json.dumps(schwab_bundle(0.5)))}),
                     (["forget", "schwab"], {})):
        assert br.main(argv, say=out.append, now=NOW, clients=clients(s), **kw) == 2
        assert out[-1].startswith("broker link: the private store") and "deploy/entrypoint.sh" in out[-1]
    assert s.seen == [] and not (tmp_path / link_state.STATE).exists()
    # a store that is not made yet is not made by root inside another user's folder
    if real:                                                              # (run as root, the folder is root's own)
        with pytest.raises(store_owner.WrongUser):
            runner.FileSecrets(tmp_path / "elsewhere" / "secrets")
    assert not (tmp_path / "elsewhere").exists()
    assert {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in folder.iterdir()} == before
    # the store's own user is let through again, and so is root in a place that is root's own
    monkeypatch.undo()
    assert store_owner.gap(tmp_path / "secrets", runner.FOLDER) == "" and store_owner.gap(tmp_path / "new" / "one") == ""


def test_a_link_file_of_another_user_is_its_own_row_in_words_and_the_broker_is_not_asked(store, tmp_path, monkeypatch):
    assert store.adopt("schwab", schwab_bundle()) == "" and store.adopt("webull", webull_bundle()) == ""
    s, w = Schwab(), Webull(statuses=("NORMAL",))
    ok = runner.run(store, NOW, clients=clients(s, w), say=lambda t: None)
    assert ok["links"]["schwab"]["stage"] == core.CONNECTED
    asked = len(s.seen)
    real = os.lstat
    link = str(tmp_path / "secrets" / runner.FOLDER / "schwab.json")

    def lstat(p, *a, **k):                                                # the file as a root shell left it
        r = real(p, *a, **k)
        return os.stat_result((r.st_mode, r.st_ino, r.st_dev, r.st_nlink, 0 if os.geteuid() else 1, r.st_gid, r.st_size,
                               r.st_atime, r.st_mtime, r.st_ctime)) if str(p) == link else r
    monkeypatch.setattr(runner.os, "lstat", lstat)
    said = []
    state = runner.run(store, NOW + timedelta(hours=10), clients=clients(s, w), say=said.append)
    row = state["links"]["schwab"]
    assert row["stage"] == link_state.UNVERIFIED and row["fails"] == 1 and row["last_ok_at"] == ok["links"]["schwab"]["last_ok_at"]
    assert "the link file belongs to user id" in row["detail"] and "PermissionError" not in row["detail"]
    assert len(s.seen) == asked and state["links"]["webull"]["stage"] == core.CONNECTED          # Schwab not asked; Webull still checked
    assert no_secret(json.dumps(state)) and no_secret("\n".join(said))
    monkeypatch.undo()
    # a file others can read is not used either, and says so
    os.chmod(link, 0o644)
    assert "can be read by other users (mode 0644)" in store.foreign("schwab")
    os.chmod(link, 0o600)
    assert store.foreign("schwab") == ""


def test_every_scheduled_and_hand_typed_runner_command_drops_to_the_job_user_first():
    entry = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    drop = entry.index('exec setpriv --reuid=sgt --regid=sgt --init-groups "$0" "$@"')
    assert entry.index('if [ "$(id -u)" = "0" ]; then') < drop
    # nothing is run before the drop: every branch that starts a command comes after it
    for first in ('if [ "${1:-}" = "brokerlink" ]; then', 'if [ "${1:-}" = "job" ]; then', "python "):
        assert entry.index(first) > drop, first
    # every scheduled line goes through that file, so no job runs as another user
    cron = [l for l in (ROOT / "deploy/fly/crontab").read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")]
    jobs = [l for l in cron if not re.fullmatch(r"[A-Z_][A-Z0-9_]*=.*", l.strip())]
    assert len(jobs) > 20 and all(" /app/deploy/entrypoint.sh job " in l for l in jobs)
    # and the Mac's hand-over runs the same file (never python by itself on the runner)
    bs = (ROOT / "scripts/broker_setup.py").read_text()
    assert '/app/deploy/entrypoint.sh brokerlink' in bs and "python /app/scripts/broker_runner.py" not in bs
