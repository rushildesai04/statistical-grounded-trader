"""The registered read of the high-borrow-fee alert short (docs/findings/prereg_fade_high_fee_2026-12-23.md).

    python scripts/fade_high_fee_read.py              # counts; a read only when 60 (then 120) high-fee alerts exist
    python scripts/fade_high_fee_read.py reproduce    # the discovery sample's published figures, to check the pipeline

Before a read point this prints counts only: the result columns are not loaded. A read is computed once and stored.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sgt.fast import high_fee_pit as pit
from sgt.fast import high_fee_read as hf

FORWARD = Path("reports/alert_fade/forward.csv")
OPS_DB = Path("reports/ops/ops.db")
OUT = Path("reports/alert_fade")
BORROW = Path("data/borrow")


def registered_posts():
    """The forward record's own events with their post times (the registered event of each symbol-session), built by
    the forward test's own loader. Only the companion needs it, so the research loaders are imported here, when asked;
    their own count lines go to stderr. 2026-12-25: the companion's moment is the registered event's decision time."""
    import contextlib
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from alert_fade_forward import CHANNEL, DB, forward_events
    from megacap_forward import last_complete_session
    from telegram_alert_test import load_alerts

    from sgt.intraday.store import ParquetBarStore

    with contextlib.redirect_stdout(sys.stderr):
        through = last_complete_session(datetime.now(ZoneInfo("America/New_York")))
        ev = forward_events(load_alerts(DB, CHANNEL), ParquetBarStore("data/alpaca"), through, fill_bars=False)
    return ev[ev.status == "ok"][["symbol", "session", "posted_at"]]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="read", choices=("read", "reproduce"))
    ap.add_argument("--forward", type=Path, default=FORWARD)
    ap.add_argument("--ops-db", type=Path, default=OPS_DB)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--borrow", type=Path, default=BORROW)
    a = ap.parse_args(argv)
    for p in (a.forward, a.ops_db):
        if not p.exists():
            print(f"high-fee read: {p} is missing; nothing computed")
            return 1
    try:
        if a.cmd == "reproduce":
            print(json.dumps(hf.reproduce(a.forward, a.ops_db), indent=2))
            if a.borrow.exists():                    # the same sample, cohorts rebuilt from the lists in hand
                ev = hf.events(a.forward, a.ops_db, after=None, until=hf.AFTER)
                print(json.dumps(pit.summary(a.forward, a.ops_db, a.borrow, ev, registered_posts()), indent=2))
            return 0
        st = hf.read(a.forward, a.ops_db, a.out)
    except hf.NotReadable as exc:
        print(f"high-fee read: NOT READABLE: {exc}; nothing computed")
        return 1
    c = st["counts"]
    print(f"high-fee read: {c['hf']} high-fee alerts of {c['events']} events in {c['sessions']} sessions after {hf.AFTER} "
          f"(low fee {c['lf']}, no shares {c['none']}, no fact {c['unknown']}; facts read late {c['facts_read_late']})")
    if st["sealed"]:
        print(f"high-fee read: SEALED until {hf.READS[0]} high-fee alerts; no result was loaded or computed")
    for point, r in st["stored"].items():
        new = " (computed now)" if st["new"] == int(point) else " (stored earlier)"
        print(f"high-fee read at {point}{new}: {r['result']['verdict']}; cut session {r['cut_session']}")
        for chk in r["result"]["checks"]:
            print(f"  {'ok  ' if chk['ok'] else 'FAIL'} {chk['name']}: {chk['value']}")
    if st["stored"]:                                 # 2026-12-25: the companion never changes or delays the read above
        try:
            done = (pit.write_companion(a.forward, a.ops_db, a.borrow, a.out, st["stored"], registered_posts)
                    if a.borrow.exists() else None)
            if done is not None:
                print(f"point-in-time companion written (not the registered evaluation): {done.name}")
            elif not a.borrow.exists():
                print("point-in-time companion: the stored lists are missing; not computed")
        except Exception as exc:  # noqa: BLE001 - a companion failure is reported, the registered read stands
            print(f"point-in-time companion: NOT COMPUTED ({type(exc).__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
