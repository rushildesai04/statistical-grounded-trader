"""One command for the three broker connections: Charles Schwab, Webull, Robinhood. Connectivity only.

    python scripts/broker_setup.py                         # where each connection stands, and the one next step
    python scripts/broker_setup.py setup                   # ONE guided pass over all three: does what can be done now
    python scripts/broker_setup.py preflight               # what can be checked before any key exists (no credential)
    python scripts/broker_setup.py connect schwab          # sign in (your browser opens the broker's own page)
    python scripts/broker_setup.py connect webull          # store the app key, approve the token in the Webull App
    python scripts/broker_setup.py connect webull --sandbox
    python scripts/broker_setup.py connect robinhood
    python scripts/broker_setup.py verify                  # ask each connected broker, read-only, what it can do
    python scripts/broker_setup.py disconnect schwab       # delete the stored sign-in (--forget-app: the app key too)

It cannot place, change or cancel an order, move money or accept an agreement. Keys and secrets are typed at hidden
prompts in THIS terminal and go to the keychain; nothing typed here is shown, logged or sent anywhere but the
broker. Passwords, two-factor codes and consent are entered only on the broker's own page or app. Never paste a key,
a secret, a code or a token into a chat.
"""
from __future__ import annotations

import argparse
import getpass
import sys
import webbrowser
from datetime import datetime, timezone

from sgt.brokers.connect import core, robinhood, schwab, webull
from sgt.brokers.connect.core import KeychainSecrets, ReadOnlyHttp, Status

BROKERS = ("schwab", "webull", "robinhood")
ORDER = ("environment", "account identity", "account permissions", "positions and balances", "market data",
         "options data", "shortable / locate", "orders", "sign-in", "tools listed", "checked")


def scrub(text: str, store) -> str:
    """Whatever is about to be printed, with any stored secret's value replaced (a last guard: nothing should carry
    one in the first place)."""
    for name in ("schwab_app_key", "schwab_app_secret", "schwab_refresh_token", "webull_app_key", "webull_app_secret",
                 "webull_access_token", "webull_sandbox_app_key", "webull_sandbox_app_secret", "robinhood_refresh_token",
                 "robinhood_client_id"):
        v = store.get(name)
        if v and len(v) >= 6 and v in text:
            text = text.replace(v, "<hidden>")
    return text


def statuses(store, now, sandbox: bool = False) -> list[Status]:
    return [schwab.status(store, now), webull.status(store, now, sandbox), robinhood.status(store, now)]


def show(st: Status, say) -> None:
    say(f"\n{st.broker.upper():10s} {st.stage}   [{st.environment}]")
    if st.detail:
        say(f"  {st.detail}")
    caps = st.capabilities or core.load_capabilities(st.broker) or {}
    for k in [k for k in ORDER if k in caps] + sorted(k for k in caps if k not in ORDER and k not in ("broker", "verified_at")):
        say(f"    {k:24s} {caps[k]}")
    if caps.get("verified_at") and not st.capabilities:
        say(f"    (as last verified {str(caps['verified_at'])[:16].replace('T', ' ')} UTC; run verify to ask again)")
    if st.next_action:
        say(f"  NEXT: {st.next_action}")


def do_verify(broker: str, store, now, sandbox: bool, token: str | None = None) -> Status:
    if broker == "schwab":
        http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,))
        try:
            st = schwab.verify(store, http, now)
        finally:
            http.close()
    elif broker == "webull":
        st = webull.verify(store, now, sandbox)
    else:
        wire = robinhood.Wire()
        try:
            st = robinhood.verify(store, wire, token, now)
        finally:
            wire.close()
    if st.stage == core.CONNECTED and st.capabilities and "checked" not in st.capabilities:
        try:
            core.save_capabilities(broker + ("_sandbox" if sandbox and broker == "webull" else ""), st.capabilities, now=now)
        except ValueError as exc:
            st.capabilities = {"checked": f"not saved: {exc}"}
    return st


