"""Charles Schwab: the official Trader API for an individual's own account (developer.schwab.com).

Sign-in is OAuth2 with an authorization code: the owner signs in on Schwab's own page; Schwab redirects the browser
to the app's registered callback with a code; the code is exchanged for a short access token (about 30 minutes) and
a refresh token (about 7 days). After 7 days the owner signs in again: Schwab offers no way around that.

What this module does: says which stage the connection is in, runs the sign-in (opens Schwab's page, receives the
redirect on this machine, exchanges the code, stores the refresh token in the keychain), verifies the connection
with read-only requests, and disconnects. What it cannot do: place, change or cancel an order.

Stored (keychain service ``sgt``; the same names ``sgt.brokers.schwab_auth`` reads):
``schwab_app_key``, ``schwab_app_secret`` (the developer app), ``schwab_callback_url`` (the app's registered
callback, not a secret), ``schwab_refresh_token``, ``schwab_refresh_issued_at``, ``schwab_login_at``.
"""
from __future__ import annotations

import contextlib
import math
import re
import secrets as pysecrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlparse

from sgt.brokers.connect import callback as cb
from sgt.brokers.connect.core import (
    CONNECTED,
    EXPIRED,
    NEEDS_APP,
    NEEDS_LOGIN,
    NOT_VERIFIED,
    REFUSED,
    UNAVAILABLE,
    KeychainSecrets,
    ReadOnlyHttp,
    Secrets,
    Status,
    clean_secret,
    printable,
)
from sgt.brokers.schwab_auth import AUTHORIZE_PATH, REFRESH_TTL_DAYS, SCHWAB_BASE_URL, TOKEN_PATH, basic_auth_header

NAME = "schwab"
DEFAULT_CALLBACK = "https://127.0.0.1:8182"
PORTAL = "https://developer.schwab.com"
ROTATING = ("schwab_refresh_token", "schwab_refresh_issued_at", "schwab_login_at")
APP = ("schwab_app_key", "schwab_app_secret")
SOON = timedelta(hours=36)
READY_STEPS = (f"App already approved (the portal shows it as Ready For Use)? Run: broker_setup.py connect schwab   and "
               f"paste its key, then its secret, at the two hidden prompts (portal: Dashboard, Apps, your app). The app's "
               f"registered callback must be exactly {DEFAULT_CALLBACK}; if the portal shows another, do not edit it "
               f"there (an edit sends the app back to review): add --callback <that URL> to the command. No app yet: ")
APP_STEPS = (READY_STEPS + f"at {PORTAL} (sign in with your Schwab login): register as an individual developer and create an app for "
             f"the Trader API. Product: the one that covers account reads (community documentation names it 'Accounts "
             f"and Trading Production' and says it covers market data too; that is not verified here, the portal refuses "
             f"automated reading, so read each product's own description there and add the market-data product only if quotes are not in "
             f"the first). Callback URL, exactly: {DEFAULT_CALLBACK} (HTTPS, no trailing slash). Wait until the portal "
             f"shows the app as ready for use, not only approved (this can take days). Then run: broker_setup.py connect schwab")


def _when(raw: str | None) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def status(store: Secrets, now: datetime | None = None) -> Status:
    """The stage as stored (no request is sent). ``verify`` is what asks Schwab."""
    now = now or datetime.now(timezone.utc)
    have = [bool(store.get(n)) for n in APP]
    if not all(have):
        part = "one of the app's two credentials is stored, the other is not" if any(have) else "no developer app is stored"
        return Status(NAME, NEEDS_APP, "live (Schwab has no paper environment)", part, APP_STEPS)
    if not store.get("schwab_refresh_token"):
        return Status(NAME, NEEDS_LOGIN, "live (Schwab has no paper environment)", "the app is stored; nobody has signed in",
                      "Run: broker_setup.py connect schwab   (your browser opens Schwab's sign-in page)")
    login = _when(store.get("schwab_login_at")) or _when(store.get("schwab_refresh_issued_at"))
    if login is None:
        return Status(NAME, NEEDS_LOGIN, "live (Schwab has no paper environment)", "a token is stored without its date",
                      "Run: broker_setup.py connect schwab")
    until = login + timedelta(days=REFRESH_TTL_DAYS)
    if now >= until:
        return Status(NAME, EXPIRED, "live (Schwab has no paper environment)",
                      f"the weekly sign-in lapsed {until:%Y-%m-%d %H:%M} UTC",
                      "Run: broker_setup.py connect schwab   (Schwab requires a new sign-in every 7 days)", until.isoformat())
    soon = " (within 36 hours: sign in again before then)" if until - now <= SOON else ""
    return Status(NAME, CONNECTED, "live (Schwab has no paper environment)",
                  f"signed in {login:%Y-%m-%d}; the next sign-in is due by {until:%Y-%m-%d %H:%M} UTC{soon}",
                  "Run: broker_setup.py connect schwab" if soon else "", until.isoformat())


