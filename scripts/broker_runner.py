"""The cloud runner's side of the read-only broker links (sgt.brokers.connect.runner). Runs ON the runner.

    python scripts/broker_runner.py check              # the scheduled job: verify (and so renew) every link, read-only
    python scripts/broker_runner.py state              # print the last written state (no secret in it)
    python scripts/broker_runner.py adopt schwab       # take a hand-over from standard input, store it, verify it
    python scripts/broker_runner.py revoke schwab      # delete this machine's copy of a link

``adopt`` reads one JSON object from standard input (sent by ``broker_setup.py handover`` over the encrypted
``fly ssh`` session; at most 16 KB) and never echoes it: what it prints is the broker's name and the outcome. A
hand-over the broker does not accept is deleted again, so a link either works or is not there.

Nothing here can place, change or cancel an order: it calls the connection package, which sends GET requests and POST
only to a broker's own token endpoint. Exit code: 0 unless the command itself could not run. A broker that is
expired, refused or unreachable is a STATE (shown on the site, a line in the nightly report), not a failed job.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from sgt.brokers import link_state
from sgt.brokers.connect import runner


def main(argv: list[str] | None = None, *, stdin=None, say=print, now: datetime | None = None, clients=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("check", "state", "adopt", "revoke"))
    ap.add_argument("broker", nargs="?", choices=runner.BROKERS)
    a = ap.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    if a.action == "state":
        say(json.dumps(link_state.read(runner.STATE) or {"links": {}}, default=str))
        return 0
    root = runner.store_root()
    if root is None:
        say(f"broker link: {runner.STORE_ENV} is not set on this machine; nothing was read or written")
        return 2
    store = runner.FileSecrets(root)
    if a.action == "check":
        st = runner.run(store, now, clients=clients, say=lambda t: say("broker link: " + t))
        say(f"broker link: order path {st['order_path']}")
        return 0
    if a.broker is None:
        say("broker link: name one broker")
        return 2
    if a.action == "revoke":
        with runner.locked(root):
            had = store.forget(a.broker)
        st = runner.run(store, now, only=a.broker, clients=clients)
        say(f"broker link: {a.broker}: " + ("this machine's copy of the link was deleted" if had else "there was no link")
            + f"; now {st['links'][a.broker]['stage']}")
        return 0
    raw = (stdin or sys.stdin).read(runner.MAX_BUNDLE + 1)
    if len(raw) > runner.MAX_BUNDLE:
        say("broker link: the hand-over is larger than a hand-over can be; nothing was stored")
        return 1
    try:
        bundle = json.loads(raw)
    except ValueError:
        say("broker link: the hand-over could not be read; nothing was stored")
        return 1
    with runner.locked(root):
        why = store.adopt(a.broker, bundle)
    if why:
        say(f"broker link: {a.broker}: refused: {why}; nothing was stored")
        return 1
    row = runner.run(store, now, only=a.broker, clients=clients)["links"][a.broker]
    if row["stage"] != link_state.CONNECTED:
        with runner.locked(root):
            store.forget(a.broker)                  # a link that does not verify is not kept
        runner.run(store, now, only=a.broker, clients=clients)
        say(f"broker link: {a.broker}: NOT linked: the broker did not accept it from this machine ({row['stage']}: "
            f"{row.get('detail') or 'no detail'}); the copy sent here was deleted")
        return 1
    say(f"broker link: {a.broker}: LINKED and verified read-only from this machine"
        + (f"; next sign-in due by {row['expires_at'][:16].replace('T', ' ')} UTC" if row.get("expires_at") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
