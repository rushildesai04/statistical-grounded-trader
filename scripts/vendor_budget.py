"""The host's shared vendor request budget, as it stands now (``sgt.ops.vendor_budget``). Read-only: prints the
ledger; sends no request.

    python scripts/vendor_budget.py
"""
from __future__ import annotations

from sgt.ops import vendor_budget


def main() -> int:
    print(vendor_budget.status_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
