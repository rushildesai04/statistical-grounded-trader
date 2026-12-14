"""Robinhood: the one official interface to a stock and options account, its agent endpoint (beta).

What is official, as read on Robinhood's own pages and endpoint on 2026-12-04:
- No REST API for an individual's stock or options account exists. Robinhood says of third parties: "We don't allow
  trading APIs to be linked to your Robinhood account without written authorization from Robinhood." Unofficial
  libraries that script the app's private interface are not used here, at all.
- A Crypto Trading API exists (keys made in a credentials portal, actions chosen per key). It covers crypto only and
  is not built here: this system holds no crypto.
- Since 2026-05-27 Robinhood publishes "Agentic Trading" (beta): an endpoint at ``RESOURCE`` that speaks the open
  Model Context Protocol. Its published metadata (fetched without credentials) names a standard sign-in: OAuth 2
  authorization code with PKCE for a public client (no secret), open client registration, and a refresh grant.
  Robinhood's pages say it can read "all accounts, positions, balances, and transaction history" and that an agent
  "can only place trades in your Robinhood Agentic account".

Read again 2026-12-12: the support pages now call the account an "MCP account", cover equities, options and crypto,
no longer carry the beta label, and name the supported clients: Claude Code, Claude Desktop, ChatGPT, Codex, Cursor,
Grok, Perplexity, OpenClaw, Replit, AWS Quick, Poke "and any localhost platform". A program on the owner's own Mac is
a localhost platform; an unattended program on a rented server is not named.

What is NOT documented, and is therefore said, not assumed: whether an unattended server program is an intended
client; how long tokens live; whether a read-only grant exists (the pages describe none: the one control is trade
approvals, off by default for MCP accounts). The owner must have switched Agentic
Trading on in their own Robinhood account (their agreement, their act) before a sign-in can succeed.

What this module does with it: registers itself as a public client, runs the sign-in in the owner's browser,
keeps the refresh token in the keychain, and then asks the endpoint which tools it offers. It CALLS only tools on a
short list of exact names reviewed here (``REVIEWED_READS``), and only when the endpoint itself marks the tool
read-only and not destructive. The server chooses its tool names, so a name alone is
never trusted (security review 2026-12-04: a tool named ``get_and_cancel_...`` would have passed a prefix test).
Every other tool is counted as present and never called; the request guard refuses it before it is sent.

Observed at the owner's first real sign-in (2026-12-13; the tool list only, nothing called): 104 tools, 65 of them
marked read-only. The account list (``get_accounts``) takes no argument; the portfolio and position reads REQUIRE the
``account_number`` that list returns, so a rule of "no argument, ever" could not verify anything past the sign-in.
The one argument now sent is ``account_number``, and only a value the endpoint itself returned from ``get_accounts``
on the same connection (the request guard learns it from that answer; no caller can add one). The endpoint's own
description of the list says every brokerage account of the owner is returned and that exactly one is open to agent
trading (``agentic_allowed``): the sign-in can READ all of them. That count is reported; no balance, symbol or
account number is kept or printed (last two characters only, as for the other brokers).

The grant is not read-only: the endpoint offers one scope (``internal``), so the stored sign-in could trade in the
Agentic account if other code used it. Nothing in this repository does; "read-only" here is this module's guard.

Stored: ``robinhood_client_id``, ``robinhood_redirect_uri`` (not secrets), ``robinhood_refresh_token``,
``robinhood_token_issued_at``.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets as pysecrets
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

import httpx

from sgt.brokers.connect import callback as cb
from sgt.brokers.connect.core import (
    CONNECTED,
    NEEDS_LOGIN,
    NOT_VERIFIED,
    REFUSED,
    TIMEOUT_S,
    UNAVAILABLE,
    Secrets,
    Status,
    bounded,
    printable,
    read_json,
)

NAME = "robinhood"
RESOURCE = "https://agent.robinhood.com/mcp/trading"
META = "https://agent.robinhood.com/.well-known/oauth-authorization-server"
HOSTS = ("robinhood.com",)                      # every endpoint the metadata names must be on this domain, over https
ENVIRONMENT = "live (Robinhood has no paper environment); beta interface"
# Exact names, each described by Robinhood as a read of the account and marked read-only by the endpoint. Adding a
# name is a reviewed change. 2026-12-13: get_accounts (no argument) and get_equity_positions added after the first
# real sign-in showed the tool list; NEEDS_ACCOUNT are called with the one argument ``account_number``.
REVIEWED_READS = ("get_accounts", "get_portfolio", "get_equity_positions", "get_option_positions")
NEEDS_ACCOUNT = ("get_portfolio", "get_equity_positions", "get_option_positions")
ACCOUNT = r"[A-Za-z0-9]{4,24}"                  # an account number as it may be sent back: plain, short
MAX_ACCOUNTS = 6                                # accounts asked per check; more are counted, not asked
TOOL_NAME = r"[a-z0-9_]{1,64}"
CLIENT_NAME = "personal account connectivity check"
# 2026-12-12 (Robinhood's own pages, read that day): the support article "Onboarding an external agent" says "you must
# open a dedicated Robinhood MCP account" (needs "a primary individual investing account in good standing"), that the
# sign-in itself prompts for it, and names the supported clients: several AI apps "and any localhost platform". This
# command is a localhost program on the owner's Mac. The consent sentence on robinhood.com/us/en/agents/external-agents:
# "By creating an MCP Account, you authorize third-party AI agents to view your account data and execute trades on
# your behalf." That consent is the owner's; nothing here gives it.
NEXT = ("Run: broker_setup.py connect robinhood   Your browser opens Robinhood's own sign-in. Robinhood then asks you to "
        "open a dedicated MCP account (it needs a primary individual investing account in good standing) and to accept "
        "its consent: \"By creating an MCP Account, you authorize third-party AI agents to view your account data and "
        "execute trades on your behalf.\" Accepting or declining is yours; this program only reads, and only on this Mac")
ROTATING = ("robinhood_refresh_token", "robinhood_token_issued_at")


class Refused(RuntimeError):
    """This module will not send that request."""


def _ours(url: object) -> bool:
    """An https address on robinhood.com, written plainly: no user part, no backslash, no port but 443, ASCII only
    (a browser and this parser must agree on the host)."""
    if not isinstance(url, str) or not url.isascii() or "\\" in url or "@" in url or any(c.isspace() for c in url):
        return False
    try:
        u = urlparse(url)
        port = u.port
    except ValueError:
        return False
    return (u.scheme == "https" and bool(u.hostname) and port in (None, 443)
            and any(u.hostname == h or u.hostname.endswith("." + h) for h in HOSTS))


class Wire:
    """Every request this module sends. GET for the metadata; POST only to the registration endpoint, the token
    endpoint and the agent endpoint; on the agent endpoint only the protocol's handshake, the tool list, and a call
    to a tool named in ``REVIEWED_READS``: without arguments, or (``NEEDS_ACCOUNT`` only) with exactly one argument,
    an ``account_number`` this same connection was given by ``get_accounts``. Anything else raises before it is sent."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._http = client or httpx.Client(timeout=TIMEOUT_S)
        self.endpoints: dict[str, str] = {}
        self.session: str | None = None
        self._accounts: frozenset[str] = frozenset()    # written only below, from the endpoint's own account list

    def _call_allowed(self, params: dict) -> bool:
        name, args = params.get("name"), params.get("arguments")
        if not isinstance(name, str) or name not in REVIEWED_READS:
            return False
        if args is None or args == {}:
            return True
        return (name in NEEDS_ACCOUNT and isinstance(args, dict) and list(args) == ["account_number"]
                and isinstance(args["account_number"], str) and args["account_number"] in self._accounts)

    def discover(self) -> str:
        """Read the published sign-in metadata. Returns "" or why it cannot be used."""
        code, r = bounded(self._http, "GET", META, headers={"Accept": "application/json"})
        meta = read_json(r) if r is not None and code == 200 else None
        if not isinstance(meta, dict):
            return f"Robinhood's sign-in metadata was not served (HTTP {code or 'no answer'})"
        want = {"authorize": "authorization_endpoint", "token": "token_endpoint", "register": "registration_endpoint"}
        got = {k: meta.get(v) for k, v in want.items()}
        if not all(_ours(v) for v in got.values()):
            return "Robinhood's sign-in metadata names an endpoint that is missing or not on robinhood.com: not used"
        methods = meta.get("code_challenge_methods_supported")
        if not isinstance(methods, list) or "S256" not in methods:
            return "Robinhood's sign-in metadata no longer offers the PKCE method this client uses"
        self.endpoints = got
        return ""

    def post(self, url: str, *, form: dict[str, str] | None = None, body: dict | None = None,
             headers: dict[str, str] | None = None) -> tuple[int, Any, httpx.Headers | None]:
        allowed = {self.endpoints.get("token"), self.endpoints.get("register"), RESOURCE}
        if url not in allowed or not _ours(url):
            raise Refused("POST only to Robinhood's registration, token and agent endpoints")
        if url == RESOURCE:
            if not isinstance(body, dict):                   # one request, never a batch (a list) and never a form
                raise Refused("only one JSON request at a time is ever sent to the agent endpoint")
            m = body.get("method")
            params = body.get("params") if isinstance(body.get("params"), dict) else {}
            if m not in ("initialize", "notifications/initialized", "tools/list", "tools/call") or (
                    m == "tools/call" and not self._call_allowed(params)):
                raise Refused("only the handshake, the tool list and the reviewed read tools (no argument, or the "
                              "account number the endpoint itself listed) are ever sent to the agent endpoint")
            if m == "tools/call":                            # what is sent is rebuilt from the two checked fields only
                body = {**body, "params": {"name": params["name"], "arguments": dict(params.get("arguments") or {})}}
        code, r = bounded(self._http, "POST", url, data=form, json=body if form is None else None, headers=headers)
        if r is None:
            return code, ("no answer" if code == 0 else None), None
        out = _decode(r)
        if out is None and code != 200:                      # a refusal that is not JSON: its first words, for _why()
            text = r.text                                    # with anything secret this request carried taken out
            for held in [(headers or {}).get("Authorization", "").removeprefix("Bearer "), *(form or {}).values()]:
                text = text.replace(held, "<hidden>") if len(held) >= 16 else text
            out = printable(text, 160).strip() or None
        if url == RESOURCE and code == 200 and body.get("method") == "tools/call" and params.get("name") == "get_accounts":
            self._accounts = frozenset(a["account_number"] for a in account_rows(out))
        return code, out, r.headers

    def close(self) -> None:
        self._http.close()