def do_connect(broker: str, store, now, sandbox: bool, *, ask, say, open_browser) -> tuple[bool, str | None]:
    """Run one broker's sign-in. (connected, the Robinhood access token for the check that follows or None)."""
    if broker == "schwab":
        http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,))
        try:
            return schwab.connect(store, http, ask=ask, say=say, open_browser=open_browser, now=now), None
        finally:
            http.close()
    if broker == "webull":
        return webull.connect(store, ask=ask, say=say, sandbox=sandbox), None
    wire = robinhood.Wire()
    try:
        token = robinhood.connect(store, wire, say=say, open_browser=open_browser, now=now)
    finally:
        wire.close()
    return token is not None, token


def checklist(store, now, sandbox: bool, say) -> int:
    todo = [st for st in statuses(store, now, sandbox) if st.next_action]
    say("\nYour checklist: " + ("nothing; every connection is in place." if not todo else ""))
    for k, st in enumerate(todo, 1):
        say(f"  {k}. {st.broker}: {st.next_action}")
    return len(todo)


# The broker's own page for the step only the owner can do there. Opened in the browser on a typed "y", never read
# by this program (Schwab's portal refuses automated reading; none of them is scraped).
OFFICIAL = {"schwab": ("https://developer.schwab.com", "Schwab's developer portal (create the app; callback exactly "
                       + schwab.DEFAULT_CALLBACK + ")"),
            "webull": ("https://developer.webull.com", "Webull's developer site (apply for API service, generate the key)"),
            "robinhood": ("https://robinhood.com", "Robinhood (switch on Agentic Trading in your account, if you accept its terms)")}
WHERE = ("Where this lives: every key and sign-in is in THIS Mac's keychain. The cloud runner holds no broker key and "
         "no book reads a broker: a connection made here is a local read-only link, not an unattended integration.")
QUESTION = {core.NEEDS_APP: "Do you have this broker's approved app key and secret at hand now",
            core.NEEDS_LOGIN: "Sign in to this broker now (your browser or its app will ask you to approve)",
            core.EXPIRED: "The stored sign-in has expired. Sign in again now"}


def guided(store, now, sandbox: bool, *, ask, say, open_browser, confirm) -> int:
    """One pass over the three brokers, in order. A broker that is connected is checked (read-only). One that can
    move forward now is offered, and done only on a typed "y": nothing is opened, asked or stored otherwise. One
    that waits on the broker (an approval) is left with its next step. A broker that fails never stops the others."""
    say("Guided setup: Schwab, then Webull, then Robinhood. Connectivity only; no order can be sent from here.")
    for b in BROKERS:
        st = {s.broker: s for s in statuses(store, now, sandbox)}[b]
        say(f"\n--- {b.upper()}: {st.stage}" + (f" ({st.detail})" if st.detail else ""))
        try:
            if st.stage == core.CONNECTED:
                show(do_verify(b, store, now, sandbox), say)
                continue
            q = QUESTION.get(st.stage)
            link, what = OFFICIAL[b]
            if st.stage == core.NEEDS_APP or (b == "robinhood" and st.stage == core.NEEDS_LOGIN):
                say(f"  the step that is yours: {what}")
                if confirm(f"Open {link} in your browser now? [y/N] ").strip().lower() in ("y", "yes"):
                    open_browser(link)
            if q is None or confirm(f"{q}? [y/N] ").strip().lower() not in ("y", "yes"):
                if st.next_action:
                    say(f"  left as it is. NEXT: {st.next_action}")
                continue
            ok, token = do_connect(b, store, now, sandbox, ask=ask, say=say, open_browser=open_browser)
            show(do_verify(b, store, now, sandbox, token) if ok else
                 {s.broker: s for s in statuses(store, now, sandbox)}[b], say)
        except Exception as exc:  # noqa: BLE001 - one broker's failure is said and the pass goes on to the next
            say(f"  {b}: stopped ({type(exc).__name__}); nothing was stored for it in this step. The others continue.")
    return 0 if checklist(store, now, sandbox, say) == 0 else 1


