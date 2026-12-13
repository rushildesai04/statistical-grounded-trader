"""One command for the three broker connections: Charles Schwab, Webull, Robinhood. Connectivity only.

    python scripts/broker_setup.py                         # where each connection stands, and the one next step
    python scripts/broker_setup.py setup                   # ONE guided pass over all three: does what can be done now
    python scripts/broker_setup.py preflight               # what can be checked before any key exists (no credential)
    python scripts/broker_setup.py connect schwab          # sign in (your browser opens the broker's own page)
    python scripts/broker_setup.py connect schwab --callback https://...   # only when the app's registered callback differs
    python scripts/broker_setup.py connect webull          # store the app key, approve the token in the Webull App
    python scripts/broker_setup.py connect webull --sandbox
    python scripts/broker_setup.py connect robinhood
    python scripts/broker_setup.py verify                  # ask each connected broker, read-only, what it can do
    python scripts/broker_setup.py disconnect schwab       # delete the stored sign-in (--forget-app: the app key too)
    python scripts/broker_setup.py handover schwab         # hand a working sign-in to the cloud runner (read-only link)
    python scripts/broker_setup.py runner                  # ask the runner what its links are (no secret is read back)
    python scripts/broker_setup.py disconnect schwab --runner   # delete the runner's copy (not the broker's grant)

It cannot place, change or cancel an order, move money or accept an agreement. Keys and secrets are typed at hidden
prompts in THIS terminal and go to the keychain; nothing typed here is shown, logged or sent anywhere but the
broker. Passwords, two-factor codes and consent are entered only on the broker's own page or app. Never paste a key,
a secret, a code or a token into a chat.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timedelta, timezone

from sgt.brokers import link_state
from sgt.brokers.connect import core, robinhood, runner, schwab, webull
from sgt.brokers.connect.core import KeychainSecrets, ReadOnlyHttp, Status

BROKERS = ("schwab", "webull", "robinhood")
ORDER = ("environment", "account identity", "account permissions", "positions and balances", "market data",
         "options data", "shortable / locate", "orders", "sign-in", "tools listed", "checked")


def scrub(text: str, store) -> str:
    """Whatever is about to be printed, with any stored secret's value replaced (a last guard: nothing should carry
    one in the first place)."""
    for name in ("schwab_app_key", "schwab_app_secret", "schwab_refresh_token", "webull_app_key", "webull_app_secret",
                 "webull_access_token", "webull_sandbox_app_key", "webull_sandbox_app_secret", "webull_sandbox_access_token",
                 "robinhood_refresh_token",
                 "robinhood_client_id"):
        v = store.get(name)
        if v and len(v) >= 6 and v in text:
            text = text.replace(v, "<hidden>")
    return text


HANDED = "handed to the runner"          # the Mac's own view once a link was handed over: the runner holds the sign-in
UNRESOLVED = "hand-over unresolved"      # a hand-over was sent and no answer came back: who holds the current copy is not known
# The runner's answers that say it kept nothing of what was sent (or that nothing was sent at all)
KEPT_NOTHING = ("NOT linked", "nothing was stored", "nothing changed", "nothing was read or written", "nothing was sent")
FLY_APP = "sgt-runner"
# 2026-12-12: the fly command's own failures, which happen on this Mac BEFORE any session to the runner exists. They
# used to come back as "the runner gave no answer this command understands (is it deployed with the link job?)", which
# sent the reader to the wrong place, and a hand-over that met one was left "unresolved" although nothing had left the
# Mac. Each is said as what it is, with the one command that clears it. fly's own text is never shown (it can carry an
# account address).
NOT_REACHED = "broker link: this Mac "
FLY_FAILURES = (
    (("session has expired", "auth login", "not logged in", "no access token"),
     NOT_REACHED + "is not signed in to Fly, so the runner was not reached; nothing was sent. Run: fly auth login   "
     "(your browser; your Fly sign-in), then repeat this command"),
    (("tunnel unavailable",),
     NOT_REACHED + "has no tunnel to the runner right now, so the runner was not reached; nothing was sent. Run: "
     "fly agent restart   then repeat this command"),
)


def _handed(st: Status, store) -> Status:
    """A broker whose sign-in was handed to the runner has no renewable sign-in on the Mac any more: that is not
    "nobody has signed in". Its stage here says where the sign-in lives; the runner says whether it works."""
    pend = store.get(runner.PENDING.format(st.broker))
    if pend and st.stage == core.CONNECTED:
        # 2026-12-06: the runner may have renewed this sign-in before its answer was lost. Using the copy here could
        # then send a spent token to the broker, so it is left alone until the hand-over is repeated (safe: the
        # runner never replaces a sign-in it already holds with the same one)
        return Status(st.broker, UNRESOLVED, st.environment, f"a hand-over to the cloud runner was sent {str(pend)[:16].replace('T', ' ')} UTC "
                      "and its answer never arrived: the runner may hold this sign-in, renewed. The copy on this Mac is "
                      "not used until that is settled", f"Run: broker_setup.py handover {st.broker}   (safe to repeat)")
    at = store.get(runner.MARK.format(st.broker))
    if not at or st.stage not in (core.NEEDS_LOGIN,):
        return st
    return Status(st.broker, HANDED, st.environment, f"handed over {str(at)[:10]}: the cloud runner holds this sign-in and "
                  "renews it; this Mac keeps only the app's key. Its state: broker_setup.py runner", "")


def statuses(store, now, sandbox: bool = False) -> list[Status]:
    return [_handed(schwab.status(store, now), store), _handed(webull.status(store, now, sandbox), store),
            robinhood.status(store, now)]


def runner_call(args: list[str], stdin_text: str | None = None, timeout: float = 240.0) -> tuple[int, str]:
    """One command of ``broker_runner.py`` on the runner, over the encrypted ``fly ssh`` session. ``args`` are fixed
    words (an action and a broker's name); a hand-over travels on standard input, never in the command. Only the
    command's own lines come back ("broker link: ..." or the state's JSON): nothing else fly prints is shown."""
    fly = shutil.which("fly") or ("/opt/homebrew/bin/fly" if os.path.exists("/opt/homebrew/bin/fly") else None)
    if fly is None:
        return 127, "broker link: the fly command is not installed on this Mac; nothing was sent"
    if not all(a in ("adopt", "forget", "state", "check") + BROKERS for a in args):
        raise ValueError("not a runner command")
    try:
        r = subprocess.run([fly, "ssh", "console", "-a", FLY_APP, "-C", "/app/deploy/entrypoint.sh brokerlink " + " ".join(args)],
                           input=stdin_text if stdin_text is not None else "", text=True, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, f"broker link: the runner did not answer ({type(exc).__name__}); nothing is known to have changed there"
    keep = [ln.strip() for ln in r.stdout.splitlines() if ln.strip().startswith(("broker link:", "{"))]
    if keep:
        return r.returncode, "\n".join(keep)
    said = f"{r.stdout or ''}\n{getattr(r, 'stderr', '') or ''}".lower()
    for marks, answer in FLY_FAILURES:
        if any(m in said for m in marks):
            return r.returncode or 1, answer
    return r.returncode or 1, ("broker link: the runner gave no answer this command understands (is it deployed with "
                               "the link job?)")


def show_runner(say, call=runner_call, now: datetime | None = None) -> dict:
    """Ask the runner for its link state and print it. Returns the state ({} when it could not be read)."""
    rc, out = call(["state"])
    try:
        state = json.loads(next(ln for ln in out.split("\n") if ln.startswith("{")))
    except (StopIteration, ValueError):
        say(out if out.startswith("broker link:") else "broker link: the runner's state could not be read")
        return {}
    rows = link_state.rows(state, now or datetime.now(timezone.utc))
    say(f"\nCloud runner links (last written {rows[0]['written'] or 'never: the check has not run yet'}; order path "
        f"{rows[0]['order_path']}):")
    for r in rows[1:]:
        say(f"  {r['broker']:10s} {r['words']}" + (f"; sign-in due by {r['due']}" if r["due"] else "")
            + (f"; checked {r['checked']}" if r["checked"] and r["stage"] != link_state.NOT_LINKED else ""))
        if r["detail"]:
            say(f"             {r['detail']}")
    return state


def handover(broker: str, store, now, *, say, confirm, call=runner_call) -> bool:
    """Hand a working sign-in to the cloud runner as a read-only link. True when the runner verified it. The Mac
    deletes its own renewable copy only after the runner says the link works (one holder, one writer)."""
    built, why = runner.SUPPORT[broker]
    if not built:
        say(f"{broker}: no runner link. {why}.")
        return False
    got, missing = runner.bundle_from(store, broker)
    if got is None:
        say(f"{broker}: nothing to hand over yet ({missing}). Sign in first: broker_setup.py connect {broker}")
        return False
    say(f"\n{broker}: hand this sign-in to the cloud runner as a READ-ONLY link. {why}.")
    say("  What moves: the app's key and secret and the current sign-in, over the encrypted fly ssh session, on standard "
        "input. They are written to one file only the runner's own user can read, on its encrypted volume; not to a Fly "
        "secret, a log or the site. No order can be sent with them from there: the order path is off and reads a "
        "different store.")
    say("  " + runner.STORAGE[broker])
    if confirm(f"Send the {broker} sign-in to the runner now? Type y to send, anything else to keep it on this Mac: ").strip().lower() not in ("y", "yes"):
        say(f"  not sent. The {broker} sign-in stays on this Mac only.")
        return False
    pending = runner.PENDING.format(broker)
    earlier = store.get(pending)             # an earlier hand-over whose answer never came (this run is its repeat)
    store.put(pending, now.isoformat())      # noted BEFORE anything leaves: an answer that never arrives is then known
    rc, out = call(["adopt", broker], json.dumps(got))
    say("  " + out.replace("\n", "\n  "))
    linked, held = rc == 0 and f"{broker}: LINKED" in out, rc == 0 and f"{broker}: HELD" in out
    if linked or held:
        # the runner verified it (LINKED), or the broker renewed it for the runner (HELD): either way the copy here
        # is no longer the one to use. Deleted only now, after the runner's own answer
        for n in runner.HANDED[broker]:
            store.delete(n)
        store.put(runner.MARK.format(broker), now.isoformat())
        store.delete(pending)
        if linked:
            say(f"  Handed over. This Mac deleted its own copy of the renewable sign-in: the runner is the one holder and the "
                f"one that renews it. To take it back: broker_setup.py disconnect {broker} --runner, then connect {broker}.")
        else:
            say(f"  Held by the runner but NOT verified: the broker renewed the sign-in for the runner, then the runner's "
                f"read check did not complete. The copy here may be spent, so this Mac deleted it. The runner checks again "
                f"at its next run; see it with: broker_setup.py runner. If it stays unverified: connect {broker} again.")
        return linked
    if out.startswith(NOT_REACHED):
        # the fly command failed on this Mac before a session existed: THIS attempt sent nothing. An earlier
        # hand-over that is still unanswered stays exactly as unresolved as it was
        if earlier:
            store.put(pending, earlier)
            say(f"  NOT sent: the runner was never reached this time. The earlier hand-over is still unanswered, so the "
                f"{broker} sign-in on this Mac stays unused. Clear the cause above, then: broker_setup.py handover {broker}")
            return False
        store.delete(pending)
        say(f"  NOT handed over: the runner was never reached, so nothing left this Mac and it keeps its {broker} "
            f"sign-in, usable as before. Clear the cause above, then: broker_setup.py handover {broker}")
        return False
    if any(w in out for w in KEPT_NOTHING):
        store.delete(pending)
        say(f"  NOT handed over. This Mac keeps its {broker} sign-in. The runner answered that it kept no copy of what "
            f"was sent.")
        return False
    say(f"  NOT KNOWN whether the runner took it: no answer came back. This Mac keeps its {broker} sign-in but does not "
        f"use it (the runner may hold it, renewed). Settle it with: broker_setup.py handover {broker}   (safe to repeat: "
        f"the runner never replaces a sign-in it already holds with the same one).")
    return False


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


def _after(now: datetime, began: float) -> datetime:
    """``now`` moved on by the time that passed since ``began`` (a monotonic reading taken when ``now`` was). A
    sign-in can take minutes; the check that follows measures a quote's age, and against the command's starting
    time a quote made during the sign-in would read as 0 seconds old (2026-12-12)."""
    return now + timedelta(seconds=max(0.0, time.monotonic() - began))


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
    if broker in ("schwab", "webull"):
        if broker == "schwab":
            http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,))
            try:
                ok = schwab.connect(store, http, ask=ask, say=say, open_browser=open_browser, now=now)
            finally:
                http.close()
        else:
            ok = webull.connect(store, ask=ask, say=say, sandbox=sandbox)
        if ok and not sandbox:
            store.delete(runner.PENDING.format(broker))   # a new sign-in replaces whatever an unanswered hand-over left
        return ok, None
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
            "robinhood": ("https://robinhood.com/us/en/support/articles/agentic-trading-overview/",
                          "Robinhood's own page on connecting an external agent (the dedicated MCP account and its "
                          "consent are yours to accept or decline)")}
WHERE = ("Where this lives: a key or sign-in typed here goes to THIS Mac's keychain. A connection made here is a local "
         "read-only link, not an unattended integration, until it is handed to the cloud runner (handover <broker>): "
         "the runner then holds and renews it, read-only, and this Mac forgets its copy. No book reads a broker. "
         "What the runner holds: broker_setup.py runner")
QUESTION = {core.NEEDS_APP: "Do you have this broker's approved app key and secret at hand now",
            core.NEEDS_LOGIN: "Sign in to this broker now (your browser or its app will ask you to approve)",
            core.EXPIRED: "The stored sign-in has expired. Sign in again now"}


def guided(store, now, sandbox: bool, *, ask, say, open_browser, confirm, call=None, pages: bool = True) -> int:
    """One pass over the three brokers, in order. A broker that is connected is checked (read-only). One that can
    move forward now is offered, and done only on a typed "y": nothing is opened, asked or stored otherwise. One
    that waits on the broker (an approval) is left with its next step. A broker that fails never stops the others."""
    say("Guided setup: Schwab, then Webull, then Robinhood. Connectivity only; no order can be sent from here.")
    began = time.monotonic()
    for b in BROKERS:
        st = {s.broker: s for s in statuses(store, now, sandbox)}[b]
        say(f"\n--- {b.upper()}: {st.stage}" + (f" ({st.detail})" if st.detail else ""))
        try:
            if st.stage == HANDED:
                say("  nothing to do here: the runner holds it (its state is listed at the end).")
                continue
            if st.stage == UNRESOLVED:
                if call is not None:
                    handover(b, store, now, say=say, confirm=confirm, call=call)
                else:
                    say(f"  left as it is. NEXT: {st.next_action}")
                continue
            if st.stage == core.CONNECTED:
                got = do_verify(b, store, now, sandbox)
                show(got, say)
                if got.stage == core.CONNECTED and "checked" not in (got.capabilities or {}) and not sandbox and call is not None:
                    handover(b, store, now, say=say, confirm=confirm, call=call)
                continue
            q = QUESTION.get(st.stage)
            link, what = OFFICIAL[b]
            if st.stage == core.NEEDS_APP or (b == "robinhood" and st.stage == core.NEEDS_LOGIN):
                # 2026-12-05 (owner: "do not repeatedly ask permission to open routine setup pages already
                # authorized"): the broker's own page opens without a question; --no-open leaves the browser alone
                say(f"  the step that is yours: {what}")
                if pages:
                    open_browser(link)
                    say(f"  opened {link} in your browser.")
            if q is None or confirm(f"{q}? [y/N] ").strip().lower() not in ("y", "yes"):
                if st.next_action:
                    say(f"  left as it is. NEXT: {st.next_action}")
                continue
            ok, token = do_connect(b, store, now, sandbox, ask=ask, say=say, open_browser=open_browser)
            got = do_verify(b, store, _after(now, began), sandbox, token) if ok else {s.broker: s for s in statuses(store, now, sandbox)}[b]
            show(got, say)
            if ok and got.stage == core.CONNECTED and "checked" not in (got.capabilities or {}) and not sandbox and call is not None:
                handover(b, store, now, say=say, confirm=confirm, call=call)
        except Exception as exc:  # noqa: BLE001 - one broker's failure is said and the pass goes on to the next
            say(f"  {b}: stopped ({type(exc).__name__}); nothing was stored for it in this step. The others continue.")
    if call is not None:
        try:
            show_runner(say, call, now)
        except Exception as exc:  # noqa: BLE001 - the Mac's own result stands; the runner's state is said to be unread
            say(f"\nCloud runner links: not read ({type(exc).__name__}).")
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


def main(argv: list[str] | None = None, *, store=None, say=None, ask=None, open_browser=None, confirm=None,
         call=None, now: datetime | None = None) -> int:
    """``call`` reaches the cloud runner (``runner_call`` when run as the command). None = this invocation has no way
    to the runner: nothing is sent there and nothing is asked of it (tests, and anything that imports this).
    ``now``: the command reads the clock; a test gives its own (2026-12-13: a test with a dated sign-in began to
    fail the day that sign-in's seven days ran out)."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", nargs="?", default="status",
                    choices=("status", "setup", "preflight", "connect", "verify", "disconnect", "handover", "runner"))
    ap.add_argument("broker", nargs="?", choices=BROKERS + ("all",), default="all")
    ap.add_argument("--sandbox", action="store_true", help="Webull only: the simulated (paperTrade) environment")
    ap.add_argument("--forget-app", action="store_true", help="disconnect: also delete the app's key and secret")
    ap.add_argument("--runner", action="store_true", help="disconnect: delete the cloud runner's copy of the link")
    ap.add_argument("--no-open", action="store_true", help="setup: do not open the brokers' pages in the browser")
    ap.add_argument("--callback", help="connect schwab: the callback URL registered on your Schwab app, when it is "
                                       f"not {schwab.DEFAULT_CALLBACK} (changing it in the portal sends the app back to review)")
    a = ap.parse_args(argv)
    store = store or KeychainSecrets()
    out = say or print
    # everything printed: stored secrets replaced, then printable characters only (a broker's text never reaches the
    # terminal with an escape sequence in it), line by line
    say = lambda text: out("\n".join(core.printable(line, 600) for line in scrub(str(text), store).split("\n")))  # noqa: E731
    ask = ask or getpass.getpass
    open_browser = open_browser or webbrowser.open
    now, began = now or datetime.now(timezone.utc), time.monotonic()
    if a.action in ("connect", "disconnect", "handover") and a.broker == "all":
        say(f"Name one broker: {', '.join(BROKERS)}.")
        return 2
    if a.callback is not None:
        if a.action != "connect" or a.broker != "schwab":
            say("--callback belongs to: broker_setup.py connect schwab --callback <the app's registered callback URL>")
            return 2
        try:
            store.put("schwab_callback_url", schwab.registered_callback(a.callback))
        except ValueError as exc:
            say(f"Callback not stored: {exc}.")
            return 2
    if a.action == "preflight":
        return preflight(say)
    if a.action == "setup":
        return guided(store, now, a.sandbox, ask=ask, say=say, open_browser=open_browser, confirm=confirm or input,
                      call=call, pages=not a.no_open)
    if call is None and (a.action in ("runner", "handover") or (a.action == "disconnect" and a.runner)):
        say("This invocation has no way to the cloud runner; nothing was sent.")
        return 2
    if a.action == "runner":
        return 0 if show_runner(say, call, now) else 1
    if a.action == "handover":
        return 0 if handover(a.broker, store, now, say=say, confirm=confirm or input, call=call) else 1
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
            st = {x.broker: x for x in statuses(store, now, a.sandbox)}[b]
            if st.stage != UNRESOLVED:           # an unresolved hand-over: the copy here is not sent to the broker
                st = do_verify(b, store, now, a.sandbox)
            show(st, say)
            rc = max(rc, 0 if st.stage == core.CONNECTED and "checked" not in (st.capabilities or {}) else 1)
        return rc
    if a.action == "disconnect" and a.runner:
        rc, answer = call(["forget", a.broker])          # not "out": that name is the printer the say() above closes over
        say(answer)
        if rc == 0:
            store.delete(runner.MARK.format(a.broker))
            store.delete(runner.PENDING.format(a.broker))
            say(f"The runner's copy is deleted. That is our copy only: the authorization at {a.broker} itself is NOT "
                "withdrawn by it. To withdraw it there, remove the app's access in the broker's own settings (or let it "
                f"lapse). To use it on this Mac again: broker_setup.py connect {a.broker}")
        return 0 if rc == 0 else 1
    if a.action == "disconnect":
        store.delete(runner.PENDING.format(a.broker))
        say({"schwab": lambda: schwab.disconnect(store, a.forget_app),
             "webull": lambda: webull.disconnect(store, a.forget_app, a.sandbox),
             "robinhood": lambda: robinhood.disconnect(store, a.forget_app)}[a.broker]())
        return 0
    ok, token = do_connect(a.broker, store, now, a.sandbox, ask=ask, say=say, open_browser=open_browser)
    if not ok:
        show({"schwab": schwab.status(store, now), "webull": webull.status(store, now, a.sandbox),
              "robinhood": robinhood.status(store, now)}[a.broker], say)
        return 1
    st = do_verify(a.broker, store, _after(now, began), a.sandbox, token)
    show(st, say)
    if st.stage == core.CONNECTED and store.get(runner.MARK.format(a.broker)) and not a.sandbox and call is not None:
        say(f"\nThis broker's link lives on the cloud runner (handed over {str(store.get(runner.MARK.format(a.broker)))[:10]}): "
            "the new sign-in belongs there.")
        handover(a.broker, store, now, say=say, confirm=confirm or input, call=call)
    return 0 if st.stage == core.CONNECTED else 1


if __name__ == "__main__":
    sys.exit(main(call=runner_call))
