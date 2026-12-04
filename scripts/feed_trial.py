"""Full-tape trial capture (records only; decides nothing; inactive unless reports/feed_trial/ON exists).

    python scripts/feed_trial.py status   # on / off / inactive, and today's record if any
    python scripts/feed_trial.py check    # the access check alone: is the full tape served to these keys?
    python scripts/feed_trial.py run      # capture this session (does nothing unless ON is present and OFF is not)

Definition of the comparison: docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 5 and its amendment
of 2026-12-04. Start: create reports/feed_trial/ON (the owner's go, after the entitlement). Stop: create
reports/feed_trial/OFF; no restart is needed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

STEPS = ("status", "check", "run")
FOLDER = Path("reports/feed_trial")          # = sgt.fast.feed_trial.ROOT (a test pins the two together)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=STEPS)
    args = ap.parse_args(argv)
    if args.step == "run" and ((FOLDER / "OFF").exists() or not (FOLDER / "ON").exists()):
        # The default, decided before anything heavy is imported (review 2026-12-04: the import costs about a second
        # of the runner's throttled CPU every morning and at every boot). No request, no client, no module.
        print("feed trial: " + ("off (an OFF file is present)" if (FOLDER / "OFF").exists() else
                                "inactive (no ON file)") + ": no request made")
        return 0
    from sgt.fast import feed_trial as ft

    now = datetime.now(timezone.utc)
    day = now.astimezone(ft.fade.ET).date()
    if args.step == "status":
        print(f"feed trial: {ft.state()}; {ft.report_line(day) or 'no record today'}")
        return 0
    api = ft.reader()
    try:
        if args.step == "check":
            chk = ft.access(api, lambda: datetime.now(timezone.utc))
            print(f"feed trial access check: full tape {'SERVED' if chk['entitled'] else 'NOT served'} "
                  f"(quote HTTP {chk['quote_http']}, trade HTTP {chk['trade_http']}); state {ft.state()}")
        else:
            print(ft.run(api))
    finally:
        api.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
