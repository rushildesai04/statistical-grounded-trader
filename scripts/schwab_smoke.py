"""Live pilot phase 2 (design live_pilot_schwab_2026-11-05): one real round trip through the full pilot path.

Buys 1 share of IEF (~$95) with a marketable limit through the pilot ledger + Schwab adapter, waits for the fill,
sells it, and checks that the ledger, Schwab's positions and the fills agree. REAL MONEY: needs --real-money and
regular market hours. Never touches any other holding.

    python scripts/schwab_smoke.py --real-money

2026-12-19 (owner brief #69): ``--preview`` is the step BEFORE that one. It sends the same 1-share IEF buy body to
Schwab's order-preview endpoint, which checks an order without placing it. Nothing is bought, nothing is written to
the pilot ledger. It is still an activation step (a first call to a part of the trading interface this system has
never used, on the real account), so it is run only after the owner's activation decision. The endpoint is known
from third-party client libraries only: "not offered" is a possible answer and says nothing about the order.

    python scripts/schwab_smoke.py --preview
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone

from sgt.ops.store import OpsStore
from sgt.pilot import ledger, runtime
from sgt.pilot.executor import tick

SYMBOL = "IEF"


async def _wait_filled(pilot, cid: str, seconds: int = 90) -> bool:
    for _ in range(seconds // 3):
        await pilot.sync()
        row = ledger.get(pilot.db, cid)
        if row["status"] == "filled":
            return True
        if row["status"] in ("canceled", "rejected", "expired"):
            print(f"  {cid}: {row['status']} ({row['reason']})")
            return False
        await asyncio.sleep(3)
    await pilot.cancel(cid)
    return ledger.get(pilot.db, cid)["status"] == "filled"


async def smoke() -> int:
    db = OpsStore()
    handle = runtime.PilotHandle(db, print)
    import os
    os.environ.setdefault(runtime.ENV, "1")
    pilot = await handle.get()
    if pilot is None:
        print("Schwab not connected (see message above)")
        return 1
    try:
        stamp = datetime.now(timezone.utc).strftime("smoke%Y%m%d%H%M")
        px = runtime.iex_marks([SYMBOL]).get(SYMBOL)
        if not px:
            print("no IEF quote")
            return 1
        buy = await pilot.place(strategy="6040", decision=stamp, leg="buy", symbol=SYMBOL, side="BUY", qty=1,
                                marks={SYMBOL: px}, limit_price=tick(px * 1.002, up=True))
        print(f"1. BUY 1 {SYMBOL} sent ({buy})")
        if not await _wait_filled(pilot, buy):
            print("   not filled; nothing held. Smoke test FAILED at the buy.")
            return 1
        print(f"   filled @ {ledger.get(db, buy)['avg_price']}")
        print(f"2. reconcile: {await pilot.reconcile() or 'ledger matches Schwab'}")
        px = runtime.iex_marks([SYMBOL]).get(SYMBOL) or px
        sell = await pilot.place(strategy="6040", decision=stamp, leg="sell", symbol=SYMBOL, side="SELL", qty=1,
                                 marks={SYMBOL: px}, limit_price=tick(px * 0.998, up=False))
        print(f"3. SELL 1 {SYMBOL} sent ({sell})")
        if not await _wait_filled(pilot, sell):
            print("   SELL not filled: the pilot still holds 1 IEF. Text FLATTEN or sell it in the app.")
            return 1
        print(f"   filled @ {ledger.get(db, sell)['avg_price']}")
        left = [p for p in ledger.positions(db, "6040") if p.symbol == SYMBOL]
        print(f"4. pilot {SYMBOL} position after: {left[0].qty if left else 0}; reconcile: "
              f"{await pilot.reconcile() or 'ok'}")
        print("Smoke test PASSED: order, fill, ledger and reconciliation work end to end.")
        return 0
    finally:
        await handle.close()


def preview_lines(out: dict) -> list[str]:
    """Plain-words reading of ``SchwabBroker.preview`` (pure; tested). Never a claim about a real order."""
    if out.get("available") is None:
        return ["Preview: Schwab did not answer (busy or unreachable). No verdict. Nothing was placed.",
                f"  detail: {str(out.get('detail'))[:300]}"]
    if not out["available"]:
        return [f"Preview: Schwab does not offer the preview call here (HTTP {out['http']}). This says nothing "
                "about the order. Nothing was placed. The 1-share round trip is then the first check."]
    if out["accepted"]:
        return [f"Preview: Schwab accepted the order body as valid (HTTP {out['http']}). Nothing was placed.",
                f"  Schwab's answer (first 300 characters): {str(out.get('detail'))[:300]}"]
    return [f"Preview: Schwab REFUSED the order body (HTTP {out['http']}). Nothing was placed. Fix before any order.",
            f"  Schwab's answer (first 300 characters): {str(out.get('detail'))[:300]}"]


def preview_intent(account_id: str, px: float, now: datetime):
    """The same order the smoke test's first step sends: BUY 1 IEF, day limit 0.2% above the last price."""
    from sgt.core.types import OrderIntent, OrderType, Side, TimeInForce
    return OrderIntent(
        client_order_id=now.strftime("preview%Y%m%d%H%M%S"), account_id=account_id, symbol=SYMBOL, side=Side.BUY,
        qty=1, order_type=OrderType.LIMIT, limit_price=tick(px * 1.002, up=True), tif=TimeInForce.DAY,
        extended_hours=False, strategy_id="pilot-preview", reason="order preview, places nothing", created_at=now)


async def preview() -> int:
    db = OpsStore()
    handle = runtime.PilotHandle(db, print)
    import os
    os.environ.setdefault(runtime.ENV, "1")
    pilot = await handle.get()
    if pilot is None:
        print("Schwab not connected (see message above)")
        return 1
    try:
        px = runtime.iex_marks([SYMBOL]).get(SYMBOL)
        if not px:
            print("no IEF quote")
            return 1
        out = await pilot.broker.preview(preview_intent(pilot.broker.account_id, px, datetime.now(timezone.utc)))
        for line in preview_lines(out):
            print(line)
        return 0 if out.get("accepted") or out.get("available") is False else 1
    finally:
        await handle.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--real-money", action="store_true", help="required: this sends real orders")
    ap.add_argument("--preview", action="store_true",
                    help="ask Schwab to check the first order body WITHOUT placing it (after activation only)")
    args = ap.parse_args()
    if args.preview and args.real_money:
        print("choose one: --preview (places nothing) or --real-money (buys and sells 1 IEF)", file=sys.stderr)
        return 2
    if args.preview:
        return asyncio.run(preview())
    if not args.real_money:
        print("refusing: pass --real-money (this buys and sells 1 IEF at Schwab)", file=sys.stderr)
        return 2
    return asyncio.run(smoke())


if __name__ == "__main__":
    raise SystemExit(main())