def registered_callback(raw: str) -> str:
    """The callback URL as registered on the owner's Schwab app (not a secret), checked before it is stored: Schwab
    accepts only https, and the address must be exactly the registered one, so nothing is normalised. The loopback
    address with a port is received by this machine; any other https address works through the pasted-address
    fallback. The error never repeats the value."""
    v = (raw or "").strip()
    u = urlparse(v)
    if not v or len(v) > 200 or any(c.isspace() or not c.isprintable() for c in v) or u.scheme != "https" \
            or not u.hostname or u.fragment or u.username or u.password or u.query:
        raise ValueError("not a usable callback address (it must be the https address registered on the app, with "
                         "no query, fragment, sign-in part or spaces)")
    try:
        u.port
    except ValueError:
        raise ValueError("not a usable callback address (its port is not a number)") from None
    return v


def authorize_url(app_key: str, redirect_uri: str, state: str) -> str:
    return f"{SCHWAB_BASE_URL}{AUTHORIZE_PATH}?" + urlencode({"client_id": app_key, "redirect_uri": redirect_uri,
                                                               "response_type": "code", "state": state})


def code_from_pasted(pasted: str, state: str) -> str:
    """The code out of a redirected address pasted at the hidden prompt (the fallback when the local listener cannot
    be used). Refused when it carries another sign-in's state. The error never repeats the address."""
    q = parse_qs(urlparse((pasted or "").strip()).query)
    code, back = q.get("code", [None])[0], q.get("state", [None])[0]
    if not code:
        raise ValueError("no authorization code in the pasted address")
    if back is not None and back != state:
        raise ValueError("the pasted address belongs to another sign-in (its state does not match): start again")
    return code


