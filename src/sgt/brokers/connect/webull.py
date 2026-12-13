"""Webull (US): the official OpenAPI for an individual's own account (developer.webull.com).

What Webull's own pages say (read 2026-12-04): an individual applies in the Developer Console ("Access Credentials"
-> "API Keys" -> "Apply for API Service"), needs an opened Webull brokerage account, and waits "1 to 2 business days
at the earliest"; the App Key and App Secret "can only be generated and viewed once"; the key's permissions are
"Market Data and Trading" and NO read-only key is offered, so read-only is enforced here (the client is built with
``orders="none"`` and this module calls only reads and the two token endpoints). With verification switched on for
the app, a token is created (status PENDING), approved by the owner in the Webull App within 5 minutes (NORMAL), and
becomes INVALID after 15 consecutive days without an API call. A sandbox ("paperTrade") exists with its own keys:
"Production credentials do not work in the test environment", and its market data is 15 minutes delayed.

Where the keys may live: Webull's FAQ says "Do not upload or store your App Key and App Secret on third-party
platforms or hosted services ... Run your code on your own computer or your own server". This module stores them in
the keychain of the machine it runs on and sends them nowhere else.

Token requests (from Webull's own SDK 3.1.2, read not run): ``POST /auth/tokens/create`` with body ``{"token":
<existing token, optional>}`` and ``POST /auth/tokens/check`` with body ``{"token": ...}``; each answers
``{"token", "expires", "status"}`` by the SDK's reading; the FAQ (read 2026-12-06) names the expiry ``expires_at``
(Unix milliseconds). Both names are accepted.

Stored: ``webull_app_key``, ``webull_app_secret``, ``webull_access_token``, ``webull_token_expires`` (production);
``webull_sandbox_app_key``, ``webull_sandbox_app_secret`` (the simulated environment), and
``webull_sandbox_access_token`` only when the sandbox itself refused a call made without one.

2026-12-13 (Webull's token page, read that day): "Tokens created in the test environment are valid by default - no
2FA verification is needed", and its application page: "The sandbox form does not include 2FA verification". The
pages do not say whether a sandbox call WITHOUT a token is accepted, so the check asks without one first; refused,
it creates a sandbox token once (same two token endpoints, sandbox host, sandbox keys), keeps it only if Webull
marks it NORMAL, and asks again. A second refusal is reported with Webull's own reason.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Callable

from sgt.brokers.connect.core import (
    CONNECTED,
    EXPIRED,
    NEEDS_APP,
    NEEDS_LOGIN,
    NOT_VERIFIED,
    REFUSED,
    UNAVAILABLE,
    Secrets,
    Status,
    clean_secret,
    printable,
)
from sgt.brokers.webull_client import WebullClient
from sgt.core.interfaces import BrokerAuthError, BrokerError, BrokerRejectedError, BrokerUnavailableError

NAME = "webull"
PORTAL = "https://developer.webull.com"
P_CREATE, P_CHECK = "/auth/tokens/create", "/auth/tokens/check"
TOKEN_CALLS = (P_CREATE, P_CHECK)       # the only paths this module sends through the client's generic ``call``
POLL_S, APPROVE_S = 5.0, 300.0
ENV = {False: "live", True: "sandbox (simulated; quotes 15 minutes delayed)"}
# 2026-12-12 (Webull's own pages, read that day; developer.webull.com/apis/docs/authentication/IndividualApplicationAPI/
# and webull.com/help/faq/10512): the application needs an opened brokerage account with "a minimum net account value of
# $100" and is "reviewed based on your risk profile and trading history"; "a confirmation email will be sent"; the
# form after approval has four entries and no callback or redirect field.
APP_STEPS = ("At www.webull.com (signed in): your avatar -> Developer Console -> Access Credentials -> API Keys -> Apply "
             "for API Service (needs an opened Webull brokerage account with at least $100 net value; review 1 to 2 "
             "business days; Webull emails the result, and the status is on that API Keys page). When approved: Register "
             "an API Application there (Application Name: any; API Permissions: Market Data and Trading, the only "
             "choice; IP address segments: leave empty; Enable 2FA Verification: leave on; there is no callback field), "
             "then Generate Key (Webull asks for an SMS code and your trading password): the key and secret are shown "
             "ONCE. Then run: broker_setup.py connect webull   and approve the token in the Webull App within 5 "
             "minutes (Menu -> Messages -> OpenAPI Notifications -> Check Now -> Authorize)")
SANDBOX_STEPS = ("In the Developer Console switch to paperTrade -> Apply for OpenAPI for PaperTrade (approved in a "
                 "few minutes), generate its key. Then run: broker_setup.py connect webull --sandbox")
SANDBOX_TOKEN = "webull_sandbox_access_token"
Factory = Callable[..., WebullClient]


def _names(sandbox: bool) -> tuple[str, str]:
    pre = "webull_sandbox" if sandbox else "webull"
    return f"{pre}_app_key", f"{pre}_app_secret"


def _client(store: Secrets, sandbox: bool, factory: Factory | None, token: str | None = None) -> WebullClient:
    key, secret = (store.get(n) for n in _names(sandbox))
    # orders="none": place, replace and cancel are refused inside the client, on either host
    return (factory or WebullClient)(app_key=key, app_secret=secret, sandbox=sandbox, orders="none",
                                     access_token=token or store.get(SANDBOX_TOKEN if sandbox else "webull_access_token"))


def status(store: Secrets, now: datetime | None = None, sandbox: bool = False) -> Status:
    now = now or datetime.now(timezone.utc)
    have = [bool(store.get(n)) for n in _names(sandbox)]
    if not all(have):
        part = "one of the two app credentials is stored, the other is not" if any(have) else "no app key is stored"
        return Status(NAME, NEEDS_APP, ENV[sandbox], part, SANDBOX_STEPS if sandbox else APP_STEPS)
    if sandbox:
        return Status(NAME, CONNECTED, ENV[True], "sandbox keys are stored (the sandbox asks for no approval in the Webull App)", "")
    if not store.get("webull_access_token"):
        return Status(NAME, NEEDS_LOGIN, ENV[False], "the app key is stored; no token has been approved",
                      "Run: broker_setup.py connect webull   (then approve the request in the Webull App within 5 minutes)")
    try:
        until = datetime.fromtimestamp(int(store.get("webull_token_expires") or 0) / 1000, timezone.utc)
    except (ValueError, OverflowError, OSError):
        until = None
    if until is not None and until.year > 2000 and now >= until:
        return Status(NAME, EXPIRED, ENV[False], f"the token's date passed ({until:%Y-%m-%d %H:%M} UTC)",
                      "Run: broker_setup.py connect webull   (and approve it in the Webull App)", until.isoformat())
    return Status(NAME, CONNECTED, ENV[False],
                  "a token is stored; Webull invalidates it after 15 consecutive days without an API call",
                  "", until.isoformat() if until is not None and until.year > 2000 else None)


def connect(store: Secrets, *, ask: Callable[[str], str], say: Callable[[str], None], sandbox: bool = False,
            factory: Factory | None = None, sleep=asyncio.sleep, approve_s: float = APPROVE_S) -> bool:
    """Store the app's key and secret (hidden prompts) and, for the real account, create a token and wait for the
    owner to approve it in the Webull App. True when the connection has everything it needs. Nothing is stored for a
    token Webull did not mark NORMAL."""
    for name, what in zip(_names(sandbox), ("Webull App Key", "Webull App Secret")):
        if not store.get(name):
            try:
                store.put(name, clean_secret(ask(f"{what}{' (paperTrade)' if sandbox else ''} (input is hidden): "), what))
            except ValueError as exc:
                say(f"Not stored: {exc}.")
                return False
    if sandbox:
        say("Sandbox keys stored. Verifying next.")
        return True

    async def go() -> bool:
        c = _client(store, False, factory, token=None)
        try:
            try:
                tok = await _token_call(c, P_CREATE, body={"token": store.get("webull_access_token")} if store.get("webull_access_token") else {})
            except BrokerAuthError:
                say("Webull refused the app key or secret (HTTP 401/403). Nothing more was stored. If they were typed "
                    "wrongly: broker_setup.py disconnect webull --forget-app, then connect again.")
                return False
            except BrokerRejectedError as exc:
                say(f"Webull did not create a token ({printable(str(exc)[-60:])}). If verification is switched off for your "
                    "app no token is needed: run broker_setup.py verify webull.")
                return False
            except BrokerError as exc:
                say(f"Webull is not reachable right now ({type(exc).__name__}). Nothing was stored; try again.")
                return False
            if not isinstance(tok, dict) or not tok.get("token") or tok.get("status") is None:
                say("Webull's answer to the token request was not usable. Nothing was stored.")
                return False
            waited = 0.0
            if tok["status"] != "NORMAL":
                say("Open the Webull App on your phone: Menu -> Messages -> OpenAPI Notifications -> the newest message -> "
                    "Check Now -> Authorize (you have 5 minutes). Waiting…")
            while tok["status"] != "NORMAL" and waited < approve_s:
                await sleep(POLL_S)
                waited += POLL_S
                try:
                    got = await _token_call(c, P_CHECK, body={"token": tok["token"]})
                except BrokerUnavailableError:
                    continue                             # a blip while waiting is not a refusal
                except BrokerError:
                    break
                if isinstance(got, dict) and got.get("status") is not None:
                    tok = {**tok, **{k: got[k] for k in ("status", "expires", "expires_at") if k in got}}
                if tok["status"] in ("EXPIRED", "INVALID"):
                    break
            if tok["status"] != "NORMAL":
                say(f"The token was not approved (Webull says: {printable(tok['status'], 20)}). Nothing was stored. Run "
                    "connect again and approve it in the app within 5 minutes.")
                return False
            store.put("webull_access_token", str(tok["token"]))
            # Webull's FAQ (read 2026-12-06) names the field expires_at; its SDK 3.1.2 reads expires: either is taken
            store.put("webull_token_expires", str(tok.get("expires_at") or tok.get("expires") or ""))
            say("Token approved and stored in the keychain (not shown). Verifying next.")
            return True
        finally:
            await c.close()
    return asyncio.run(go())


async def _sandbox_token(c: WebullClient) -> str | None:
    """One token request on the sandbox host. The token, only when Webull marks it NORMAL; None for anything else
    (refused, unreachable, pending, unusable answer): the caller then reports the first refusal."""
    if not c.sandbox:
        raise PermissionError("the sandbox token is asked of the sandbox host only")
    try:
        tok = await _token_call(c, P_CREATE, body={})
    except BrokerError:
        return None
    ok = isinstance(tok, dict) and isinstance(tok.get("token"), str) and tok["token"] and tok.get("status") == "NORMAL"
    return tok["token"] if ok else None


async def _token_call(c: WebullClient, path: str, body: dict) -> Any:
    """The client's own guard refuses only the order paths. This module is stricter: the token endpoints, nothing else."""
    if path not in TOKEN_CALLS:
        raise PermissionError("only the two token endpoints are ever sent through the generic call")
    return await c.call("POST", path, body=body)