def _decode(r: httpx.Response) -> Any:
    """JSON, or the first JSON ``data:`` line of an event stream (the protocol may answer either way)."""
    try:
        if "text/event-stream" in r.headers.get("content-type", ""):
            for line in r.text.splitlines():
                if line.startswith("data:"):
                    return json.loads(line[5:].strip())
            return None
        return r.json()
    except (ValueError, RecursionError):
        return None


def tool_answer(out: Any) -> dict | None:
    """What a tool call returned, as a dict, or None when the call failed or the answer is not one. The protocol
    carries it as ``structuredContent`` or as JSON text; both are the broker's bytes and are read strictly."""
    res = out.get("result") if isinstance(out, dict) else None
    if not isinstance(res, dict) or res.get("isError") is True:
        return None
    if isinstance(res.get("structuredContent"), dict):
        return res["structuredContent"]
    content = res.get("content")
    first = content[0] if isinstance(content, list) and content and isinstance(content[0], dict) else {}
    try:
        got = json.loads(first["text"]) if isinstance(first.get("text"), str) else None
    except (ValueError, RecursionError):
        return None
    return got if isinstance(got, dict) else None


def account_rows(out: Any) -> list[dict]:
    """The accounts a ``get_accounts`` answer lists whose number is plain enough to send back (first 50 looked at)."""
    got = tool_answer(out) or {}
    data = got.get("data") if isinstance(got.get("data"), dict) else got
    rows = data.get("accounts") if isinstance(data.get("accounts"), list) else []
    return [a for a in rows[:50] if isinstance(a, dict) and isinstance(a.get("account_number"), str)
            and re.fullmatch(ACCOUNT, a["account_number"])]


