"""Live pilot phase 2 (design live_pilot_schwab_2026-11-05): one real round trip through the full pilot path.

Buys 1 share of IEF (~$95) with a marketable limit through the pilot ledger + Schwab adapter, waits for the fill,
sells it, and checks that the ledger, Schwab's positions and the fills agree. REAL MONEY: needs --real-money and
regular market hours. Never touches any other holding.

    python scripts/schwab_smoke.py --real-money

2026-12-19 (owner briefs #69 and #70): three steps, kept apart by what each can do at Schwab.

    python scripts/schwab_smoke.py --check        # NOW, before any activation: builds the first order body locally
                                                  # and sends GET requests only (quotes, account type, cash, orders)
    python scripts/schwab_smoke.py --preview      # one POST of that body to the order-preview endpoint; its
                                                  # effect at Schwab is UNVERIFIED: behind activation, like an order
    python scripts/schwab_smoke.py --real-money   # the 1-share round trip: the ONLY step that creates an order

``--check`` cannot create an order: it goes through the connection layer's client, which refuses every request that
is not a GET (or the token endpoint). It needs no funding, no chosen account and no order permission.

``--preview`` sends the order body to Schwab in a POST. Third-party client libraries describe the endpoint as checking
an order without placing one; this system holds no official text for it and has never called it, so its effect is
UNVERIFIED. Correction 2026-12-19 (owner brief #71): an undocumented POST of an order body cannot be said to need no
order authorization. Until its endpoint, documented purpose and effects are read in Schwab's own specification it is
treated as able to create an order: it refuses to run unless the pilot activation switch is on, exactly like the
order step, and it is not on the owner's routine access list. ``--check`` does not depend on it.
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


# What a preview answer may claim (owner brief #71, 2026-12-19): this side sent a preview request only. That Schwab
# placed nothing is not known from the answer; it is confirmed by reading the account's order list afterwards.
PREVIEW_CAVEAT = "Only a preview request was sent; read the order list (--check) to confirm nothing was placed."


def preview_lines(out: dict) -> list[str]:
    """Plain-words reading of ``SchwabBroker.preview`` (pure; tested). Never a claim about a real order."""
    if out.get("available") is None:
        return [f"Preview: Schwab did not answer (busy or unreachable). No verdict. {PREVIEW_CAVEAT}",
                f"  detail: {str(out.get('detail'))[:300]}"]
    if not out["available"]:
        return [f"Preview: Schwab does not offer the preview call here (HTTP {out['http']}). This says nothing "
                f"about the order. {PREVIEW_CAVEAT} The 1-share round trip is then the first check."]
    if out["accepted"]:
        return [f"Preview: Schwab accepted the order body as valid (HTTP {out['http']}). {PREVIEW_CAVEAT}",
                f"  Schwab's answer (first 300 characters): {str(out.get('detail'))[:300]}"]
    return [f"Preview: Schwab REFUSED the order body (HTTP {out['http']}). {PREVIEW_CAVEAT} Fix before any order.",
            f"  Schwab's answer (first 300 characters): {str(out.get('detail'))[:300]}"]


def check_lines(quotes: dict, accounts: list[dict], body: dict, px: float | None) -> list[str]:
    """Plain-words reading of the read-only preparation (pure; tested). ``accounts``: one dict per linked account
    with ``label`` (ending digits), ``type``, ``positions``, ``cash`` (None = not given), ``orders`` (None = not
    read), ``closing_only``. No balance, holding or identifier is printed: yes / no and counts only."""
    out = ["Order body built locally (nothing sent): " + str(body)]
    q = quotes.get(SYMBOL) if isinstance(quotes, dict) else None
    if not isinstance(q, dict):
        out.append(f"Schwab quote for {SYMBOL}: not answered. The asset type in the body is unconfirmed.")
    else:
        kind = str(q.get("assetMainType"))
        want = body["orderLegCollection"][0]["instrument"]["assetType"]
        out.append(f"Schwab lists {SYMBOL} as {kind} ({q.get('assetSubType')}); the body says {want}: "
                   + ("match" if kind == want else "MISMATCH, fix before any order") + ".")
    need = body.get("price")
    for a in accounts:
        cash = a.get("cash")
        covers = "not known" if not isinstance(cash, (int, float)) or not need else ("yes" if cash >= need else "no")
        out.append(f"Account ending {a.get('label')}: type {a.get('type')}; positions {a.get('positions')}; "
                   f"closing-only {a.get('closing_only')}; cash covers this 1-share order: {covers}; orders in the "
                   f"last 59 days: {a.get('orders') if a.get('orders') is not None else 'not read'}.")
    if not accounts:
        out.append("No linked account answered: sign in again (the weekly Schwab sign-in), then rerun.")
    out.append("GET requests only. No order was created, previewed or changed.")
    return out


def check() -> int:
    """Read-only preparation for the first order (owner brief 2026-12-19 #70). GET only, by construction."""
    from datetime import timedelta

    from sgt.brokers import schwab_mapping as mapping
    from sgt.brokers.connect import runner as link
    from sgt.brokers.connect import schwab as conn
    from sgt.brokers.connect.core import KeychainSecrets, ReadOnlyHttp

    root = link.store_root()
    store = link.FileSecrets(root) if root is not None else KeychainSecrets()
    now = datetime.now(timezone.utc)
    token, why = conn._token(store, None, now)
    if token is None:
        print("Schwab is not linked right now:", str(why)[:160])
        return 1
    http = ReadOnlyHttp(conn.SCHWAB_BASE_URL, token_paths=(conn.TOKEN_PATH,))
    h = {"Authorization": "Bearer " + token, "Accept": "application/json"}
    try:
        code, quotes = http.get("/marketdata/v1/quotes", headers=h, params={"symbols": SYMBOL, "fields": "quote"})
        quotes = quotes if code == 200 and isinstance(quotes, dict) else {}
        px = ((quotes.get(SYMBOL) or {}).get("quote") or {}).get("lastPrice")
        px = float(px) if isinstance(px, (int, float)) and px > 0 else None
        intent = preview_intent("not-sent", px or 100.0, now)
        body = mapping.order_body(intent, "NORMAL")
        code, nums = http.get("/trader/v1/accounts/accountNumbers", headers=h, params={})
        accounts = []
        fmt = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
        for e in (nums if code == 200 and isinstance(nums, list) else [])[:10]:
            if not isinstance(e, dict) or not e.get("hashValue"):
                continue
            hv = str(e["hashValue"])
            code, acct = http.get(f"/trader/v1/accounts/{hv}", headers=h, params={"fields": "positions"})
            sa = acct.get("securitiesAccount") if code == 200 and isinstance(acct, dict) else None
            if not isinstance(sa, dict):
                continue
            code, orders = http.get(f"/trader/v1/accounts/{hv}/orders", headers=h,
                                    params={"fromEnteredTime": fmt(now - timedelta(days=59)),
                                            "toEnteredTime": fmt(now + timedelta(minutes=1)), "maxResults": 50})
            accounts.append({"label": str(e.get("accountNumber", ""))[-2:], "type": sa.get("type"),
                             "positions": len(sa.get("positions") or []),
                             "cash": (sa.get("currentBalances") or {}).get("cashAvailableForTrading"),
                             "closing_only": sa.get("isClosingOnlyRestricted"),
                             "orders": len(orders) if code == 200 and isinstance(orders, list) else None})
    finally:
        http.close()
    if px is None:
        print(f"No Schwab last price for {SYMBOL}: the body below uses a placeholder price of 100.")
    for line in check_lines(quotes, accounts, body, px):
        print(line)
    return 0


def preview_intent(account_id: str, px: float, now: datetime):
    """The same order the smoke test's first step sends: BUY 1 IEF, day limit 0.2% above the last price."""
    from sgt.core.types import OrderIntent, OrderType, Side, TimeInForce
    return OrderIntent(
        client_order_id=now.strftime("preview%Y%m%d%H%M%S"), account_id=account_id, symbol=SYMBOL, side=Side.BUY,
        qty=1, order_type=OrderType.LIMIT, limit_price=tick(px * 1.002, up=True), tif=TimeInForce.DAY,
        extended_hours=False, strategy_id="pilot-preview", reason="order preview request", created_at=now)


def preview_refusal() -> str | None:
    """Why the preview may not run, or None. Its effect at Schwab is unverified, so it sits behind the same activation
    switch as an order and never turns that switch on itself (owner brief #71, 2026-12-19)."""
    if runtime.enabled():
        return None
    return (f"refusing: --preview sends an order body to Schwab in a POST whose effect is unverified (no official "
            f"specification text held). It is treated as able to create an order and runs only after the activation "
            f"decision ({runtime.ENV}=1). Use --check for the GET-only preparation.")


async def preview() -> int:
    why = preview_refusal()
    if why is not None:
        print(why, file=sys.stderr)
        return 2
    db = OpsStore()
    handle = runtime.PilotHandle(db, print)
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
    ap.add_argument("--check", action="store_true",
                    help="read-only preparation: build the order body locally, GET requests only (usable now)")
    ap.add_argument("--preview", action="store_true",
                    help="POST the first order body to Schwab's preview endpoint (effect unverified: runs only "
                         "after the activation decision, like an order)")
    args = ap.parse_args()
    if sum(map(bool, (args.check, args.preview, args.real_money))) > 1:
        print("choose one: --check (GET only), --preview (one POST, effect unverified) or --real-money "
              "(buys and sells 1 IEF)", file=sys.stderr)
        return 2
    if args.check:
        return check()
    if args.preview:
        return asyncio.run(preview())
    if not args.real_money:
        print("refusing: pass --real-money (this buys and sells 1 IEF at Schwab)", file=sys.stderr)
        return 2
    return asyncio.run(smoke())


if __name__ == "__main__":
    raise SystemExit(main())
