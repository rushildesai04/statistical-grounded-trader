"""One command for the three broker connections: Charles Schwab, Webull, Robinhood. Connectivity only.

    python scripts/broker_setup.py                         # where each connection stands, and the one next step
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


def main(argv: list[str] | None = None, *, store=None, say=None, ask=None, open_browser=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", nargs="?", default="status", choices=("status", "connect", "verify", "disconnect"))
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
    if a.action == "status":
        say("Broker connections (what is stored on this machine; nothing was asked of a broker).")
        for st in statuses(store, now, a.sandbox):
            if a.broker in ("all", st.broker):
                show(st, say)
        todo = [st for st in statuses(store, now, a.sandbox) if st.next_action]
        say("\nYour checklist: " + ("nothing; every connection is in place." if not todo else ""))
        for k, st in enumerate(todo, 1):
            say(f"  {k}. {st.broker}: {st.next_action}")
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
    token = None
    if a.broker == "schwab":
        http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,))
        try:
            ok = schwab.connect(store, http, ask=ask, say=say, open_browser=open_browser, now=now)
        finally:
            http.close()
    elif a.broker == "webull":
        ok = webull.connect(store, ask=ask, say=say, sandbox=a.sandbox)
    else:
        wire = robinhood.Wire()
        try:
            token = robinhood.connect(store, wire, say=say, open_browser=open_browser, now=now)
        finally:
            wire.close()
        ok = token is not None
    if not ok:
        show({"schwab": schwab.status(store, now), "webull": webull.status(store, now, a.sandbox),
              "robinhood": robinhood.status(store, now)}[a.broker], say)
        return 1
    st = do_verify(a.broker, store, now, a.sandbox, token)
    show(st, say)
    return 0 if st.stage == core.CONNECTED else 1


if __name__ == "__main__":
    sys.exit(main())