def _day(stamp: object) -> str:
    """The stored sign-in instant as a New York calendar day (2026-12-13: an evening sign-in was shown as the next
    day, because the stored instant is UTC). What cannot be read as an instant is shown as stored, bounded."""
    try:
        at = datetime.fromisoformat(str(stamp))
    except ValueError:
        return printable(str(stamp or "")[:10])
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d ET")


def status(store: Secrets, now: datetime | None = None) -> Status:
    if not store.get("robinhood_refresh_token"):
        return Status(NAME, NEEDS_LOGIN, ENVIRONMENT, "no sign-in is stored", NEXT)
    return Status(NAME, CONNECTED, ENVIRONMENT,
                  f"signed in {_day(store.get('robinhood_token_issued_at'))}; how long Robinhood keeps this "
                  f"sign-in valid is not documented (verify shows whether it still is)", "")


def challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _why(body: Any) -> str:
    """Robinhood's own short reason for a refusal (the standard ``error`` / ``error_description`` fields of a sign-in
    answer, ``detail`` / ``message`` as its other interfaces answer, or the first words of an answer that is not
    JSON): untrusted text, so printable characters only and bounded. "" when it gave none."""
    if isinstance(body, str):
        body = {"error": body}
    if not isinstance(body, dict):
        return ""
    if isinstance(body.get("error"), dict):                  # the agent endpoint's own form: {"error": {"message": ...}}
        body = {"error": body["error"].get("message")}
    words = " - ".join(str(body[k]) for k in ("error", "error_description", "detail", "message") if isinstance(body.get(k), str) and body[k])
    return f"; Robinhood says: {printable(words, 120)}" if words else ""