def exchange(http: ReadOnlyHttp, store: Secrets, code: str, redirect_uri: str, now: datetime | None = None) -> str:
    """Trade the authorization code for tokens and store the refresh token. Returns "" on success, else the reason.
    One POST, never retried: a code is single-use, and a second try after a timeout proves nothing."""
    status_code, body = http.post_token(
        TOKEN_PATH, headers={"Authorization": basic_auth_header(store.get("schwab_app_key"), store.get("schwab_app_secret")),
                             "Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri})
    if status_code == 0:
        return f"Schwab did not answer ({body}); nothing was stored. Start the sign-in again"
    if status_code in (400, 401):
        return (f"Schwab refused the sign-in (HTTP {status_code}): the code was already used or has expired, or the "
                f"app's key, secret or callback address do not match the app. Nothing was stored. If the key or secret "
                f"was mistyped: broker_setup.py disconnect schwab --forget-app, then connect schwab again")
    if status_code != 200 or not isinstance(body, dict) or not body.get("refresh_token") or not body.get("access_token"):
        return f"Schwab's answer was not usable (HTTP {status_code}); nothing was stored"
    at = (now or datetime.now(timezone.utc)).isoformat()
    with _refresh_lock():                # the same lock every Schwab refresh holds: a refresh in another process
        store.put("schwab_refresh_token", str(body["refresh_token"]))        # cannot interleave with a new sign-in
        store.put("schwab_refresh_issued_at", at)
        store.put("schwab_login_at", at)
    return ""


@contextlib.contextmanager
def _refresh_lock():
    """The cross-process lock of ``sgt.brokers.schwab_auth`` (same file), held while a new sign-in is stored."""
    import fcntl
    import os

    from sgt.brokers.schwab_auth import _LOCK_FILENAME
    from sgt.config import get_settings

    folder = get_settings().data_dir
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, _LOCK_FILENAME), "w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def connect(store: Secrets, http: ReadOnlyHttp, *, ask: Callable[[str], str], say: Callable[[str], None],
            open_browser: Callable[[str], Any], wait=cb.wait_for_code, now: datetime | None = None) -> bool:
    """The whole sign-in. ``ask`` is a hidden prompt (nothing typed there is echoed or logged). True when a refresh
    token was stored. Every way of stopping part-way leaves what was already valid and stores nothing new."""
    for name, what in (("schwab_app_key", "Schwab app key"), ("schwab_app_secret", "Schwab app secret")):
        if not store.get(name):
            try:
                store.put(name, clean_secret(ask(f"{what} (from your app at {PORTAL}; input is hidden): "), what))
            except ValueError as exc:
                say(f"Not stored: {exc}.")
                return False
    redirect = store.get("schwab_callback_url") or DEFAULT_CALLBACK
    say(f"Callback address in use: {redirect} (it must be exactly the one registered on your Schwab app; another: "
        f"broker_setup.py connect schwab --callback <that URL>).")
    state = pysecrets.token_urlsafe(24)
    url = authorize_url(store.get("schwab_app_key"), redirect, state)
    code = None
    if cb.loopback_port(redirect) is not None:
        # 2026-12-12: the browser goes to this machine's own address first, so its certificate warning is accepted
        # before Schwab issues its short-lived code (``callback.START_PATH``)
        say(f"Your browser opens this machine's own address first ({redirect}) and warns about its certificate: that is "
            f"expected (it is this machine), choose to continue (Chrome: Advanced, then Proceed to 127.0.0.1; Safari: "
            f"Show Details, then visit this website). It then goes on to Schwab's sign-in page by itself. After you "
            f"approve there, Schwab sends the browser back here and this machine receives it.")
        got = wait(redirect, state, on_ready=lambda: open_browser(cb.start_address(redirect)), start_url=url)
        code = got.code
        if code is None:
            say(f"No sign-in was received: {got.reason}.")
    if code is None:
        say("Fallback: sign in in the browser, then copy the FULL address of the page you land on (the page itself may "
            "fail to load: the address is what matters) and paste it at the prompt below right away: the code in it is "
            "short-lived (input is hidden; it is not shown or kept).")
        open_browser(url)
        try:
            code = code_from_pasted(ask("Redirected address: "), state)
        except ValueError as exc:
            say(f"Sign-in not completed: {exc}. Nothing was stored.")
            return False
    why = exchange(http, store, code, redirect, now)
    if why:
        say(why + ".")
        return False
    say("Signed in. The refresh token is in the keychain (not shown). Verifying the connection next.")
    return True


def _token(store: Secrets, client=None, now: datetime | None = None) -> tuple[str | None, str]:
    """A fresh access token (kept in memory only), or (None, why). Taken through the ONE token manager every Schwab
    process uses (``sgt.brokers.schwab_auth``): it holds the cross-process lock and stores a rotated refresh token
    before the new access token is used, so this check can never spend a token another process is using.

    2026-12-12: the manager judges the 7 days at ``now``, the same moment ``status`` judged them at. It used to read
    the machine's clock on its own, so the two could disagree, and the tests of this path (fixed dates) began to fail
    on the day those dates became seven days old."""
    clock = (lambda: now) if now is not None else None
    import asyncio
    import re

    from sgt.brokers.schwab_auth import SchwabTokenManager
    from sgt.core.interfaces import BrokerAuthError

    async def go() -> tuple[str | None, str]:
        # The real keychain: the manager's own secret wiring (it also knows the file store of a headless host).
        # Anything else (tests): the store handed in.
        mgr = (SchwabTokenManager(client=client, clock=clock) if isinstance(store, KeychainSecrets) else
               SchwabTokenManager(client=client, clock=clock, secret_get=lambda n, required=True: store.get(n),
                                  secret_set=store.put))
        try:
            return await mgr.access_token(), ""
        except BrokerAuthError as exc:
            m = re.search(r"HTTP (\d{3})", str(exc))
            code = int(m.group(1)) if m else None
            if code is not None and (code == 429 or code >= 500):
                return None, f"Schwab is not available right now (HTTP {code})"
            if code is None and "refresh failed" in str(exc):
                return None, "Schwab did not answer the token request"
            return None, f"refused ({'HTTP ' + str(code) if code else 'no usable sign-in'})"
        finally:
            if client is None:
                await mgr.close()
    return asyncio.run(go())


