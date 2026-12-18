"""Schwab pilot wiring for long-running processes (fade listener) and cron jobs.

Off unless ``SGT_PILOT_SCHWAB=1``. Connection failures never stop the paper book: the owner is texted once per
day, the handle retries every RETRY, and real orders simply do not happen until Schwab is reachable again.
The account is chosen by the secret ``schwab_account_last4`` (never logged or texted).
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta

from sgt.ops.sms_style import bold
from sgt.ops.store import OpsStore, utcnow
from sgt.pilot.executor import Pilot

log = logging.getLogger(__name__)

ENV = "SGT_PILOT_SCHWAB"
STRATEGIES_ENV = "SGT_PILOT_STRATEGIES"
BOOK_STRATEGIES = ("6040", "tom")
RETRY = timedelta(minutes=10)
LOGIN_WARN = timedelta(hours=36)


def enabled() -> bool:
    return os.environ.get(ENV) == "1"


def book_strategies() -> tuple[str, ...]:
    """Which book strategies the real pilot runs (2026-12-18, owner brief #68: the first activation is turn-of-month
    alone). ``SGT_PILOT_STRATEGIES`` unset or empty = both, as since 2026-11-05; a comma list selects. A name that is
    not a known strategy selects NOTHING (fail closed: a typo must not fall back to running everything). A strategy
    taken out of the list while it holds shares is no longer managed here: flatten it first."""
    raw = (os.environ.get(STRATEGIES_ENV) or "").strip()
    if not raw:
        return BOOK_STRATEGIES
    names = tuple(dict.fromkeys(s.strip() for s in raw.split(",") if s.strip()))
    if not names or any(n not in BOOK_STRATEGIES for n in names):
        log.error("%s names an unknown strategy; the real pilot runs none", STRATEGIES_ENV)
        return ()
    return names


def _once(db: OpsStore, key: str, send, text: str) -> None:
    from sgt.pilot.fade_real import _once as once
    once(db, key, send, text)


class PilotHandle:
    def __init__(self, db: OpsStore, send) -> None:
        self.db, self.send = db, send
        self.pilot: Pilot | None = None
        self._next_try: datetime | None = None

    async def get(self, now: datetime | None = None) -> Pilot | None:
        if not enabled():
            return None
        now = now or utcnow()
        if self.pilot is not None:
            return self.pilot
        if self._next_try and now < self._next_try:
            return None
        self._next_try = now + RETRY
        from sgt.brokers.schwab import SchwabBroker
        from sgt.core.secrets import get_secret
        broker = None
        try:
            last4 = str(get_secret("schwab_account_last4"))
            if not (len(last4) == 4 and last4.isdigit()):
                raise ValueError("schwab_account_last4 must be 4 digits")
            broker = SchwabBroker("schwab_live", last4)
            await broker.connect()
        except Exception as e:  # noqa: BLE001 - real trading stays off; owner is told in plain words, paper continues
            log.error("schwab pilot connect failed: %s", type(e).__name__)
            if broker is not None:
                await broker.close()
            _once(self.db, f"pilot_connect_fail:{now.date()}", self.send,
                  f"[SGT] ⚠️ {bold('Schwab not connected')} ({type(e).__name__}): no REAL orders until it is. "
                  "Paper book continues. If the login expired, run schwab_auth.py --push-fly on the Mac.")
            return None
        self.pilot = Pilot(self.db, broker)
        log.info("schwab pilot connected")
        return self.pilot

    async def login_check(self, now: datetime | None = None) -> None:
        """Day-6 reminder: Schwab's refresh token lasts ~7 days; texts once a day when under 36 h remain."""
        if self.pilot is None:
            return
        now = now or utcnow()
        h = await self.pilot.broker.health()        # type: ignore[attr-defined]
        left = h.auth_expires_at - now if h.auth_expires_at else None
        if left is None or left < LOGIN_WARN:
            when = "now" if left is None or left.total_seconds() <= 0 else f"within {left.total_seconds() / 3600:.0f} h"
            _once(self.db, f"pilot_login_warn:{now.date()}", self.send,
                  f"[SGT] 🔑 {bold('Schwab login expires')} {when}. On the Mac: "
                  "python scripts/schwab_auth.py --push-fly (2 minutes). Without it REAL orders stop.")

    async def close(self) -> None:
        if self.pilot is not None:
            await self.pilot.broker.close()          # type: ignore[attr-defined]
            self.pilot = None


def iex_marks(symbols: list[str]) -> dict[str, float]:
    """Last IEX trade per symbol from Alpaca market data (the pilot's quote source); missing = absent."""
    import re

    import httpx

    from sgt.ops import vendor_budget
    from sgt.core.secrets import get_secret
    ok = [s for s in symbols if re.fullmatch(r"[A-Z][A-Z0-9.]{0,9}", s)]
    if not ok:
        return {}
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    out: dict[str, float] = {}
    with vendor_budget.client(vendor_budget.BACKGROUND, base_url="https://data.alpaca.markets", headers=h, timeout=5) as c:
        r = c.get("/v2/stocks/trades/latest", params={"symbols": ",".join(ok), "feed": "iex"})
        if r.status_code != 200:
            return {}
        for sym, t in (r.json().get("trades") or {}).items():
            try:
                px = float(t.get("p", 0))
            except (TypeError, ValueError, AttributeError):
                continue
            if sym in ok and px > 0:
                out[sym] = px
    return out


async def flatten(db: OpsStore, send) -> list[str]:
    """FLATTEN for the Schwab pilot: real fades off, kill flag, close the pilot's own positions only."""
    from sgt.pilot import ledger
    from sgt.pilot.fade_real import LIVE_FLAG
    db.set_flag(LIVE_FLAG, "0")
    ledger.init(db)
    ledger.kill(db)
    if not ledger.positions(db) and not ledger.open_orders(db):
        return ["Schwab: no pilot positions"]
    handle = PilotHandle(db, send)
    handle._next_try = None
    pilot = await handle.get()
    if pilot is None:
        return ["Schwab: NOT connected, pilot positions NOT closed; close them in the Schwab app"]
    try:
        marks = iex_marks(sorted({p.symbol for p in ledger.positions(db)}))
        return ["Schwab: " + line for line in await pilot.flatten(marks)]
    finally:
        await handle.close()