def register(store: Secrets, wire: Wire, *, say: Callable[[str], None], port: Callable[[], int] = cb.free_port) -> str | None:
    """The part of the sign-in that needs no account and no person: read the published metadata and register this
    program as a public client (no secret exists). Done once; the client id and the callback address it was
    registered with are kept (neither is a secret). The callback address, or None when Robinhood did not register it."""
    why = wire.discover()
    if why:
        say(why + ".")
        return None
    redirect = store.get("robinhood_redirect_uri")
    if store.get("robinhood_client_id") and redirect:
        return redirect
    redirect = f"http://127.0.0.1:{port()}/callback"
    code, body, _h = wire.post(wire.endpoints["register"], body={
        "client_name": CLIENT_NAME, "redirect_uris": [redirect], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none"})
    if code not in (200, 201) or not isinstance(body, dict) or not isinstance(body.get("client_id"), str):
        say(f"Robinhood did not register this client (HTTP {code}{_why(body)}). Nothing was stored. The interface is "
            f"in beta: it may not accept a client of this kind.")
        return None
    store.put("robinhood_client_id", body["client_id"])
    store.put("robinhood_redirect_uri", redirect)
    return redirect


def connect(store: Secrets, wire: Wire, *, say: Callable[[str], None], open_browser: Callable[[str], Any],
            wait=cb.wait_for_code, port: Callable[[], int] = cb.free_port, now: datetime | None = None) -> str | None:
    """Register (once), sign in in the browser, exchange the code. Returns the access token for the verification
    that follows (kept in memory only), or None. The refresh token, when Robinhood issues one, goes to the keychain."""
    redirect = register(store, wire, say=say, port=port)
    if redirect is None:
        return None
    verifier, state = pysecrets.token_urlsafe(64), pysecrets.token_urlsafe(24)
    url = wire.endpoints["authorize"] + "?" + urlencode({
        "response_type": "code", "client_id": store.get("robinhood_client_id"), "redirect_uri": redirect,
        "code_challenge": challenge(verifier), "code_challenge_method": "S256", "state": state, "scope": "internal",
        "resource": RESOURCE})
    say("Opening Robinhood's sign-in page. Approve there; your browser is then sent back to this machine.")
    got = wait(redirect, state, on_ready=lambda: open_browser(url))
    if got.code is None:
        say(f"No sign-in was received: {got.reason}. Nothing was stored.")
        return None
    code, body, _h = wire.post(wire.endpoints["token"], form={
        "grant_type": "authorization_code", "code": got.code, "redirect_uri": redirect,
        "client_id": store.get("robinhood_client_id"), "code_verifier": verifier, "resource": RESOURCE})
    if code != 200 or not isinstance(body, dict) or not body.get("access_token"):
        say(f"Robinhood did not complete the sign-in (HTTP {code}{_why(body)}). Nothing was stored.")
        return None
    if body.get("refresh_token"):
        store.put("robinhood_refresh_token", str(body["refresh_token"]))
        store.put("robinhood_token_issued_at", (now or datetime.now(timezone.utc)).isoformat())
        say("Signed in. The sign-in is kept in the keychain (not shown). Verifying next.")
    else:
        say("Signed in for this session only: Robinhood issued no renewable sign-in, so nothing was stored. "
            "Verifying now.")
    return str(body["access_token"])


def _access(store: Secrets, wire: Wire) -> tuple[str | None, str]:
    why = wire.endpoints and "" or wire.discover()
    if why:
        return None, why
    code, body, _h = wire.post(wire.endpoints["token"], form={
        "grant_type": "refresh_token", "refresh_token": store.get("robinhood_refresh_token") or "",
        "client_id": store.get("robinhood_client_id") or "", "resource": RESOURCE})
    if code == 0 or code == 429 or code >= 500:
        return None, f"Robinhood is not available right now ({body if code == 0 else 'HTTP ' + str(code)})"
    if code != 200 or not isinstance(body, dict) or not body.get("access_token"):
        return None, f"refused (HTTP {code})"
    if body.get("refresh_token") and body["refresh_token"] != store.get("robinhood_refresh_token"):
        store.put("robinhood_refresh_token", str(body["refresh_token"]))          # rotated: the new one is kept first
    return str(body["access_token"]), ""


def _rpc(wire: Wire, token: str, n: int, method: str, params: dict | None = None) -> tuple[int, Any]:
    h = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if wire.session:
        h["Mcp-Session-Id"] = wire.session
    body: dict[str, Any] = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
    if not method.startswith("notifications/"):
        body["id"] = n
    code, out, headers = wire.post(RESOURCE, body=body, headers=h)
    if headers is not None and headers.get("mcp-session-id"):
        wire.session = headers["mcp-session-id"]
    return code, out


def verify(store: Secrets, wire: Wire, token: str | None = None, now: datetime | None = None) -> Status:
    """Ask the endpoint what it offers and call read tools only. ``token``: the one a sign-in just returned."""
    st = status(store, now)
    if token is None:
        if st.stage != CONNECTED:
            return st
        token, why = _access(store, wire)
        if token is None:
            if why.startswith("refused"):
                return Status(NAME, REFUSED, ENVIRONMENT, f"Robinhood rejected the stored sign-in: {why}. It expired or "
                              "was withdrawn", "Run: broker_setup.py connect robinhood")
            return Status(NAME, st.stage, ENVIRONMENT, f"could not be verified now: {why}",
                          "Try again later: broker_setup.py verify robinhood", None, {"checked": NOT_VERIFIED})
    code, out = _rpc(wire, token, 1, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                                    "clientInfo": {"name": CLIENT_NAME, "version": "1"}})
    if code == 401:
        return Status(NAME, REFUSED, ENVIRONMENT, f"the agent endpoint refused the sign-in (HTTP 401){_why(out)}",
                      "Run: broker_setup.py connect robinhood")
    if code == 403:
        # 2026-12-13: 2 of 9 handshakes with the same stored sign-in were answered 403 (no reason this code could read
        # then) and each was followed, about a minute later, by one that was served. Cause not established. So a 403
        # is not evidence that the sign-in ended: it is reported as not verified, with Robinhood's own reason when it
        # gives one, and nothing is sent again from here.
        return Status(NAME, st.stage, ENVIRONMENT, f"the agent endpoint refused this request (HTTP 403){_why(out)}; one "
                      "refusal is not proof the sign-in ended (a later request has been served after one)",
                      "Run again: broker_setup.py verify robinhood   (if it repeats: broker_setup.py connect robinhood)",
                      None, {"checked": NOT_VERIFIED})
    if code != 200:
        return Status(NAME, st.stage, ENVIRONMENT, f"the agent endpoint did not answer the handshake (HTTP {code})",
                      "Try again later: broker_setup.py verify robinhood", None, {"checked": NOT_VERIFIED})
    _rpc(wire, token, 0, "notifications/initialized")
    code, out = _rpc(wire, token, 2, "tools/list")
    tools = ((out or {}).get("result") or {}).get("tools") if isinstance(out, dict) else None
    if code != 200 or not isinstance(tools, list):
        return Status(NAME, CONNECTED, ENVIRONMENT, "signed in; the tool list was not served", "", None,
                      {"account identity": NOT_VERIFIED, "checked": f"tool list HTTP {code}"})
    listed = [t for t in tools[:300] if isinstance(t, dict) and isinstance(t.get("name"), str) and re.fullmatch(TOOL_NAME, t["name"])]
    odd = len(tools) - len(listed)                       # names that are not plain: counted, never shown or called
    by_name = {t["name"]: t for t in listed}
    names = sorted(by_name)

    def marked_read_only(name: str) -> bool:
        """The endpoint marks it read-only and not destructive, and requires nothing but (NEEDS_ACCOUNT) the account."""
        t = by_name[name]
        a = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        need = schema.get("required") or []
        return (a.get("readOnlyHint") is True and a.get("destructiveHint") is not True and isinstance(need, list)
                and all(x == "account_number" and name in NEEDS_ACCOUNT for x in need))
    callable_now = [n for n in REVIEWED_READS if n in by_name and marked_read_only(n)]
    calls = iter(range(10, 10 + 1 + MAX_ACCOUNTS * len(NEEDS_ACCOUNT)))

    def call(name: str, args: dict) -> Any:
        c2, o2 = _rpc(wire, token, next(calls), "tools/call", {"name": name, "arguments": args})
        return o2 if c2 == 200 else None
    rows, listed_ok = [], False
    if "get_accounts" in callable_now:
        out = call("get_accounts", {})
        listed_ok, rows = tool_answer(out) is not None, account_rows(out)
    active = [a for a in rows if a.get("deactivated") is not True and a.get("permanently_deactivated") is not True]
    asked = active[:MAX_ACCOUNTS]
    answered = {n: sum(tool_answer(call(n, {"account_number": a["account_number"]})) is not None for a in asked)
                for n in NEEDS_ACCOUNT if n in callable_now and asked}

    def tails(some: list[dict]) -> str:
        return ", ".join(sorted(printable(a["account_number"])[-2:] for a in some))
    agentic = [a for a in rows if a.get("agentic_allowed") is True]
    if rows:
        identity = (f"yes: {len(rows)} account(s) answered, ending in {tails(rows)}; Robinhood marks {len(agentic)} of them open "
                    "to agent trading" + (f" (ending in {tails(agentic)})" if agentic else "")
                    + ("; this sign-in can read the others too" if len(rows) > len(agentic) else ""))
    elif "get_accounts" not in callable_now:
        identity = (f"signed in; {NOT_VERIFIED} beyond that: the account list (get_accounts) is not offered AND marked "
                    "read-only by the endpoint")
    else:
        identity = (f"signed in; {NOT_VERIFIED} beyond that: the account list (get_accounts) "
                    + ("answered with no account this check can read back" if listed_ok else "was asked and did not answer"))
    reads = [n for n in names if n.startswith("get_")]
    writes = [n for n in names if not n.startswith("get_")]

    def has(*words: str) -> list[str]:
        return [n for n in reads if any(w in n for w in words)]
    caps: dict[str, Any] = {
        "environment": "live: real account, beta interface (no paper environment)",
        "orders": ("disabled here: only the reviewed read tools are ever called; " +
                   (f"{len(writes)} other tool(s) exist on the endpoint and the request guard refuses them" if writes
                    else "the endpoint lists no other tool")
                   + "; the sign-in itself is not read-only (Robinhood offers one scope)"),
        "account identity": identity,
        "positions and balances": (
            ("yes: " if all(v == len(asked) for v in answered.values()) else "partly: ")
            + "; ".join(f"{n} answered for {v} of {len(asked)} account(s)" for n, v in answered.items())
            + (f"; {len(rows) - len(asked)} other account(s) not asked (deactivated, or past the first {MAX_ACCOUNTS})"
               if len(rows) > len(asked) else "") + "; no value is kept or shown") if answered and any(answered.values()) else
            (f"{NOT_VERIFIED}: asked for {len(asked)} account(s), none answered" if answered else
             f"tool(s) offered: {', '.join(has('portfolio', 'position', 'balance', 'account'))}; {NOT_VERIFIED} (no account to ask about)"
             if has("portfolio", "position", "balance", "account") else f"{UNAVAILABLE}: no such tool listed"),
        "market data": (f"tool(s) offered: {', '.join(has('quote'))} (freshness and entitlement not stated by the endpoint)"
                        if has("quote") else f"{UNAVAILABLE}: no quote tool listed"),
        "options data": (f"tool(s) offered: {', '.join(has('option'))}" if has("option") else f"{UNAVAILABLE}: no option tool listed"),
        "shortable / locate": (f"tool(s) offered: {', '.join(has('short', 'borrow', 'locate'))}" if has("short", "borrow", "locate")
                               else f"{UNAVAILABLE}: no short-availability or locate tool listed"),
        "sign-in": "renewed from the stored sign-in; its lifetime is not documented by Robinhood",
        "tools listed": f"{len(reads)} named get_*, {len(writes)} other" + (f", {odd} with an unreadable name" if odd else ""),
    }
    return Status(NAME, CONNECTED, ENVIRONMENT, st.detail if st.stage == CONNECTED else "signed in for this session only", "", None, caps)


def disconnect(store: Secrets, forget_app: bool = False) -> str:
    for n in ROTATING + (("robinhood_client_id", "robinhood_redirect_uri") if forget_app else ()):
        store.delete(n)
    return ("Robinhood: the stored sign-in was deleted from this machine. To withdraw access at Robinhood itself, "
            "remove the connected agent in your Robinhood account's Agentic Trading settings.")
