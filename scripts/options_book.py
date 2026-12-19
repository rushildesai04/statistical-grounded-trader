"""The simulated options book (one strategy, tom_call): price a long SPY call at the read-only Schwab chain and book
it against holding the same notional of SPY. No order is ever sent (owner brief #68, 2026-12-18).

Usage (cron on Fly; the lead wires the schedule):
    python scripts/options_book.py step [--now ISO]   # once a minute in the turn-of-month snapshot window
    python scripts/options_book.py report             # (re)write the site's report any time; no network

Paths are relative to the working directory, like the other jobs: reports/options_book/{book.db,book.json}. A file
reports/options_book/OFF makes ``step`` take no action (the report is still written, and says so). Exit code 0 even when
there was nothing to do; non-zero only on an internal error.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from sgt.options import book as bk
from sgt.options import book_report
from sgt.options import chain as ch
from sgt.options import tom_call as tc

ROOT = Path("reports/options_book")
REPORT_PATH = ROOT / "book.json"
OFF_PATH = ROOT / "OFF"


def _make_fetch(clock):
    """A chain fetch over the runner's read-only Schwab link, or one that reports why the link is not usable. The
    bearer token is obtained per fetch (Schwab's access token is short-lived and never stored) and never logged."""
    from sgt.brokers.connect import schwab
    from sgt.brokers.connect.core import ReadOnlyHttp
    from sgt.brokers.connect.runner import FileSecrets, store_root

    root = store_root()
    store = FileSecrets(root) if root is not None else None
    http = ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,)) if store is not None else None

    def fetch(from_date, to_date, strike=None) -> ch.Fetched:
        request_at = clock()
        if store is None:
            return ch.Fetched(None, "no broker link store on this machine (SGT_SECRET_STORE_DIR is not set)",
                              request_at, clock())
        if not store.linked("schwab"):
            return ch.Fetched(None, "no Schwab link on this machine", request_at, clock())
        token, why = schwab._token(store, None, now=request_at)
        if token is None:
            return ch.Fetched(None, f"Schwab link not usable: {why}", request_at, clock())
        return ch.fetch_chain(http, token, tc.SPEC.underlying, from_date, to_date, clock=clock, strike=strike)

    def close() -> None:
        if http is not None:
            http.close()

    return fetch, close


def main(argv: list[str] | None = None, *, say=print) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("step", "report", "scenarios", "drill-start", "drill-step"))
    ap.add_argument("--now", help="decision time (ISO, UTC assumed if no offset); for a manual or test run")
    ap.add_argument("--entry", help="drill-start: the synthetic entry session (YYYY-MM-DD)")
    ap.add_argument("--exit", dest="exit_", help="drill-start: the synthetic exit session (YYYY-MM-DD)")
    a = ap.parse_args(argv)

    if a.now:
        now = datetime.fromisoformat(a.now)
        now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    else:
        now = datetime.now(timezone.utc)

    if a.action == "scenarios":
        from sgt.options import scenarios
        return scenarios.run(say=say)
    if a.action in ("drill-start", "drill-step"):
        from sgt.options import drill
        return drill.main(a, now, make_fetch=_make_fetch, say=say)

    book = bk.Book()
    try:
        if a.action == "report":
            rep = book_report.build_report(book, now, switched_off=OFF_PATH.exists())
            bk.write_json(REPORT_PATH, rep)
            book_report.write_step_on(REPORT_PATH, book, now)
            say(f"options book: report written ({rep['state']}); next entry {rep['next'].get('entry_session')}, "
                f"exit {rep['next'].get('exit_session')}")
            return 0
        fetch, close = _make_fetch(lambda: datetime.now(timezone.utc))
        try:
            line = tc.step(now, book=book, fetch=fetch, report_path=REPORT_PATH, off_path=OFF_PATH)
        finally:
            close()
        say(f"options book: {line}")
        return 0
    finally:
        book.close()


if __name__ == "__main__":
    raise SystemExit(main())
