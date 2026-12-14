"""The cloud runner's side of the read-only broker links (sgt.brokers.connect.runner). Runs ON the runner.

    python scripts/broker_runner.py check              # the scheduled job: verify (and so renew) every link, read-only
    python scripts/broker_runner.py check schwab       # the same for one broker, at any hour (a read between the jobs)
    python scripts/broker_runner.py state              # print the last written state (no secret in it)
    python scripts/broker_runner.py data               # Schwab market data, measured read-only (sgt.brokers.connect.schwab_data)
    python scripts/broker_runner.py adopt schwab       # take a hand-over from standard input, store it, verify it
    python scripts/broker_runner.py forget schwab      # delete THIS machine's copy of a link (not the broker's grant)

``adopt`` reads one JSON object from standard input (sent by ``broker_setup.py handover`` over the encrypted
``fly ssh`` session; at most 16 KB) and never echoes it: what it prints is the broker's name and the outcome
(LINKED / HELD, not verified / NOT linked / refused: ``sgt.brokers.connect.runner.adopt`` says what is true after
each). ``forget`` deletes the file here; withdrawing the authorization is done at the broker, by the owner.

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


def free_feed():
    """The feed the alert books read today, for the same symbols at the same moment: one GET a look, counted by the
    shared request budget as a diagnostic (it yields to the books' own requests). None when it cannot be set up."""
    try:
        from sgt.config import get_settings
        from sgt.core.secrets import get_secret
        from sgt.ops import vendor_budget

        url = get_settings().alpaca_data_url.rstrip("/") + "/v2/stocks/snapshots"
        keys = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    except Exception:  # noqa: BLE001 - the comparison is an extra; without it the Schwab measurement still runs
        return None

    def feed(names: list[str]) -> tuple[int, dict]:
        r = vendor_budget.get(vendor_budget.DIAGNOSTIC, url, params={"symbols": ",".join(names), "feed": "iex"}, headers=keys, timeout=10.0)
        body = r.json() if r.status_code == 200 and len(r.content) < 2_000_000 else {}
        return r.status_code, body if isinstance(body, dict) else {}
    return feed


def data(store, now: datetime, say, clients: dict) -> int:
    """The scheduled Schwab market-data measurement. Read-only; one record a run; ends by itself after END."""
    from sgt.brokers.connect import schwab, schwab_data
    from sgt.brokers.connect.core import ReadOnlyHttp

    day = now.astimezone(schwab_data.ET).date().isoformat()
    if day > schwab_data.END:
        say(f"schwab data check: its last day was {schwab_data.END}; nothing was asked")
        return 0
    if not store.linked("schwab"):
        say("schwab data check: no Schwab link on this machine; nothing was asked")
        return 0
    http = clients.get("schwab_http") or ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,))
    try:
        rec = schwab_data.probe(store, http, feed=clients["feed"] if "feed" in clients else free_feed(), now=now,
                                token_client=clients.get("schwab_token_client"), **clients.get("probe", {}))
    finally:
        if "schwab_http" not in clients:
            http.close()
    path = schwab_data.write(rec, clients.get("root", schwab_data.ROOT))
    s = schwab_data.summarize(rec)
    say(f"schwab data check: {s['status']}" + (f" ({s.get('why')})" if s["status"] != "done" else
        f"; quotes on {s['rounds_served']} of {s['rounds']} looks, {s['symbols']} symbols; record {path}"))
    return 0


def main(argv: list[str] | None = None, *, stdin=None, say=print, now: datetime | None = None, clients=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    # "revoke" is the first name of "forget" (2026-12-05), still understood: it only ever deleted this machine's copy
    ap.add_argument("action", choices=("check", "state", "data", "adopt", "forget", "revoke"))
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
        st = runner.run(store, now, only=a.broker, clients=clients, say=lambda t: say("broker link: " + t))
        say(f"broker link: order path {st['order_path']}")
        return 0
    if a.action == "data":
        return data(store, now, say, clients or {})
    if a.broker is None:
        say("broker link: name one broker")
        return 2
    if a.action in ("forget", "revoke"):
        rc, line = runner.forget(store, a.broker, now)
        say("broker link: " + line)
        return rc
    raw = (stdin or sys.stdin).read(runner.MAX_BUNDLE + 1)
    if len(raw) > runner.MAX_BUNDLE:
        say("broker link: the hand-over is larger than a hand-over can be; nothing was stored")
        return 1
    try:
        bundle = json.loads(raw)
    except ValueError:
        say("broker link: the hand-over could not be read; nothing was stored")
        return 1
    rc, line = runner.adopt(store, a.broker, bundle, now, clients=clients)
    say("broker link: " + line)
    return rc


if __name__ == "__main__":
    sys.exit(main())