MAX_ACCOUNTS, MAX_POSITIONS = 10, 200
HOLDINGS_SOURCE = "Schwab Trader API, read-only (GET accounts with positions)"


def _num(x: object) -> float | None:
    """A finite number, else None (a bool is not a number; a broker's string is not trusted to be one)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if math.isfinite(x) and abs(x) < 1e12 else None


def holdings(body: object) -> list[dict]:
    """What the accounts answer says each account holds, for the owner's own page (owner brief 2026-12-18 #69: "A
    disabled SGT order switch does not establish that my broker accounts have no holdings"). Read-only facts as the
    broker gave them: account type, three balance fields, and each position's symbol, asset type, signed quantity,
    market value and average price. An account is named by its LAST TWO DIGITS only: no account number, no hash.
    A field that is absent or not a finite number is None ("not given"), never 0. Bounded; a wrong shape gives []."""
    out: list[dict] = []
    for a in (body if isinstance(body, list) else [])[:MAX_ACCOUNTS]:
        acct = a.get("securitiesAccount") if isinstance(a, dict) else None
        if not isinstance(acct, dict):
            continue
        digits = re.sub(r"\D", "", printable(acct.get("accountNumber") or "", 40))
        bal = acct.get("currentBalances") if isinstance(acct.get("currentBalances"), dict) else {}
        positions = []
        raw = acct.get("positions") if isinstance(acct.get("positions"), list) else []
        for p in raw[:MAX_POSITIONS]:
            inst = p.get("instrument") if isinstance(p, dict) and isinstance(p.get("instrument"), dict) else None
            if inst is None:
                continue
            long_q, short_q = _num(p.get("longQuantity")), _num(p.get("shortQuantity"))
            positions.append({
                "symbol": re.sub(r"\s+", " ", printable(inst.get("symbol") or "?", 32)).strip() or "?",
                "asset": printable(inst.get("assetType") or "not given", 24),
                "qty": None if long_q is None and short_q is None else (long_q or 0.0) - (short_q or 0.0),
                "value": _num(p.get("marketValue")), "avg_price": _num(p.get("averagePrice"))})
        out.append({"label": f"account ending {digits[-2:]}" if len(digits) >= 2 else "account (ending not given)",
                    "type": printable(acct.get("type") or "not given", 20),
                    "cash": _num(bal.get("cashBalance")), "available": _num(bal.get("cashAvailableForTrading")),
                    "value": _num(bal.get("liquidationValue")),
                    "positions": positions, "more_positions": max(0, len(raw) - MAX_POSITIONS)})
    return out


def verify(store: Secrets, http: ReadOnlyHttp, now: datetime | None = None, symbol: str = "AAPL",
           token_client=None, holdings_sink: Callable[[list[dict]], None] | None = None) -> Status:
    """Ask Schwab, read-only, what this connection can do. Each capability is "yes" with what was seen, "unavailable"
    with the HTTP status, or "not verified". A sign-in that works proves none of the others.

    ``holdings_sink`` (the runner's check only): handed what the accounts answer holds (``holdings``), from the SAME
    request this check already makes; it is never put in the Status, whose capabilities are printed and saved."""
    st = status(store, now)
    if st.stage not in (CONNECTED,):
        return st
    token, why = _token(store, token_client, now)
    if token is None:
        if why.startswith("refused"):
            return Status(NAME, REFUSED, st.environment, f"Schwab rejected the stored sign-in: {why}. It was revoked, "
                          "the app was changed, or the 7 days are over",
                          "Run: broker_setup.py connect schwab", st.expires_at)
        return Status(NAME, st.stage, st.environment, f"could not be verified now: {why}", "Try again later: "
                      "broker_setup.py verify schwab", st.expires_at, {"checked": NOT_VERIFIED})
    h = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    caps: dict[str, Any] = {"environment": "live: real account (Schwab offers no paper or sandbox environment)",
                            "orders": "disabled here: this check sends no order request"}
    code, body = http.get("/trader/v1/accounts/accountNumbers", headers=h)
    n = len(body) if code == 200 and isinstance(body, list) else None
    # the last two digits only: enough for the owner to see it is the login they meant, never a number
    ends = ", ".join(sorted(printable(a.get("accountNumber"))[-2:] for a in body
                            if isinstance(a, dict) and a.get("accountNumber"))) if n else ""
    caps["account identity"] = (f"yes: {n} account(s) linked to this sign-in" + (f", ending in {ends}" if ends else "")
                                + " (numbers not shown)") if n is not None else f"{UNAVAILABLE} (HTTP {code})"
    code, body = http.get("/trader/v1/accounts", headers=h, params={"fields": "positions"})
    if code == 200 and isinstance(body, list):
        accts = [a["securitiesAccount"] for a in body if isinstance(a, dict) and isinstance(a.get("securitiesAccount"), dict)]
        kinds = sorted({printable(a.get("type"), 20) for a in accts})
        npos = sum(len(a["positions"]) for a in accts if isinstance(a.get("positions"), list))
        caps["positions and balances"] = f"yes: {len(accts)} account(s), type {', '.join(kinds) or 'not given'}, {npos} position(s)"
        caps["account permissions"] = ("margin account present" if "MARGIN" in kinds else "cash account(s) only: no short selling"
                                       ) + "; option level and short approval are not given by this answer"
        if holdings_sink is not None:
            holdings_sink(holdings(body))
    else:
        caps["positions and balances"] = f"{UNAVAILABLE} (HTTP {code})"
    code, body = http.get("/marketdata/v1/quotes", headers=h, params={"symbols": symbol, "fields": "quote,reference"})
    q = (body or {}).get(symbol) if code == 200 and isinstance(body, dict) else None
    if isinstance(q, dict):
        quote = q.get("quote") if isinstance(q.get("quote"), dict) else {}
        ref = q.get("reference") if isinstance(q.get("reference"), dict) else {}
        ms = quote.get("quoteTime") or quote.get("tradeTime")
        age = f"{max(0.0, ((now or datetime.now(timezone.utc)).timestamp() - ms / 1000)):.0f} s old" if isinstance(ms, (int, float)) else "age not given"
        caps["market data"] = f"yes: quote served ({'real time' if q.get('realtime') else 'NOT marked real time'}; {age})"
        short = [k for k in ("isShortable", "isHardToBorrow", "htbQuantity", "htbRate") if k in ref]
        caps["shortable / locate"] = (f"fields present on a quote: {', '.join(short)} (a broker's flag, not a locate)" if short
                                      else f"{UNAVAILABLE}: no shortable or locate field in the quote")
    else:
        caps["market data"] = f"{UNAVAILABLE} (HTTP {code}): the app may lack the Market Data product"
        caps["shortable / locate"] = NOT_VERIFIED
    code, body = http.get("/marketdata/v1/chains", headers=h, params={"symbol": symbol, "strikeCount": 1})
    caps["options data"] = ("yes: option chain served" if code == 200 and isinstance(body, dict) and body.get("status") != "FAILED"
                            else f"{UNAVAILABLE} (HTTP {code})")
    caps["sign-in"] = f"owner signs in again by {st.expires_at[:16].replace('T', ' ')} UTC (every 7 days; Schwab's rule)"
    return Status(NAME, CONNECTED, st.environment, st.detail, st.next_action, st.expires_at, caps)


def disconnect(store: Secrets, forget_app: bool = False) -> str:
    for n in ROTATING + (APP + ("schwab_callback_url",) if forget_app else ()):
        store.delete(n)
    return ("Schwab: the stored sign-in was deleted from this machine" + (" with the app's key and secret" if forget_app else "")
            + ". That is our copy only: it does not withdraw the app's authorization at Schwab. To withdraw it there, "
              "remove the app's access under your Schwab login, or delete the app in the developer portal (where Schwab "
              "lists it was not verified here: its pages refuse automated reading).")
