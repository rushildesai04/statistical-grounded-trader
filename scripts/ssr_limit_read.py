"""Variant short-ssr-limit-v1 (H1): the SINGLE READ of the sealed file.

    python scripts/ssr_limit_read.py --confirm-single-read          # on the runner, ONCE, by the owner's word

Registration: docs/findings/prereg_short_price_test_limit_2026-11-22.md ("Read ONE time, at the 30th event or on
2027-02-26, whichever is first"). This command refuses to run before that point, refuses to run a second time (it
leaves a marker beside the sealed file), and refuses without the flag. The arithmetic is ``sgt.fast.ssr_limit_read``,
written and tested on synthetic records before any real event was evaluated.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.fast import ssr_limit_read as rd

SEALED = Path("reports/ssr_limit/sealed.jsonl")
MAX_BYTES = 50_000_000


def main(argv: list[str] | None = None, today: str | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sealed", type=Path, default=SEALED)
    ap.add_argument("--confirm-single-read", action="store_true")
    args = ap.parse_args(argv)
    today = today or datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    marker = args.sealed.with_name("READ_DONE")
    if not args.confirm_single_read:
        print("refused: the sealed file is read once, by the owner's word (--confirm-single-read)", file=sys.stderr)
        return 2
    if marker.exists():
        print(f"refused: the single read was already made ({marker.read_text().strip()[:80]})", file=sys.stderr)
        return 2
    if not args.sealed.exists() or args.sealed.stat().st_size > MAX_BYTES:
        print("refused: no sealed file, or it is larger than the bound", file=sys.stderr)
        return 2
    lines = []
    for ln in args.sealed.read_text().splitlines():
        try:
            lines.append(json.loads(ln))
        except ValueError:
            continue
    n = len({(r.get("symbol"), r.get("session")) for r in lines if isinstance(r, dict) and r.get("sample_index")})
    if n < rd.SAMPLE_N and today < "2027-02-26":
        print(f"refused: {n} of {rd.SAMPLE_N} events and the date is before 2027-02-26: not the read point", file=sys.stderr)
        return 2
    marker.write_text(f"read on {today}\n")                       # before the figures exist on screen: once means once
    print(json.dumps(rd.report(lines, today), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