def preflight(say) -> int:
    """What can be checked before any key or sign-in exists. No credential is sent, and no made-up one: a broker
    whose first reachable call needs a key is said to be unchecked, not probed."""
    say("Preflight (no credential is sent; nothing is stored):")
    wire = robinhood.Wire()
    try:
        why = wire.discover()
    except Exception as exc:  # noqa: BLE001 - reported as the result of the check
        why = f"the request failed ({type(exc).__name__})"
    finally:
        wire.close()
    say("  robinhood  " + (f"NOT usable now: {why}" if why else
                           "sign-in page found (discovery only; this is NOT a sign-in): the published sign-in metadata "
                           "is served, its three endpoints are on robinhood.com and it offers the PKCE method this "
                           "client uses. Not checked: whether your account may register a client (known only when you "
                           "sign in). State stays: needs authorization."))
    say("  schwab     not checked: every call needs your approved app key; none is sent without it.")
    say("  webull     not checked: every call is signed with your app key; none is sent without it.")
    return 1 if why else 0


def main(argv: list[str] | None = None, *, store=None, say=None, ask=None, open_browser=None, confirm=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", nargs="?", default="status",
                    choices=("status", "setup", "preflight", "connect", "verify", "disconnect"))
    ap.add_argument("broker", nargs="?", choices=BROKERS + ("all",), default="all")
    ap.add_argument("--sandbox", action="store_true", help="Webull only: the simulated (paperTrade) environment")
    ap.add_argument("--forget-app", action="store_true", help="disconnect: also delete the app's key and secret")
    a = ap.parse_args(argv)
    store = store or KeychainSecrets()
    out = say or print
    # everything printed: stored secrets replaced, then printable characters only (a broker's text never reaches the
    # terminal with an escape sequence in it), line by line
    say = lambda text: out("\n".join(core.printable(line, 600) for line in scrub(str(text), store).split("\n")))  # noqa: E731
    ask = ask or getpass.getpass
    open_browser = open_browser or webbrowser.open
    now = datetime.now(timezone.utc)
    if a.action in ("connect", "disconnect") and a.broker == "all":
        say(f"Name one broker: {', '.join(BROKERS)}.")
        return 2
    if a.action == "preflight":
        return preflight(say)
    if a.action == "setup":
        return guided(store, now, a.sandbox, ask=ask, say=say, open_browser=open_browser, confirm=confirm or input)
    if a.action == "status":
        say("Broker connections (what is stored on this machine; nothing was asked of a broker).")
        for st in statuses(store, now, a.sandbox):
            if a.broker in ("all", st.broker):
                show(st, say)
        checklist(store, now, a.sandbox, say)
        say("\nOne guided pass over all three: python scripts/broker_setup.py setup")
        say(WHERE)
        return 0
    if a.action == "verify":
        rc = 0
        for b in (BROKERS if a.broker == "all" else (a.broker,)):
            st = do_verify(b, store, now, a.sandbox)
            show(st, say)
            rc = max(rc, 0 if st.stage == core.CONNECTED and "checked" not in (st.capabilities or {}) else 1)
        return rc
    if a.action == "disconnect":
        say({"schwab": lambda: schwab.disconnect(store, a.forget_app),
             "webull": lambda: webull.disconnect(store, a.forget_app, a.sandbox),
             "robinhood": lambda: robinhood.disconnect(store, a.forget_app)}[a.broker]())
        return 0
    ok, token = do_connect(a.broker, store, now, a.sandbox, ask=ask, say=say, open_browser=open_browser)
    if not ok:
        show({"schwab": schwab.status(store, now), "webull": webull.status(store, now, a.sandbox),
              "robinhood": robinhood.status(store, now)}[a.broker], say)
        return 1
    st = do_verify(a.broker, store, now, a.sandbox, token)
    show(st, say)
    return 0 if st.stage == core.CONNECTED else 1


if __name__ == "__main__":
    sys.exit(main())
