"""Options data recorder (feasibility and data quality only; no orders, no option prices kept).

Usage (cron on Fly; see deploy/fly/crontab):
    python scripts/options_recorder.py prepare   # 20 minutes before the close: read the contract lists
    python scripts/options_recorder.py capture   # 5 minutes before the close: quotes at the capture second
    python scripts/options_recorder.py after     # 20 minutes after the close: contract records, print counts

Rules and scope: docs/findings/options_arm_plan_2026-12-02.md (Stage 1 and Stage 2). A file named OFF in
reports/options_recorder stops every step at its next run, with no restart.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone

from sgt.options import recorder as rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["prepare", "capture", "after"])
    args = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    day = now.astimezone(rec.ET).date()
    if rec.off(rec.ROOT):
        print(f"{args.step} {day}: OFF file present, nothing done")
        return 0
    api = rec.client()
    try:
        print(f"{args.step} {day}: " + {"prepare": rec.prepare, "capture": rec.capture, "after": rec.after}[args.step](api, day, now))
    finally:
        api.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
