"""Which market-data entitlements the keys in use have: stock full tape, option exchange feed, short-locate quotes.

    python scripts/entitlement_check.py

Read-only (GET), eight requests, nothing bought or switched. Run it after an entitlement is approved and again inside
a session (the usable-quote count means something only while the market is open). Criteria:
docs/findings/locate_feasibility_2026-12-02.md, section "Paid feeds". "unknown" is never a pass.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sgt.ops import entitlements
from sgt.options import recorder as rec


def main() -> int:
    api = rec.client()
    try:
        now = datetime.now(timezone.utc)
        print(f"entitlements at {now.astimezone(rec.ET):%Y-%m-%d %H:%M:%S} ET")
        for line in entitlements.report(api, list(rec.NAMES), now):
            print(line)
    finally:
        api.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
