"""Build the site's Desk page: every recent alert followed through heard / rules / quote / traded / result.

    python scripts/desk_page.py [--out reports/charts/desk.html]

Runner job ``desk``. Read-only on the operations database; no network. Written in one step and never over a page
built from newer data (``sgt.ops.pagefile``).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sgt.ops import desk, pagefile  # noqa: E402
from sgt.ops.store import OpsStore, utcnow  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("reports/charts/desk.html"))
    a = ap.parse_args()
    started = utcnow()                                   # before the first read: the age of this build's data
    html = desk.build(OpsStore(), started)
    if pagefile.publish(a.out, html, started):
        print(f"wrote {a.out} ({len(html.encode()):,} bytes)")
    else:
        print(f"not written: {a.out} already holds a page built from newer data")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