def _first_account(accounts: Any) -> str | None:
    rows = accounts if isinstance(accounts, list) else (accounts.get("data") or accounts.get("accounts") or []) \
        if isinstance(accounts, dict) else []
    return next((a["account_id"] for a in rows if isinstance(a, dict) and isinstance(a.get("account_id"), str)), None)


def verify(store: Secrets, now: datetime | None = None, sandbox: bool = False, factory: Factory | None = None,
           symbol: str = "AAPL") -> Status:
    """Ask Webull, read-only, what this connection can do. Uses only the keys of the environment asked for: the
    sandbox's keys are never sent to the production host, nor the other way round."""
    st = status(store, now, sandbox)
    if st.stage == NEEDS_APP or st.stage == EXPIRED:
        return st

    async def go() -> Status:
        c = _client(store, sandbox, factory)
        caps: dict[str, Any] = {"environment": ("sandbox: simulated account, quotes 15 minutes delayed" if sandbox else
                                                "live: real account"),
                                "orders": "disabled here: the client refuses place, replace and cancel (the key itself "
                                          "carries trading permission; Webull offers no read-only key)"}
        try:
            try:
                try:
                    accounts = await c.accounts()
                except (BrokerAuthError, BrokerRejectedError):       # the pages do not say which code a missing token gets
                    if not sandbox:
                        raise
                    token = await _sandbox_token(c)          # None: the sandbox gave no usable token; the refusal stands
                    if token is None:
                        raise
                    store.put(SANDBOX_TOKEN, token)
                    await c.close()
                    c = _client(store, True, factory, token=token)
                    accounts = await c.accounts()
                    caps["token"] = "the sandbox asked for a token: one was created (no approval needed there) and stored"
            except BrokerAuthError as exc:
                why = printable(str(exc).partition("refused)")[2].lstrip(": "), 120)
                return Status(NAME, REFUSED if store.get("webull_access_token") or sandbox else NEEDS_LOGIN, ENV[sandbox],
                              "Webull refused the key, the signature or the token (HTTP 401/403)"
                              + (f"; Webull says: {why}" if why else ""),
                              ("Check that the key pasted is the paperTrade one (production keys do not work in the "
                               "sandbox). To paste again: broker_setup.py disconnect webull --sandbox, then connect "
                               "webull --sandbox") if sandbox else "Run: broker_setup.py connect webull", st.expires_at)
            except BrokerRejectedError as exc:
                # 2026-12-13: an answer that is neither served nor an authorization refusal (Webull's 417 "business
                # logic error" and the like) is reported with its reason, never as a traceback and never as connected
                return Status(NAME, REFUSED, ENV[sandbox],
                              f"Webull did not serve the account list: {printable(str(exc).partition(': ')[2], 160)}",
                              f"Run again later: broker_setup.py verify webull{' --sandbox' if sandbox else ''}   (if it "
                              "repeats, the reason above is Webull's own)", st.expires_at)
            except BrokerUnavailableError as exc:
                return Status(NAME, st.stage, ENV[sandbox], f"could not be verified now: {printable(str(exc)[-40:])}",
                              "Try again later: broker_setup.py verify webull", st.expires_at, {"checked": NOT_VERIFIED})
            acct = _first_account(accounts)
            n = len(accounts) if isinstance(accounts, list) else len((accounts or {}).get("data") or []) if isinstance(accounts, dict) else 0
            caps["account identity"] = f"yes: {n or 1} account(s) answered (ids not shown)" if acct else f"{UNAVAILABLE}: no account in the answer"
            for name, call in (("positions and balances", lambda: _both(c, acct)),
                               ("market data", lambda: c.snapshot([symbol]))):
                try:
                    out = await call() if acct or name == "market data" else None
                    caps[name] = ("yes: balance and positions served" if name.startswith("positions") else
                                  "yes: a stock snapshot was served" + ("" if not sandbox else " (15 minutes delayed in the sandbox)")
                                  ) if out is not None else NOT_VERIFIED
                except BrokerAuthError:
                    caps[name] = f"{UNAVAILABLE}: refused (HTTP 401/403)" + (
                        "; stock quotes need the Nasdaq Basic non-display subscription for OpenAPI" if name == "market data" else "")
                except BrokerRejectedError as exc:
                    caps[name] = f"{UNAVAILABLE}: {printable(str(exc)[-50:])}" + (
                        "; stock quotes need the Nasdaq Basic non-display subscription for OpenAPI" if name == "market data" else "")
                except BrokerUnavailableError:
                    caps[name] = NOT_VERIFIED + " (rate limit or outage)"
            caps["options data"] = NOT_VERIFIED + ": needs the OPRA non-display subscription; not asked by this check"
            caps["shortable / locate"] = f"{UNAVAILABLE}: no short-availability or locate call is documented for this API"
            caps["sign-in"] = ("no approval in the Webull App is needed in the sandbox" if sandbox else
                               "the token stays valid while an API call is made at least every 15 days; a new one needs "
                               "the owner's approval in the Webull App")
            return Status(NAME, CONNECTED, ENV[sandbox], st.detail, "", st.expires_at, caps)
        finally:
            await c.close()
    return asyncio.run(go())


async def _both(c: WebullClient, acct: str) -> bool:
    await c.balance(acct)
    await c.positions(acct)
    return True


def disconnect(store: Secrets, forget_app: bool = False, sandbox: bool = False) -> str:
    names = (SANDBOX_TOKEN,) if sandbox else ("webull_access_token", "webull_token_expires")
    for n in names + (_names(sandbox) if forget_app or sandbox else ()):
        store.delete(n)
    return (f"Webull{' sandbox' if sandbox else ''}: removed from this machine" + (" with the app key and secret" if forget_app or sandbox else " (the token)")
            + ". That is our copy only: to withdraw access at Webull itself, reset or delete the key in the Developer Console.")
