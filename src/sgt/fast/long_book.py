"""Live paper LONG book (owner 2026-11-10, option A "longs first"): the trader's long setups traded on paper as they
happen, texted, listed before shorts. Paper only, no orders.

How it trades: every minute, for each research alert of the last WATCH + a few minutes (including alerts the SHORT
skipped for news or beta >= 3), the tested detectors and fill simulator (`sgt.fast.patterns`, the code of
`prereg_long_setups_2026-11-10`) run on today's CLOSED 1-minute bars. The simulator never looks ahead, so the live entry
and exit are what the test computes on the same bars. One long per alert: the first long setup to fill (ties: bull flag,
red-candle break, break of structure, red-candle close). A halt after the alert (no bar within 5 minutes) uses the
reopen versions (L7). Live bars are IEX (SIP is 15 minutes late on this plan); the OFFICIAL result (nightly, settle)
replays the live trade's own order on SIP bars, as the fade's estimate vs settle (2026-11-11; it was the shadow's
re-detection of the setup before).

Honest label: every long setup LOST on past alerts (-1.2% to -2.8% per trade); this book exists to show live whether
that holds. Respects PAUSE / DISARM; no entry after the last entry minute; at most MAX_OPEN open longs.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, timedelta
from time import monotonic
from typing import Callable

import pandas as pd

from sgt.fast import brief, calc_v1, est_costs, fade, feed_health, live_feed, long_quote, long_shadow, news
from sgt.fast import offer_official
from sgt.fast import patterns as pt
from sgt.fast.fade_texts import live_note, stop_lines
from sgt.fast.fade import ET
from sgt.ops import approvals, chartserver, report_page
from sgt.ops.sms_style import bold, italic
from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)
LONG_KINDS = ("L5v2", "L8", "L5", "L4b", "L6", "L4a", "L7b", "L7a")     # tie order when two fill on the same bar
NAMES = {"L5v2": "bull flag breakout", "L5": "bull flag breakout (v1)", "L4b": "red-candle break",
         "L6": "break of structure", "L8": "base break",
         "L4a": "red-candle close", "L7b": "halt reopen: red-candle break", "L7a": "halt reopen: red-candle close"}
TESTED_N = {"L4a": 2072, "L4b": 754, "L5": 247, "L6": 1149, "L7a": 77, "L7b": 31,     # prereg_long_setups training
            "L5v2": 199,                                                                   # prereg_flag_v2 training
            "L8": 255}       # bot replay, training trades the book still takes: at or under the cost cap and not while
#                              our short is open (prereg_long_cost_cap / prereg_long_while_short, 2026-11-20)
TESTED_WIN = {"L8": 0.37}     # share of those 255 trades that made money; no win rate is stored for the other setups
# 2026-11-19 (owner: "explore the problem and find a fix ... add on top of the complexity and cases for the LONG book";
# docs/findings/long_cases_2026-11-19.md). The setups the LIVE book takes. Until this date it took the first of the
# one-minute setups to fill (L4a/L4b first red candle, L6 break of structure, L7 halt reopen) with a stop at one
# candle's low: 45% of those trades were stopped in the entry minute and 15.6% won (-2.07% / -2.32% a trade,
# training / held-out). The base break (patterns.base_break: wait for some minutes in a narrow range after the alert,
# buy the close above it and above VWAP, stop under the whole base) won 36% / 33% and lost -0.79% / -1.12%; found on
# the free feed's bars and traded on the tape (the live path) -0.82% / -1.29%. On the alerts where NO base forms the
# one-minute setups lost the most (-2.46% / -2.44%): waiting for the base is what skips them. Not yet a winner after
# costs: it runs at test size until live trades decide. The one-minute setups are not deleted: they stay in the
# nightly shadow (long_shadow) and can be put back by adding their kinds here.
# 2026-11-19 night, the whole bot replayed (scripts/long_bot_replay.py, docs/findings/long_bot_replay_2026-11-19.md):
# with the real tick loop on free-feed candles and official results the base break makes -0.89% / -1.01% a trade
# (training / later period) and -1.85% on November's alerts, against -1.29% / -1.83% / -2.54% for the one-minute
# setups: about a third of the dollars lost, never a profit. The base's width cap is 4% since then (patterns).
LIVE_KINDS = ("L8", "L5v2")
# The rule set a decision was made under, on every line of the decision record (audit 2026-11-22). Change it whenever
# a setup, the entry moment, a gate, the stop, the target or the hold changes.
RULE_VERSION = ("long 2026-11-20: base break L8 + bull flag L5v2, bought at the break candle's close, cost cap 1%, no long "
                "while our short is open, 2R, 30 min | restart rule 2026-11-22: a fill on a candle that began before the "
                "listener was back is missed | entry price 2026-12-09 (long-offer-entry-v1): the LIVE paper long is "
                "priced from the offer one exchange shows at the booking (shares shown there only), the signal price "
                "kept apart; no usable offer = recorded unpriceable, never the candle close")
# 2026-12-09: the setups, gates, stop, target, hold and the registered replay are unchanged since 2026-11-20; what
# changed is the price (and so the size) the LIVE paper estimate books. See fade.RULE_VERSION's note.
RULES_BASE = "B1"                    # long_trades.rules of a base-break long: stop under the base, 2R, HOLD; no red-candle
                                     # exit (that exit belongs to the one-minute setups it was tested on)
LIVE_WATCH = max(pt.WATCH, pt.BASE_WATCH)   # how long after its start bar an alert can still produce a setup
MAX_OPEN = 40
GRACE = pd.Timedelta(minutes=pt.TRIGGER_BARS + 2)          # after WATCH: the last setup's order can still fill
MARGIN = pd.Timedelta(minutes=15)                           # candidates outlive the window so the "none" marker lands
# 2026-11-10: after the 11:45 deploy the book booked KULR's 10:39 fill and texted entry + exit at once. A fill whose
# bar started longer ago than this was not seen live (restart, outage): recorded as 'missed', never traded or texted.
# Normal detection is the fill bar's close + one 30 s pass, well inside it. A missed fill is never scored officially.
LIVE_LAG = pd.Timedelta(minutes=5)
# Owner 2026-11-20 ("the main thing was being able to get in at the right time, which is not something we are doing
# optimally for LONGs"; docs/findings/long_entry_timing_2026-11-20.md): a base break is a market order by rule, fixed
# the moment its candle closes, yet the book booked and texted it only when the NEXT feed candle had closed: all 23
# live longs since 2026-11-11 were booked 62 to 88 s after the minute of the price in their text. On the training trades of the live configuration
# the same buy one minute later made 0.46 points less per trade (403 trades), and the break candle's close was nearer
# the tape's price at that moment than the feed's next open (0.43% against 0.61% off). So the buy is booked when the
# break candle closes, at that close, while it is this fresh; the official result is the tape's price in that minute
# (``_score``: the same market order, replayed from the minute the candle closed). Seen later than this (a restart, a
# feed outage): the old path, the feed's next candle.
# EFFECTIVE BEHAVIOUR since long-live-entry-v2 (owner 2026-11-27: "Keep the 90-second window and evidence requirement
# as implemented. Do not add an exemption to permit entry across unknown data. Document its effective behavior; do not
# imply the final 30 seconds remain operationally equivalent to the original window."): the window is still 90 s, and
# a buy also needs every closed minute since the close to be a candle the book holds (``coverage``). A buy at the
# close exists only while NO later candle is held, so from 60 s after the close the one closed minute is unobserved
# and the buy is not made: on a feed that has no candle for that minute a buy at the close happens only when the
# break is seen LESS THAN 60 s after its candle closed. Seen 60 to 90 s after: inside the window, not bought at the
# close, nothing recorded; the feed's next candle decides (the old path). The last 30 s are therefore NOT equivalent
# to the window as approved on 2026-11-20. How many buys used to fall there has not been measured.
AT_CLOSE = pd.Timedelta(seconds=90)
# prereg_long_risk_2026-11-12 addendum A2 (owner chose "both, test the combination first"; it passed): size each long
# by its risk, w = min(1, RISK_D50 / stop distance), and sell at the next open when the fill candle closes below the
# entry (patterns.simulate red_exit). Training per dollar -1.88% vs -2.29%, held-out -1.91% vs -2.37%: still losing.
RISK_D50 = 0.02679                   # training median of (entry - stop) / entry, fixed in the prereg
BOOK = "long book (paper)"           # sgt.learning.live_monitor book name (drift scale)
RULES = "A2"                         # long_trades.rules for trades opened under these rules: the red exit applies only to
                                     # them, live and official, so trades opened before the deploy keep their own rule


def risk_weight(entry: float, stop: float) -> float:
    """R: share of the full size for a long with this stop distance (never above 1; no positive risk -> 0)."""
    d = (entry - stop) / entry if entry > 0 else 0.0
    return min(1.0, RISK_D50 / d) if d > 0 else 0.0


# 2026-11-19 (owner: "act on it"; adversarial pass of that day): on the official tape the book's rules win 15.6% of
# their trades and need 32.6% to break even (held-out 13.9% vs 31.2%); live 17 trades, -2.2% each. No stop, target
# or size SHAPE closes that: tight-stop trades lose less per dollar than wide-stop ones in both samples (-1.6% vs
# -2.4% / -2.8%), so the risk weight below stays as tested. What changes is the exposure: until the book is PROVEN
# by the owner's own standard (playbook section 7: PROOF_N settled live trades and the 95% interval of their mean
# net above zero) a long is a TEST-size trade, at most PROBE_USD (x the risk weight x the drift scale). Every long
# still trades, is texted and is shown; the per-trade percentages that the proof standard reads do not depend on
# size. The owner can set another amount with the flag (dollars); a value that cannot be read never raises size.
PROBE_USD, PROBE_FLAG, PROOF_N = 500.0, "long_probe_usd", 300
PROBE_MIN, PROBE_MAX = 10.0, 100_000.0


def proven(db: OpsStore) -> bool:
    """The proof standard for this book: at least PROOF_N settled live longs whose mean net per trade has a 95%
    interval (mean -/+ 1.96 standard errors) entirely above zero."""
    with db.tx() as c:
        x = [float(r[0]) for r in c.execute("SELECT net FROM long_trades WHERE status='settled' AND net IS NOT NULL")]
    if len(x) < PROOF_N:
        return False
    m = sum(x) / len(x)
    var = sum((v - m) ** 2 for v in x) / (len(x) - 1)
    return m - 1.96 * math.sqrt(var / len(x)) > 0


def probe_usd(db: OpsStore) -> float | None:
    """The most dollars one long may put to work while the book is unproven; None once it is proven (full size)."""
    if proven(db):
        return None
    raw = db.flag(PROBE_FLAG)
    if raw is None or not str(raw).strip():
        return PROBE_USD
    try:
        v = float(raw)
    except ValueError:
        v = math.nan
    if not (math.isfinite(v) and PROBE_MIN <= v <= PROBE_MAX):
        log.error("long test-size flag is %r: using $%.0f", str(raw)[:20], PROBE_USD)
        return PROBE_USD
    return v


def full_weight(db: OpsStore, s: pt.Setup, t: pt.Trade, v: float, entry: float | None = None) -> float:
    """What the fill would get at full size: the SIZE setting x the risk weight x the drift scale (live_monitor).
    ``entry``: the price the long is priced at when that is not the signal price (``price_entry``)."""
    from sgt.learning import live_monitor
    return fade.trade_weight(db, v) * risk_weight(entry or t.entry, s.stop) * live_monitor.scale(db, BOOK)


def weight(db: OpsStore, s: pt.Setup, t: pt.Trade, v: float, entry: float | None = None) -> float:
    """Share of the long book for this fill: the full-size weight, with the SIZE setting capped at the test size
    while the book is unproven (``probe_usd``). ``entry`` (owner 2026-12-09): the price the long is priced at; the
    same risk budget, with the stop distance measured from that price instead of the signal price."""
    from sgt.learning import live_monitor
    base, cap = fade.trade_weight(db, v), probe_usd(db)
    if cap is not None:
        base = min(base, cap / v) if v > 0 else 0.0
    return base * risk_weight(entry or t.entry, s.stop) * live_monitor.scale(db, BOOK)
LiveBars = Callable[[str, datetime], pd.DataFrame]          # (symbol, now) -> today's 1-minute bars (ts = start, UTC)


def rth(f: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Today's regular-session bars that have CLOSED by ``now`` (the research uses RTH bars only).

    2026-11-26 (owner: "verify that entry cutoffs, exits, monitoring, and deployment guards use the same exchange
    calendar"): the session's end is the exchange calendar's close for the day ``now`` falls on (13:00 ET on an early
    close), the calendar every other cutoff of both books already uses (``fade.last_entry``, ``default_close``).
    Until today this was a fixed 16:00, so on an early-close day the free feed's candles of 13:00 to 16:00 counted
    as session candles: an open long whose exit check was late by a minute at the bell could be closed on a
    post-close candle (reproduced on a fixture: a stop booked from the 13:00 candle). No entry was affected (the last
    entry already follows the calendar) and no registered figure (the settle reads official regular-hours bars).
    A full day is unchanged: its close is 16:00. If the calendar cannot be read, the fixed 16:00 stays (logged)."""
    if f is None or f.empty:
        return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])
    et = f.ts.dt.tz_convert(ET)
    m = et.dt.hour * 60 + et.dt.minute
    keep = (m >= 9 * 60 + 30) & (m < 16 * 60) & (f.ts + pt.BAR <= pd.Timestamp(now))
    try:
        keep &= f.ts < pd.Timestamp(default_close(pd.Timestamp(now).tz_convert(ET).date().isoformat()))
    except Exception:  # noqa: BLE001 - not a session, or no calendar: the fixed regular hours above, said in the log
        log.exception("long book: no session close from the calendar; using 16:00 ET")
    return f[keep].sort_values("ts").reset_index(drop=True)


def candidates(db: OpsStore, now: datetime) -> list[dict]:
    """Today's research alerts still inside their long window, with no long trade yet."""
    session = now.astimezone(ET).date().isoformat()
    since = iso(now - (LIVE_WATCH + GRACE + MARGIN + pd.Timedelta(fade.MAX_ENTRY_DELAY)
                       + long_shadow.REOPEN_MAX).to_pytimedelta())
    with db.tx() as c:
        rows = c.execute(
            "SELECT id, symbol, session, posted_at, status, reason, via, recovered_at FROM fade_trades f WHERE "
            "session=? AND posted_at>=? "
            "AND " + long_shadow.QUALIFY + " AND " + long_shadow.FIRST + " AND NOT EXISTS (SELECT 1 FROM long_trades t "
            "WHERE t.fade_id=f.id) ORDER BY id",
            (session, since, *long_shadow.QUALIFY_ARGS, *long_shadow.QUALIFY_ARGS)).fetchall()
    return [dict(r) for r in rows]


# Owner 2026-11-17 (decision 4, found with the replay lab on MPU: buy 1.51, stop 1.50, target 1.53 on a stock that
# costs 1.3% to trade): a long whose 2R target, IF HIT, does not beat the estimated round-trip cost cannot win. On the
# stored long-book test 211 of 2,242 training trades (9%) were such trades: none won except one gap fill, mean -1.26%;
# held-out 52 of 724, -1.20% (docs/findings/prereg_long_nowin_2026-11-17.md). Such a fill is not taken; the book
# takes the next setup of that alert that can win, if one fills.
def no_win(symbol: str, s: pt.Setup, t: pt.Trade) -> bool:
    """True when the 2R target would not beat the estimated cost of the trade. No cost estimate -> False (not judged)."""
    c = est_costs.cost("long", symbol, t.entry_ts.to_pydatetime(), t.entry)
    return c is not None and t.entry > 0 and pt.RR * (t.entry - s.stop) / t.entry <= c


# Owner 2026-11-20 (decision A after the SVRE loss; docs/findings/prereg_long_cost_cap_2026-11-20.md): the long rules
# are break-even before costs in every cost band, so where the estimated round-trip cost is highest the loss is
# largest. Bot replay, trades above 1% against the rest: training -1.24% (n 111) against -0.53% (n 395), held-out
# -1.58% (n 33) against -0.61% (n 117), p 0.17; November's 21 trades the other way. With the gapper spread model
# "above 1%" is a stock under $5 bought before 10:30 ET. Such a fill is NOT bought and not texted: the alert's long is
# recorded as ``costly`` with its entry, scored each night on the official tape like a watched long (never in a total),
# and the count is reread at COST_REREAD. As in the test, the alert gets no other long. It makes the book lose less;
# it does not make it a winner (the kept trades lost -0.53% / -0.61%).
COST_CAP, COST_REREAD = 0.01, 50
COST_TESTED = -0.0158                  # held-out mean net of the trades above the cap (what the skipped ones lost)


def costly(symbol: str, t: pt.Trade) -> bool:
    """True when the estimated round-trip cost of this fill is above COST_CAP. No cost estimate -> False (not judged)."""
    c = est_costs.cost("long", symbol, t.entry_ts.to_pydatetime(), t.entry)
    return c is not None and c > COST_CAP


# Owner 2026-11-20 (JMIA: short from $2.78 and, twenty minutes later, long the same stock; his rule "no long while our
# short on it is open"; docs/findings/prereg_long_while_short_2026-11-20.md). A real account cannot hold both sides of
# one stock: the buy would close the short. Bot replay, longs taken while the short is open against the others:
# training -0.95% (n 179) against -0.54% (n 327), held-out -1.47% (n 64) against -0.35% (n 86), p 0.08 (PASS as
# registered, not proof). A fill on a stock whose fade is open is NOT bought and not texted: recorded as ``short_open``
# with its entry, scored each night like a watched long (never in a total), reread at SHORT_REREAD; the alert gets no
# other long (as tested). With the cost cap about half the longs remain (-0.26% / -0.23% a trade): less loss, no profit.
SHORT_TESTED, SHORT_REREAD = -0.0147, 50      # held-out mean net of the longs taken while the short was open


def short_open(db: OpsStore, symbol: str, session: str) -> bool:
    """True while the short book holds an open fade on this stock today: the row's status at THIS moment. A stop
    the official-tape check books afterwards ends the lock when the check decides, not at the candle time it
    stores (owner 2026-12-07; tests/fast/test_retro_close.py)."""
    with db.tx() as c:
        return c.execute("SELECT 1 FROM fade_trades WHERE symbol=? AND session=? AND status='open' LIMIT 1",
                         (symbol, session)).fetchone() is not None


Fill = tuple[pt.Setup, pt.Trade]


def live_setups(f: pd.DataFrame, row: dict) -> list[pt.Setup]:
    """The setups the live book may take for one alert on the closed bars ``f``: the start bar and the halt handling
    of the shadow (long_shadow.setups), the base break from that start bar, kept to LIVE_KINDS."""
    found, start = long_shadow.setups(f, {**row, "status": "live"})     # halts decided from the bars, as the shadow
    if start is None:
        return []
    return [s for s in found + pt.base_break(f, start) if s.kind in LIVE_KINDS]


def fills(f: pd.DataFrame, row: dict, latest: pd.Timestamp) -> tuple[Fill | None, Fill | None]:
    """(the first long setup to fill that can win, the first one that filled but cannot); each None when there is
    none yet. Ties on the fill bar go by LONG_KINDS."""
    ok, dead = [], []
    for s in live_setups(f, row):
        if s.side != "long":
            continue
        t = pt.simulate(f, s, latest=latest)
        if t is not None:
            (dead if no_win(row["symbol"], s, t) else ok).append((t.entry_ts, LONG_KINDS.index(s.kind), s, t))
    pick = lambda xs: min(xs, key=lambda x: (x[0], x[1]))[2:] if xs else None  # noqa: E731
    return pick(ok), pick(dead)


def at_close(f: pd.DataFrame, row: dict, now: datetime, latest: pd.Timestamp) -> Fill | None:
    """The base break whose candle has just closed, bought now at that close (see AT_CLOSE). None when the candle
    closed longer ago than AT_CLOSE, when the feed already shows a later candle (``fills`` decides then), when another
    long order of this alert is still pending (the first to fill is taken, as tested), or when the buy cannot beat
    its cost (``no_win``: the feed's own fill is judged later, as before).

    A fill returned here is not yet a buy: ``tick`` opens it only when every closed minute since the close is a held
    candle, which from 60 s after the close it cannot be (see the note at ``AT_CLOSE``)."""
    from sgt.fast import long_armed

    live = [s for s in live_setups(f, row) if s.side == "long" and long_armed.pending(f, s, now, latest)]
    if len(live) != 1 or live[0].kind != "L8" or live[0].trigger is not None:
        return None
    s = live[0]
    if pd.Timestamp(now) - s.ready > AT_CLOSE:
        return None
    ref = long_armed.reference(f, s)
    if ref is None or not ref > s.stop:
        return None
    t = pt.Trade(s.kind, "long", s.ready, ref, s.ready, ref, "open", 0.0)
    return None if no_win(row["symbol"], s, t) else (s, t)


def at_close_line(s: pt.Setup, now: datetime) -> str:
    """The LONG IN card's line for a buy booked when the break candle closed (it starts with a newline)."""
    ago = max(0, int((pd.Timestamp(now) - s.ready).total_seconds()))
    return f"\n⏱ Break candle closed {s.ready.tz_convert(ET):%H:%M:%S} ET ({ago}s ago): buy at market now"


# what of the pricing record is repeated on ``entry_ref`` (the reference's own record), under names of its own
PRICED_REF = {"rule": "price_rule", "px": "priced", "size": "priced_size", "at": "priced_at", "age_s": "priced_age_s",
              "source": "price_source", "intended_shares": "intended_shares", "priced_shares": "priced_shares",
              "partial": "partial", "risk": "risk", "reward": "reward", "rr": "rr", "cost_rule": "cost_rule"}


def price_entry(db: OpsStore, s: pt.Setup, t: pt.Trade, read, symbol: str, now: datetime) -> dict:
    """Price a live paper long from the offer standing at its booking (owner 2026-12-09, ``long_quote.PRICE_RULE``).

    Returns the pricing record. With ``px``: the long is opened at that offer; ``weight`` is the existing risk budget
    (SIZE or the test size x the risk weight x the drift scale) with the stop distance measured from the offer, then
    cut to the shares the exchange SHOWED (``priced_shares`` of ``intended_shares``; nothing beyond the displayed
    size is assumed to fill, and those shares are simply not in the paper long); ``risk`` / ``reward`` are the
    distances from the offer to the setup's own stop and target (the target stays 2R from the SIGNAL price).
    With ``class``: not opened. UNPRICEABLE when no usable offer could be read (``long_quote.offer`` names the
    criteria), INVALIDATED when the offer is at or under the stop, EXPIRED when it is at or above the target. No
    minimum reward-to-risk is applied: that would be a new rule, and none was decided.
    Never raises: anything unexpected is UNPRICEABLE with its reason. Never falls back to the candle's price."""
    # ``age_limit_s``: the quote-age limit in force at this booking (owner 2026-12-09: 60 s, interim; 90 s before)
    out = {"rule": long_quote.PRICE_RULE, "reference": float(t.entry), "booked_at": iso(now),
           "age_limit_s": long_quote.MAX_AGE_S}
    try:
        q = long_quote.offer(read, symbol, now)
        out.update({k: q[k] for k in ("source", "px", "size", "ask", "ask_size", "bid", "bid_size", "at", "age_s")
                    if q.get(k) is not None})
        # 2026-12-10 (owner: feed provenance): requested feed, its identifier and version, and the exchange code the
        # vendor put on each side of the quote that priced (or refused) this long
        out["feed"] = live_feed.stamp(now, live_feed.LONG_ENTRY_QUOTE, ask_exchange=q.get("ask_exchange"),
                                      bid_exchange=q.get("bid_exchange"),
                                      quote_at=q.get("at"))
        if q.get("why") or not _usable(q.get("px")):
            return {**out, "class": UNPRICEABLE,
                    "cause": f"no usable offer at the booking: {q.get('why') or 'no price in the quote'}"[:WHY_MAX]}
        px, stop, tgt = float(q["px"]), float(s.stop), target(s, t)
        if px <= stop:
            return {**out, "class": INVALIDATED, "cause": f"the offer at the booking (${px:,.2f}) was at or under the "
                                                          f"stop (${stop:,.2f})"}
        if px >= tgt:
            return {**out, "class": EXPIRED, "cause": f"the offer at the booking (${px:,.2f}) was at or above the "
                                                      f"target (${tgt:,.2f})"}
        v = nav(db)
        full = weight(db, s, t, v, entry=px)
        want = full * v / px
        got = min(want, float(q["size"]))
        risk, reward = (px - stop) / px, (tgt - px) / px
        # owner 2026-12-09 (correction): the entry spread is IN this price, so the live estimate of a long opened
        # from this record is charged the exit half of the modeled spread only (``est_costs.OFFER_RULE``)
        return {**out, "weight": full * got / want if want > 0 else full, "weight_before_size": full,
                "intended_shares": round(want, 2), "priced_shares": round(got, 2), "partial": bool(got < want - 1e-9),
                "risk": round(risk, 5), "reward": round(reward, 5), "rr": round(reward / risk, 3),
                "cost_rule": est_costs.OFFER_RULE}
    except Exception as exc:  # noqa: BLE001 - fail closed: a long that cannot be priced is not opened
        log.exception("pricing of the long for %s failed", symbol)
        return {"rule": long_quote.PRICE_RULE, "reference": float(t.entry), "booked_at": iso(now),
                "age_limit_s": long_quote.MAX_AGE_S, "class": UNPRICEABLE,
                "cause": f"no usable offer at the booking: the pricing failed ({type(exc).__name__})"}


def entry_reference(s: pt.Setup, t: pt.Trade, now: datetime, at_close: bool, last=None, symbol: str | None = None,
                    venue=None, shares: float | None = None) -> dict:
    """What the booked price of a long IS (owner 2026-11-25): a reference, not a fill. Its basis (the break candle's
    close, or the feed's next candle open), the time it refers to, how old it was when the book booked it, and the
    free feed's last trade at that moment when ``last`` (the live quote, with its ``seen`` record) can give one.
    ``venue`` (a quote reader, ``sgt.fast.long_quote``): what ONE exchange was offering at the booking, with the
    quote's age, its displayed size against the order's ``shares`` and its distance from the booked price. A past
    trade is never called a price on offer, and one exchange's offer is never called a fill.
    Never raises and never decides anything: a failed read leaves that part out."""
    ref_at = s.ready if at_close else t.entry_ts
    # Three different things can be the booked price, and the label must not call one by another's name: the break
    # candle's close (age = since that close); a buy-stop's trigger, filled somewhere inside a candle (age = since that
    # candle BEGAN, so the fill itself is younger); the open of the feed's next candle (age = since that open).
    basis = ("the break candle's close" if at_close else
             "the buy-stop trigger, filled inside a free-feed candle" if s.trigger is not None else
             "the free feed's next candle open")
    out = {"basis": basis, "booked": float(t.entry), "ref_at": iso(pd.Timestamp(ref_at).to_pydatetime()),
           "age_s": round(max(0.0, (pd.Timestamp(now) - pd.Timestamp(ref_at)).total_seconds()), 1),
           "age_from": "the candle's close" if at_close else "the start of the fill candle"}
    if last is not None and symbol:
        try:
            px = last(symbol)
            seen = (getattr(last, "seen", None) or {}).get(symbol) or {}
            if px is not None and px > 0 and seen.get("at"):
                out.update(last_px=float(px), last_at=str(seen["at"]), last_vs_booked=round(float(px) / float(t.entry) - 1, 5))
            else:
                out["last_note"] = str(seen.get("why") or "no free-feed trade to read")[:120]
        except Exception as exc:  # noqa: BLE001 - evidence only; the entry is already booked
            out["last_note"] = f"read failed ({type(exc).__name__})"
    if venue is not None and symbol:
        out.update(long_quote.venue(venue, symbol, float(t.entry), now, shares))
    return out


REF_MAX = 2000          # characters of ``entry_ref``; its notes are bounded, so this is never reached in practice
REF_CORE = ("basis", "booked", "ref_at", "age_s", "age_from")


def _ref_json(ref: dict) -> str:
    """``entry_ref`` as stored: whole, or (should it ever outgrow REF_MAX) its core fields. Never a cut-off string."""
    out = json.dumps(ref, default=str)
    return out if len(out) <= REF_MAX else json.dumps({k: ref.get(k) for k in REF_CORE}, default=str)


def _shares(db: OpsStore, fade_id: int, entry: float) -> float | None:
    """The shares the booked long stands for (its weight x the long book's value / its booked price)."""
    with db.read() as c:
        w = c.execute("SELECT weight FROM long_trades WHERE fade_id=?", (fade_id,)).fetchone()
    return float(w[0]) * nav(db) / entry if w and w[0] and entry > 0 else None


def reference_line(ref: dict) -> str:
    """The LONG IN card's line that says the price in the headline is a reference (it starts with a newline)."""
    age = (f"{ref['age_s']:.0f} s old when booked" if ref.get("age_from") == "the candle's close" else
           f"that candle began {ref['age_s']:.0f} s before the booking")
    if ref.get("priced"):     # owner 2026-12-09: priced from the offer; the offer's own facts lead the card
        line = (f"\n    Signal price ${ref['booked']:.2f}: {ref['basis']}, {age}. The paper long is priced at the offer "
                f"(${ref['priced']:.2f}), not at this price")
        if ref.get("last_px"):
            at = pd.Timestamp(ref["last_at"]).tz_convert(ET)
            line += f"; free feed last trade ${ref['last_px']:.2f} at {at:%H:%M:%S} (a past trade, not a price on offer)"
        return line + "."
    line = f"\n    Booked at ${ref['booked']:.2f}: {ref['basis']}, {age}. A reference price, not a fill"
    if ref.get("last_px"):
        at = pd.Timestamp(ref["last_at"]).tz_convert(ET)
        line += (f"; free feed last trade ${ref['last_px']:.2f} at {at:%H:%M:%S} ({ref['last_vs_booked']:+.1%}; a past "
                 f"trade, not a price on offer)")
    return line + "." + long_quote.venue_line(ref)


def first_fill(f: pd.DataFrame, row: dict, latest: pd.Timestamp) -> Fill | None:
    """The first long setup to fill that the book would take (None = none yet)."""
    return fills(f, row, latest)[0]


# Owner 2026-11-13 (option A "measure-only"): the long book is a tested loser in every slice (A2 training -2.09% per
# trade, win 14%; every time-of-day bucket, setup and stop width negative) and the owner's bull flag and BoS rules also
# failed. Flag ``long_off``: "0" or absent = on, anything else = off (fail closed: no new longs). Open longs
# still exit and settle; the nightly long shadow (long_shadow) keeps scoring every alert, so nothing stops being
# measured. Back on only by the owner's word, for a rule that passed its pre-registered test.
# Owner 2026-11-17 (decision 1B: "measure-only + one 'seen, not traded' text"): while off, the book still WATCHES. The
# long it would have opened is recorded with status ``seen`` and texted once as seen, not traded: no position, no
# exit text, never in a total (every total reads open / est_closed / settled). The nightly settle scores what it
# would have made on official bars (the row stays ``seen``), so the measurement is of the book's own rule.
OFF_FLAG = "long_off"
SEEN, NOWIN = "seen", "nowin"       # long_trades.status: watched while off / filled but could not beat costs
COSTLY = "costly"                   # filled, not bought: estimated cost above COST_CAP (owner 2026-11-20)
SHORT_OPEN = "short_open"           # filled, not bought: our own short on the stock was open (owner 2026-11-20)
# Owner 2026-11-25 evening (decision B on the open question of docs/findings/long_stop_detection_2026-11-25.md,
# section 6 C): "Trigger setup discovered after its opportunity is over: B - record-only. Do not book a position
# retrospectively. Preserve the hypothetical replay separately and document the prospective effective version. Do not
# remove historical observations or silently change registered sample membership."
# The book reads closed candles, so a fill inside a candle is seen when that candle has closed. When the candles it
# holds at that moment already determine the long's EXIT as well (``already_over``), nothing was ever open: the
# setup is recorded with status ``over`` and no live paper long is opened, no text is sent. The nightly settle
# replays its order on official candles like every watched row (the hypothetical replay, on the row, in no total).
# PROSPECTIVE: rows made before this version are untouched (FCUV 11-25, long 89, stays a live paper long and stays
# in the registered sample). docs/findings/long_over_record_only_2026-11-25.md says what this does to the samples.
OVER = "over"                       # filled, not opened: recorded under long-live-entry-v2 (its class says why)
ENTRY_RULE = ("long-live-entry-v2 2026-11-25: a live paper long is opened only while its exit is still undetermined on "
              "the candles the book holds and every closed minute since its entry is a candle the book holds; else "
              "record-only, classed expired / invalidated / insufficient data")
# Owner 2026-11-26, confirming the scope: "Apply record-only handling to every long setup where its existing
# eligibility window or trigger opportunity has demonstrably expired. Define 'already over' using each setup's
# specification. Do not reject a still-valid setup merely because its qualifying candle completed earlier. Unknown
# cases need an explicit reason, not retrospective booking." and "Keep the reason on the site and in the nightly
# counts, distinguishing expired, invalidated, and insufficient-data cases."
# Every setup recorded and not opened carries its class on the row (``long_trades.not_opened``, JSON), decided by
# the setup's own specification (``rules_of``: the base break has a stop, a 2R target and the hold; every other kind
# has the red-candle exit as well):
#   EXPIRED      the opportunity ran out: the fill was older than LIVE_LAG when seen, or its candle began before the
#                listener was back (status ``missed``, as before this version); the 2R target was already reached;
#                the hold window or the session had ended (status ``over``)
#   INVALIDATED  the setup's own exit already said out: its stop was reached (every kind), or its fill candle closed
#                under the entry where the specification has the red-candle exit (status ``over``)
#   NO_DATA      it cannot be told: a candle from the fill on has no usable price, the long's own levels are not
#                usable prices, or the check failed. Recorded with that reason (status ``over``); never opened on a
#                guess and never booked later
# A fill whose candle has closed and whose exit is still undetermined is opened exactly as before: a closed
# qualifying candle is never a reason by itself.
# Owner 2026-11-26 (second message): "A missing free-feed candle need not automatically invalidate a setup, but it
# also cannot prove that the stop or target was untouched. Distinguish confirmed quiet intervals from unknown
# coverage. If entry eligibility depends on an unobserved interval and cannot be established, record insufficient
# data rather than open retrospectively."
# Owner 2026-11-27, correcting the first version of this (which called a missing minute with a later candle held
# "confirmed quiet" and opened across it): "A later candle does not prove an earlier missing minute had no trades,
# even on the free feed, unless the provider guarantees completeness and that guarantee is verified. Label such
# intervals 'missing candle; later data available', not 'confirmed quiet'. If eligibility requires establishing that
# no stop, target, or invalidation occurred during that interval, treat it as unknown unless adequate evidence
# resolves it. This applies throughout the existing window; do not replace missing evidence with a new arbitrary
# timeout." and "Keep the approved 90-second buy-at-close window unchanged ... Window duration and sufficient evidence
# for entry are separate requirements."
# ``coverage``: a closed minute since the entry with no candle is either MISSING (a later candle is held: "missing
# candle; later data available") or has NO CANDLE AND NONE AFTER. Neither shows that nothing traded there, and
# nothing the book reads today can resolve either (no completeness guarantee of the feed is verified), so both are
# unknown: while any exists the long is not opened; the book looks again each pass; if the existing five-minute
# window ends first the setup is recorded as insufficient data, with the label in its cause. No timer is added. The
# buy at the break candle's close keeps its 90 s window (``AT_CLOSE``, unchanged) and meets the same evidence
# requirement inside it: no exemption.
EXPIRED, INVALIDATED, NO_DATA = "expired", "invalidated", "insufficient data"
# Owner 2026-12-09 (long-offer-entry-v1): "Missing, stale, or unusable quotes need an explicit unpriceable status. Do
# not substitute the old candle close. Reject an entry already outside its valid stop/target conditions."
#   UNPRICEABLE  everything above allowed the long, and no usable offer could be read at the booking (no quote, a
#                failed read, no offer or no shares on it, a crossed quote, a quote older than the bound): recorded
#                with that reason (status ``over``), never opened at the candle's price, decided once, never retried
# An offer at or under the stop is INVALIDATED and one at or above the target is EXPIRED, with the offer in the cause.
UNPRICEABLE = "unpriceable"
CLASSES = (EXPIRED, INVALIDATED, NO_DATA, UNPRICEABLE)
CLASS_OF = {"stop": INVALIDATED, "red": INVALIDATED, "target": EXPIRED, "time": EXPIRED}
WHY_MAX = 200                       # characters of a recorded cause (bounded: one cause can name an exception type)
WATCHED = (SEEN, COSTLY, SHORT_OPEN, OVER)   # never a trade, never in a total; scored nightly on the official tape


def is_off(db: OpsStore) -> bool:
    v = db.flag(OFF_FLAG)
    return v is not None and v != "0"


# Owner 2026-12-25 ("Retire it.", after 35 settled paper longs at -2.20% a trade, t -2.91, and no tested setup that
# made money; docs/findings/ssr_limit_read_2026-12-25.md, section 7). Flag value ``retired``: off as above (no new
# long; an open one still exits and settles) AND silent: no "seen, not traded" text, no armed text, no daily
# reminder. The setup the book would have opened is still recorded as ``seen`` and scored nightly, so the record and
# the long shadow lose nothing. Back on only by the owner's word.
RETIRED = "retired"


def is_retired(db: OpsStore) -> bool:
    return db.flag(OFF_FLAG) == RETIRED


def _window_over(row: dict, now: datetime) -> bool:
    posted = pd.Timestamp(row["posted_at"]).tz_convert("UTC")
    return pd.Timestamp(now) >= posted + pd.Timedelta(fade.MAX_ENTRY_DELAY) + long_shadow.REOPEN_MAX + LIVE_WATCH + GRACE


# 2026-11-19: with the base break an alert that has not traded stays a candidate for its whole window (before, 87% of
# alerts had a one-minute fill within minutes and left the list), and every candidate costs one bar request a pass.
# The busiest stored day (2026-11-11, 55 alerts) had 27 alerts inside one window: 108 requests a minute from this loop
# alone on a data key the short book's stop checks share. Bounded: at most MAX_LOOKS candidates are read per pass, the
# ones not read for the longest first. Up to MAX_LOOKS candidates (every day but two of the last eleven) nothing
# changes; above it each candidate is read every second pass (every third above 2 x MAX_LOOKS).
MAX_LOOKS = 15
_looked: dict[int, datetime] = {}      # fade id -> when the book last read its bars (this process)


def _turn(rows: list[dict], now: datetime) -> list[dict]:
    """The candidates to read this pass: all of them up to MAX_LOOKS, else the MAX_LOOKS not read for the longest
    (never read first; ties by id), in id order."""
    ids = {r["id"] for r in rows}
    for k in [k for k in _looked if k not in ids]:
        del _looked[k]
    pick = rows
    if len(rows) > MAX_LOOKS:
        never = datetime.min.replace(tzinfo=now.tzinfo)
        pick = sorted(sorted(rows, key=lambda r: (_looked.get(r["id"], never), r["id"]))[:MAX_LOOKS], key=lambda r: r["id"])
        log.info("long book: %d candidates, reading %d this pass", len(rows), len(pick))
    for r in pick:
        _looked[r["id"]] = now
    return pick


def live_from(row: dict, up_since: datetime | None) -> pd.Timestamp | None:
    """Since when the book could act on this alert in this process: the later of the alert's recovery (a replay
    after a restart, ``sgt.fast.alert_recovery``) and the listener's start. None = always (no restart involved).
    Listener recovery 2026-11-22 (owner: "never use a historical price as an executable entry"): a fill on a candle
    that began before this moment was not watched live, so it is ``missed``, as LIVE_LAG already says for fills more
    than five minutes old. For an alert handled live both marks are before the alert, so nothing changes."""
    marks = [pd.Timestamp(t) for t in (row.get("recovered_at"), up_since) if t]
    return max(m if m.tzinfo else m.tz_localize("UTC") for m in marks) if marks else None


SWEEP_EVERY = 15.0      # seconds: while candidates are being read, open longs are re-checked at least this often


def tick(db: OpsStore, bars: LiveBars, send, now: datetime | None = None, arm=None, rule=None,
         up_since: datetime | None = None, on_sweep=None, last_trade=None, venue_quote=None, stop_print=None,
         price_from_offer: bool = False) -> int:
    """One pass: advance the open longs FIRST, then look for new ones, then advance again when one was opened (its
    first exit check, in the pass that opened it, as before). Open longs first (operational risk review 2026-11-23):
    each candidate costs a bar request (up to MAX_LOOKS a pass, 5 s timeout each) and the exit check of the open
    longs used to wait behind all of them; they are also re-checked whenever SWEEP_EVERY has gone by meanwhile.
    ``on_sweep()`` is called at each exit check. Returns the number of longs opened. A base break is opened
    when its candle closes (``at_close``, owner 2026-11-20), any other fill when the feed shows it. ``arm`` (a text
    sender, owner 2026-11-18): a setup whose order is still pending is texted once BEFORE it fills
    (``sgt.fast.long_armed``); None = no armed texts. ``rule`` (a text sender): the trader's rule is texted when it would leave a long
    (``sgt.fast.trader_rule``); None = recorded without a text. The book's own fills are the same either way.
    ``last_trade`` (2026-11-25): the live quote (``last_trade(symbol)`` -> the free feed's last trade price, with its ``seen``
    record); read once AFTER a long is booked, only to say on the record and in the text how far the booked
    reference price was from the feed's last trade. It decides nothing. ``stop_print`` (2026-11-25): the free feed's
    raw last print (``stop_print(symbol)`` -> ``{"px", "at"}`` or ``{"why"}``), read for OPEN longs at each exit check
    (``between_candles``, at most TICK_LOOKS a check): a print at or under a long's stop closes the live paper long
    before its candle closes. None = closed candles only. ``venue_quote`` (2026-11-25): a quote reader
    (``sgt.fast.long_quote``), read at the same point, for what one exchange was offering. It decides nothing.
    ``price_from_offer`` (owner 2026-12-09; the live listener sets it): the long is PRICED from that quote, read once
    BEFORE the booking (``price_entry``); no usable offer = recorded unpriceable, not opened. False (replays of the
    tick loop, as before this version): booked at the signal price, and the quote stays a label."""
    fixed, now = now, now or utcnow()

    def sweep(when: datetime) -> float:
        done = None
        if on_sweep is not None:
            try:
                done = on_sweep()                          # may hand back what to call when the check is over
            except Exception:  # noqa: BLE001 - a measurement; the check itself goes on
                log.exception("sweep hook failed")
        try:
            _advance(db, bars, send, when, stop_print)
        finally:
            if callable(done):
                try:
                    done()
                except Exception:  # noqa: BLE001 - a measurement
                    log.exception("sweep hook failed")
        return monotonic()

    last, opened = sweep(now), 0
    for row in _turn(candidates(db, now), now):
        if monotonic() - last >= SWEEP_EVERY:
            last = sweep(fixed or utcnow())
        try:
            if db.paused() or approvals.disarmed(db, now):
                continue
            off = is_off(db)                               # measure-only: watched and texted as seen, never opened
            if not off:
                with db.tx() as c:
                    n_open = c.execute("SELECT COUNT(*) FROM long_trades WHERE status='open'").fetchone()[0]
                if n_open >= MAX_OPEN:
                    continue
            raw = bars(row["symbol"], now)
            f = rth(raw, now)
            latest = long_shadow._latest(row["session"])
            hit, dead = fills(f, row, latest) if len(f) else (None, None)
            now_line = ""
            if hit is None and len(f):
                hit = at_close(f, row, now, latest)        # owner 2026-11-20: bought when the break candle closes
                now_line = at_close_line(hit[0], now) if hit else ""
            if hit is None:
                if _window_over(row, now):                 # nothing the book takes: say whether a no-win fill was why
                    _insert(db, row, *(dead or (None, None)), NOWIN if dead else "none", now)
                elif arm is not None and len(f) and not short_open(db, row["symbol"], row["session"]):
                    _arm(db, row, f, now, off, arm, matrix_line(raw, now))
                continue
            s, t = hit
            since = live_from(row, up_since)
            stale = pd.Timestamp(now) - t.entry_ts > LIVE_LAG
            seen_to = coverage(f, row["session"], t.entry_ts, now)
            if stale or (since is not None and t.entry_ts < since):
                # the decision line says which rule made it "missed", so the restart rule's cases can be counted
                why = "fill older than 5 min when seen" if stale else "fill candle began before the listener was back"
                # owner 2026-11-26: the window ran out. Where the feed's coverage since the entry was never
                # established either, that is the class (insufficient data), with both facts in the cause
                gone = ({"class": NO_DATA, "cause": f"{why}; {unobserved_words(seen_to)}"} if unobserved(seen_to) else
                        {"class": EXPIRED, "cause": why})
                _insert(db, row, s, t, "missed", now, not_opened=gone, missed_why=why,
                        live_since=iso(since.to_pydatetime()) if since is not None else None)
                log.info("long %s %s filled %s, before the book saw it: missed", row["symbol"], s.kind, t.entry_ts)
                continue
            if costly(row["symbol"], t):                   # owner 2026-11-20: not bought, not texted, scored nightly
                _insert(db, row, s, t, COSTLY, now)
                continue
            if short_open(db, row["symbol"], row["session"]):   # owner 2026-11-20: one account, one side
                _insert(db, row, s, t, SHORT_OPEN, now)
                continue
            over = already_over(f, row, s, t, now)         # owner 2026-11-25: never booked retrospectively
            if over is not None:
                why = over_reason(over) + gap_before(seen_to, over)
                _insert(db, row, s, t, OVER, now, reason=why, not_opened={**over, "cause": why}, entry_rule=ENTRY_RULE,
                        over=json.dumps(over), seen_after_s=round((pd.Timestamp(now) - t.entry_ts).total_seconds(), 1))
                log.info("long %s %s: recorded, not opened (%s: %s)", row["symbol"], s.kind, over["class"], why)
                continue
            # owner 2026-11-26 and 2026-11-27: not opened across a minute the book holds no candle for, whether or
            # not later candles are held. The buy at the break candle's close is under the same requirement inside its
            # own 90 s window (window duration and evidence are separate requirements): seen 60 to 90 s after that
            # close, one closed minute has no candle, so it is not bought in that pass; the feed's next candle
            # decides, as for a break first seen after the window.
            if unobserved(seen_to):
                log.info("long %s %s: not opened in this pass: %s", row["symbol"], s.kind, unobserved_words(seen_to))
                continue                                   # looked at again next pass; recorded when the window ends
            if off:
                if _insert(db, row, s, t, SEEN, now) and not is_retired(db):      # retired: recorded, never texted
                    send(seen_text(db, row["symbol"], s, t) + now_line + matrix_line(raw, now))
                continue
            # owner 2026-12-09 (long-offer-entry-v1): every check above allowed the long. It is priced now, from the
            # offer one exchange shows, read ONCE (the same quote is the one its record shows). No usable offer, or
            # an offer already outside the stop / target: recorded with its class and reason, not opened, no text.
            quote_once, priced = long_quote.once(venue_quote), None
            if price_from_offer:
                # the quote is read NOW, which can be many seconds after this pass began (every candidate before
                # this one cost a bar request; SWEEP_EVERY exists for that reason). Its age is measured at the read:
                # against the pass's start a fresh quote would look like one from the future and be refused.
                priced = price_entry(db, s, t, quote_once, row["symbol"], fixed or utcnow())
                if priced.get("class"):
                    _insert(db, row, s, t, OVER, now, reason=priced["cause"], priced=priced, entry_rule=ENTRY_RULE,
                            not_opened={"class": priced["class"], "cause": priced["cause"],
                                        "version": long_quote.PRICE_RULE.split()[0]},
                            seen_after_s=round((pd.Timestamp(now) - t.entry_ts).total_seconds(), 1))
                    log.info("long %s %s: recorded, not opened (%s: %s)", row["symbol"], s.kind, priced["class"],
                             priced["cause"])
                    continue
            if _insert(db, row, s, t, "open", now, entry_rule=ENTRY_RULE, priced=priced):
                opened += 1
                # owner 2026-11-25: the booked price is a reference. Read AFTER the long is booked, so the read can
                # delay the text by its timeout at most and never the booking; kept on the row and said in the text.
                # Everything about the reference is inside one guard: the long is booked, so whatever goes wrong
                # here (a malformed time from the feed, a write that fails) the entry text must still go out.
                ref, ref_line = None, ""
                try:
                    ref = entry_reference(s, t, now, bool(now_line), last_trade, row["symbol"], quote_once,
                                          priced["intended_shares"] if priced else _shares(db, row["id"], t.entry))
                    if priced:                         # the pricing record, beside the reference it did not replace
                        ref.update({name: priced[k] for k, name in PRICED_REF.items() if k in priced})
                    ref_line = reference_line(ref)
                    with db.tx() as c:
                        c.execute("UPDATE long_trades SET entry_ref=? WHERE fade_id=? AND entry_ref IS NULL",
                                  (_ref_json(ref), row["id"]))
                except Exception:  # noqa: BLE001 - a label on the record; the trade and its text stand without it
                    log.exception("entry reference of long for alert %s not recorded", row["id"])
                    ref, ref_line = None, ""           # 2026-12-08: not on the row, so the text says "not recorded"
                # 2026-12-08 (owner: a text read in ten seconds): the full card is kept for the site's report page,
                # the short one is texted. Keeping the card is inside its own guard; the text goes out either way.
                def card(row=row, s=s, t=t, extra=now_line + ref_line, priced=priced) -> str:
                    return entry_text(db, row["symbol"], s, t, extra + matrix_line(raw, now)
                                      + context_line(db, row["id"]), priced=priced)

                report_page.keep_card(db, "long", row["id"], row["symbol"], card)
                facts = ([("priced at the offer", priced["px"]), ("signal price", t.entry)] if priced else
                         [("reference price", t.entry)])
                send(brief.safe(lambda: entry_brief(db, row["symbol"], s, t, ref, priced), card,  # noqa: B023 - called here
                                f"long entry {row['symbol']}", note=fade._fell_back(db),
                                compact=lambda: brief.basic(f"Buy {row['symbol']} (paper)", [  # noqa: B023
                                    *facts, ("stop", s.stop), ("setup", NAMES.get(s.kind, s.kind)),  # noqa: B023
                                    ("a stop is", "a trigger, not a limit")], chartserver.link())))
        except Exception:  # noqa: BLE001 - one alert failing never stops the book; logged with its id
            log.exception("long candidate %s failed", row["id"])
    if opened:                                 # a long opened in this pass gets its first exit check in it, as before
        sweep(now)
    try:                                       # owner 2026-11-18: the trader's rule, tracked beside every long
        from sgt.fast import trader_rule

        trader_rule.track(db, bars, rule, now)
    except Exception:  # noqa: BLE001 - tracked beside the book; it never stops the book
        log.exception("trader's rule tracking failed")
    return opened


def context_line(db: OpsStore, fade_id: int) -> str:
    """What the news / filings / social sources said at the alert, as an extra line for the entry text ("" when
    nothing was read; owner 2026-11-19, ``sgt.fast.alert_context``). Never raises."""
    try:
        from sgt.fast import alert_context

        return alert_context.line(db, fade_id)
    except Exception:  # noqa: BLE001 - an extra line; the text itself must go out
        log.exception("context line failed")
        return ""


def matrix_line(raw: pd.DataFrame, now: datetime) -> str:
    """The trader's matrix as an extra line for a long text ("" when it cannot be read). Never raises."""
    try:
        from sgt.fast import trend_matrix

        ln = trend_matrix.line(trend_matrix.snapshot(raw, now))
        return f"\n{ln}" if ln else ""
    except Exception:  # noqa: BLE001 - an extra line; the text itself must go out
        log.exception("trader's matrix line failed")
        return ""


def _arm(db: OpsStore, row: dict, f: pd.DataFrame, now: datetime, off: bool, arm, extra: str = "") -> None:
    """Text a pending setup once, before it fills. Never lets a failure reach the book: logged."""
    try:
        if is_retired(db):                                 # owner 2026-12-25: a retired book sends no text
            return
        from sgt.fast import long_armed

        msg = long_armed.note(db, row, f, now, off)
        if msg:
            arm(msg + extra)
    except Exception:  # noqa: BLE001 - the armed text is an extra; the book's own pass must go on
        log.exception("armed text for %s failed", row["id"])


def rules_of(s: pt.Setup | None) -> str:
    """The exit specification of a setup: the base break (B1: stop, 2R target, hold) or every other kind (A2: the
    same plus the red-candle exit). One place, so the row, the exit check and ``already_over`` cannot disagree."""
    return RULES_BASE if s is not None and s.kind == "L8" else RULES


def _why_json(why: dict | None) -> str | None:
    """``long_trades.not_opened`` as stored: the version, the class and the cause in words, plus the exit that was
    determined when there is one. None for a row that is not a recorded setup."""
    if not why or why.get("class") not in CLASSES:
        return None
    out = {"version": str(why.get("version") or ENTRY_RULE.split()[0])[:40], "class": why["class"],
           "cause": str(why.get("cause") or "")[:WHY_MAX]}
    out.update({k: why[k] for k in ("exit", "exit_px", "exit_candle") if why.get(k) is not None})
    return json.dumps(out)


def _insert(db: OpsStore, row: dict, s: pt.Setup | None, t: pt.Trade | None, status: str, now: datetime,
            reason: str | None = None, not_opened: dict | None = None, priced: dict | None = None, **facts) -> bool:
    """``priced`` (owner 2026-12-09, ``price_entry``): the pricing record of a long priced from the offer. With a
    price in it the row's ``est_entry`` and weight are the priced ones and the signal price goes to ``ref_entry``;
    with a class in it (no usable offer, or an offer outside the stop / target) the row is a recorded setup and only
    the record is kept. Stop and target are the setup's own either way. None = booked at the signal price."""
    v = nav(db)
    # review 2026-11-26: a setup whose own levels are not usable prices is recorded (insufficient data) and must not
    # fail here on the way to its row: no weight and no target are computed from a level that is not a price, and
    # the level itself is stored as NULL. Any other row has usable levels and is written exactly as before.
    levels = s is not None and t is not None and _usable(t.entry) and _usable(s.stop)
    w = weight(db, s, t, v) if levels else None                 # SIZE x risk x drift, against the LONG book's value
    stop = s.stop if s is not None and _usable(s.stop) else None
    tgt = target(s, t) if levels else None
    rules = rules_of(s)
    seen, why = setup_seen(s), _why_json(not_opened)
    if why is not None:
        facts["not_opened"] = why
    at_offer = bool(priced) and levels and status == "open" and _usable(priced.get("px")) and priced.get("weight") is not None
    est = float(priced["px"]) if at_offer else (t.entry if t else None)
    if at_offer:
        w = float(priced["weight"])
    record = json.dumps(priced, default=str) if priced else None
    if priced:
        facts["priced"] = priced
    with db.tx() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO long_trades(fade_id, symbol, session, kind, status, trigger, stop, target, weight, "
            "entry_ts, est_entry, est_last, created_at, rules, setup_info, reason, not_opened, priced, ref_entry, "
            "cost_rule, feed) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (row["id"], row["symbol"], row["session"], s.kind if s else None, status, s.trigger if s else None,
             stop, tgt, w, iso(t.entry_ts.to_pydatetime()) if t else None,
             est, est, iso(now), rules, seen, reason, why, record, float(t.entry) if at_offer else None,
             priced.get("cost_rule") if at_offer else None, fade._feed_json(now, "long")))
        done, rid = cur.rowcount == 1, cur.lastrowid
    if done:       # audit 2026-11-22: the decision record (what the book did with this alert, and on what facts)
        db.decide("long", rid, row["symbol"], None, status, reason, f"{RULE_VERSION}; rules {rules}", fade_id=row["id"],
                  kind=s.kind if s else None, setup_ready=iso(s.ready.to_pydatetime()) if s else None,
                  trigger=s.trigger if s else None, stop=stop, target=tgt,
                  entry=t.entry if t else None, entry_ts=iso(t.entry_ts.to_pydatetime()) if t else None, weight=w,
                  decided_at=iso(now), posted_at=row.get("posted_at"), via=row.get("via"),
                  recovered_at=row.get("recovered_at"), setup=seen, **facts)
    return done


def setup_seen(s: pt.Setup | None) -> str | None:
    """The setup as the book saw it when it decided, for the row and its decision line (2026-11-25): what the detector
    itself recorded (for a base break: the base's high and low, the break candle, VWAP at its close) plus the base's
    width, and the feed it was read from. JSON, bounded. None when there is nothing to record."""
    info = getattr(s, "info", None) if s is not None else None
    if not isinstance(info, dict) or not info:
        return None
    out = {k: (v.isoformat() if hasattr(v, "isoformat") else round(float(v), 6) if isinstance(v, (int, float)) else str(v))
           for k, v in list(info.items())[:12]}
    lo, hi = info.get("base_low"), info.get("base_high")
    if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo > 0:
        out["base_width"] = round((hi - lo) / lo, 6)
    out["feed"] = "free feed (the live candles)"
    return json.dumps(out)[:700]


def target(s: pt.Setup, t: pt.Trade) -> float:
    return t.entry + pt.RR * (t.entry - s.stop)


STOP_SEEN_BY = "a free-feed print between candles"
# The effective version of the live paper book's stop monitoring (owner 2026-11-25, decision A: "close the live paper
# position when the valid stop condition is detected, using the documented execution estimate. Keep registered replay
# unchanged and label the effective monitoring version."). Written into ``stop_seen`` and so into the decision line
# of every exit it makes. A long closed with ``stop_seen`` NULL was seen on a closed candle (the only path before
# this version, and still the path for the target, time and red-candle exits). The settled replay and the execution
# model never read it.
STOP_LOOK_VERSION = "long-stop-look-v1 2026-11-25"
TICK_LOOKS = 10         # between-candle looks per exit check (one request each): bounded, whatever is open (MAX_OPEN)
# long id -> when it last had a between-candle look (monotonic); open longs only. Its OWN name (2026-11-25): it was
# first written as a second ``_looked``, the name of the candidate rotation's list above, and the two shared one
# dict (found on the merged code before any deploy; tests/fast/test_long_stop_tick.py).
_stop_looked: dict[int, float] = {}


def _signal_px(r: dict) -> float:
    """The signal / reference price of a long: ``ref_entry`` on a row priced from the offer (owner 2026-12-09), else
    its ``est_entry`` (every earlier row, where the two are one number). The exit RULES read this one: pricing the
    entry from the offer changes what the paper long cost, never when its rule says out."""
    ref = r.get("ref_entry")
    return float(ref) if _usable(ref) else float(r["est_entry"])


def _red_pending(f: pd.DataFrame, r: dict, entry_ts: pd.Timestamp) -> bool:
    """Has the fill candle closed red under the red-candle exit (rules A2)? Then the exit is already determined: out
    at the next candle's open. ``_exit`` books it once that candle has closed; until then nothing may pre-empt it."""
    if r.get("rules") != RULES:
        return False
    path = f[f.ts >= entry_ts]
    return bool(len(path)) and float(path.iloc[0].close) < _signal_px(r)


def _turns(ids: list[int]) -> set[int]:
    """Which open longs get a between-candle look in this exit check: the TICK_LOOKS looked at longest ago (never
    looked at first), so every open long is reached within a few checks however many are open."""
    for gone in set(_stop_looked) - set(ids):
        del _stop_looked[gone]
    return set(sorted(ids, key=lambda i: (_stop_looked.get(i, 0.0), i))[:TICK_LOOKS])


def between_candles(r: dict, f: pd.DataFrame, entry_ts: pd.Timestamp, now: datetime, stop_print,
                    session_close: pd.Timestamp) -> tuple[pt.Trade, dict] | None:
    """The existing stop of an open long, checked between candles (owner 2026-11-25: "Approve the proposed
    between-candle long-stop check for paper measurement only, with the same stop level and no changes to registered
    simulation results. Do not treat it as real stop protection.").

    The candle path sees a stop when a free-feed candle with a low at or under it has CLOSED. This looks at the free
    feed's last print as well (``stop_print(symbol)`` -> ``{"px", "at"}``; ONE request): a print made at or after the
    long was booked, at or under the long's stop, closes the live paper long now, at the lower of the stop and that
    print. Returns (the exit, what was seen) or None.

    What it is not, and what it never does:
    - not stop protection. The free feed carries about 1% of the volume and its "last trade" moves on round lots only;
      15 past stop exits showed its first print at or under the stop a median 34 s after the tape and up to 21 minutes
      (docs/findings/long_stop_detection_2026-11-25.md). A real long's stop must rest at the broker.
    - it never changes the stop level, the target, the time exit or the red-candle exit, which stay on closed candles;
    - it never touches the settled replay or the execution model (official bars, real quotes): registered figures
      are computed as before. Only the LIVE estimate's exit time and price can differ.
    - it never pre-empts an exit that is already determined: a fill candle that closed red under rules A2 leaves at
      the next open (``_red_pending``), and a hold window that has ended belongs to the time exit;
    - it never acts on bad data: a failed or malformed read, a print with no time or no zone, a print older than the
      booking or later than this look: each is "no decision", and the candle path runs as before. No staleness rule
      is needed: a print is used only if it was made after the booking, however long ago that was. The comparison is
      the live book's own (``price <= stop`` as ``_exit`` writes it: the registered arithmetic, binary-v0; the live
      checks follow their record's version)."""
    if stop_print is None:
        return None
    try:
        booked = pd.Timestamp(r["created_at"])
        stop, entry = float(r["stop"]), float(r["est_entry"])
        if booked.tzinfo is None or not (stop > 0 and entry > 0 and math.isfinite(stop) and math.isfinite(entry)):
            return None
        at_now = pd.Timestamp(now)
        if not at_now < min(entry_ts + pt.HOLD, session_close) or _red_pending(f, r, entry_ts):
            return None
        got = stop_print(r["symbol"])
        px = got.get("px") if isinstance(got, dict) else None
        if not isinstance(px, (int, float)) or isinstance(px, bool) or not math.isfinite(px) or not px > 0:
            return None
        try:
            printed = pd.Timestamp(str(got.get("at")))
        except (ValueError, TypeError):      # external data: a time that cannot be read is no print
            return None
        if pd.isna(printed) or printed.tzinfo is None or printed < booked or printed > at_now or not float(px) <= stop:
            return None
        out = min(stop, float(px))
        last_candle = iso(pd.Timestamp(f.ts.iloc[-1]).to_pydatetime()) if len(f) else None
        return (pt.Trade(r["kind"], "long", entry_ts, entry, printed, out, "stop", out / entry - 1),
                {"version": STOP_LOOK_VERSION, "by": STOP_SEEN_BY, "print_px": float(px), "print_at": iso(printed.to_pydatetime()),
                 "looked_at": iso(at_now.to_pydatetime()), "last_closed_candle": last_candle, "stop": stop,
                 "feed": live_feed.stamp(None, live_feed.LONG_STOP,
                                         print_exchange=got.get("x") if isinstance(got.get("x"), str) else None)})
    except Exception:  # noqa: BLE001 - an extra look; whatever goes wrong, the candle path decides as before
        log.exception("between-candle stop look of long %s failed", r.get("id"))
        return None


def _advance(db: OpsStore, bars: LiveBars, send, now: datetime, stop_print=None) -> None:
    """Close open longs when the simulator's exit is final on closed bars: a stop or target, or a time exit once the
    whole hold window (or the session) has closed. Between candles the existing stop is also looked for on the free
    feed's last print (``between_candles``; ``stop_print`` None = closed candles only, as before 2026-11-25), for at
    most TICK_LOOKS open longs a check, those looked at longest ago first.

    The list of open longs is a read (2026-11-24): under ``tx()`` this exit check queued for the write lock before it
    looked at anything (0.43 s on 11-24 behind another block that was only reading)."""
    with db.read() as c:
        rows = [dict(r) for r in c.execute("SELECT t.*, f.posted_at, f.status AS fstatus FROM long_trades t JOIN "
                                           "fade_trades f ON f.id=t.fade_id WHERE t.status='open' ORDER BY t.id")]
    turns = _turns([r["id"] for r in rows]) if stop_print is not None else set()
    for r in rows:
        try:
            f = rth(bars(r["symbol"], now), now)
            if f.empty:
                continue
            entry_ts = pd.Timestamp(r["entry_ts"])
            t = _exit(f, r, entry_ts)
            close = pd.Timestamp(default_close(r["session"]))
            final = t is not None and (t.reason != "time" or pd.Timestamp(now) >= min(entry_ts + pt.HOLD, close))
            seen = None
            if not final and stop_print is not None and r["id"] in turns:
                _stop_looked[r["id"]] = monotonic()   # closed candles have no final exit yet: the stop, between candles
                hit = between_candles(r, f, entry_ts, now, stop_print, close)
                if hit is not None:
                    (t, seen), final = hit, True
            if t is None:
                continue
            if not final:
                _set(db, r["id"], "open", est_last=float(f.close.iloc[-1]))
                continue
            cols = {"status": "est_closed", "est_exit": t.exit, "est_exit_at": iso(t.exit_ts.to_pydatetime()),
                    "est_last": t.exit, "reason": t.reason}
            if seen is not None:
                cols["stop_seen"] = json.dumps(seen)
            if _set(db, r["id"], "open", **cols):
                send(brief.safe(lambda: exit_brief(db, r, t, seen), lambda: exit_text(db, r, t, seen),  # noqa: B023
                                f"long exit {r['symbol']}", note=fade._fell_back(db),
                                compact=lambda: brief.basic(f"{r['symbol']} long closed (paper estimate)", [  # noqa: B023
                                    ("reason", t.reason), ("reference", t.entry), ("exit estimate", t.exit),
                                    ("before costs", f"{t.gross:+.1%}")], chartserver.link())))
        except Exception:  # noqa: BLE001 - one trade failing never stops the book; logged with its id
            log.exception("long trade %s failed", r["id"])


def _exit(f: pd.DataFrame, r: dict, entry_ts: pd.Timestamp) -> pt.Trade | None:
    """Exit of an open long on closed bars: stop first, then the 2R target (on the fill bar too: 2026-11-11), else a
    time exit at the last bar within HOLD (final only once the window has closed)."""
    entry, stop, tgt = float(r["est_entry"]), float(r["stop"]), float(r["target"])
    signal = _signal_px(r)                  # the red-candle rule compares with the signal price, as it always has
    stop_entry = r["trigger"] is not None
    path = f[(f.ts >= entry_ts) & (f.ts < entry_ts + pt.HOLD)]
    for k, b in enumerate(path.itertuples()):
        first = k == 0
        if b.low <= stop:
            px = stop if first and stop_entry else min(stop, b.open)
            return pt.Trade(r["kind"], "long", entry_ts, entry, b.ts, px, "stop", px / entry - 1)
        if b.high >= tgt:                    # fill bar reaching the target: filled there (patterns module doc)
            px = tgt if first else max(tgt, b.open)
            return pt.Trade(r["kind"], "long", entry_ts, entry, b.ts, px, "target", px / entry - 1)
        if first and r.get("rules") == RULES and b.close < signal:  # red fill candle (prereg_long_risk E): next open
            nxt = f[f.ts > b.ts]
            if nxt.empty:
                return None                  # the next bar has not closed yet (last entry 15:45: one always follows)
            px = float(nxt.iloc[0].open)
            return pt.Trade(r["kind"], "long", entry_ts, entry, nxt.iloc[0].ts, px, "red", px / entry - 1)
    if path.empty:
        return None
    last = path.iloc[-1]
    return pt.Trade(r["kind"], "long", entry_ts, entry, last.ts, float(last.close), "time", float(last.close) / entry - 1)


MISSING = "missing candle; later data available"       # owner 2026-11-27: the label, never "confirmed quiet"


def coverage(f: pd.DataFrame, session: str, entry_ts: pd.Timestamp, now: datetime) -> dict:
    """What the book HOLDS of the closed session minutes from the entry's candle up to ``now`` (owner 2026-11-26,
    corrected 2026-11-27). Each such minute is one of:

    - held: a closed candle is in ``f`` (the exit check reads it);
    - missing: no candle, and a LATER candle is held (``MISSING``). The later candle does NOT show that nothing
      traded in the missing minute, on the free feed or on the tape: no completeness guarantee of the feed is
      verified here;
    - unknown: no candle and none after it (nothing traded there, or not delivered yet).

    Neither of the last two establishes that the stop or the target was untouched (``unobserved``). Returns
    ``{"held": n, "missing": [minute starts], "unknown": [minute starts]}``. A fill seen when its own candle closes
    has one closed minute, its candle: nothing is missing or unknown, and no request is made here in any case (it
    reads the frame the book already holds). Minutes at or after the session's close are not session minutes. A
    session whose close cannot be read counts every closed minute (fail towards "unknown")."""
    at, first = pd.Timestamp(now), pd.Timestamp(entry_ts)
    try:
        end = min(at, pd.Timestamp(default_close(session)))
    except Exception:  # noqa: BLE001 - no calendar: every closed minute up to now is asked about
        log.exception("coverage: no session close for %s", session)
        end = at
    have = set(pd.to_datetime(f.ts)) if len(f) else set()
    last = max((x for x in have if x >= first), default=None)
    held, missing, unknown, m = 0, [], [], first
    while m + pt.BAR <= end:
        if m in have:
            held += 1
        elif last is not None and m < last:
            missing.append(m)
        else:
            unknown.append(m)
        m += pt.BAR
    return {"held": held, "missing": missing, "unknown": unknown}


def unobserved(seen_to: dict) -> bool:
    """Is any closed minute since the entry one the book holds no candle for (``coverage``)? Then whether the stop or
    the target was reached there is not established, and no live paper long is opened."""
    return bool(seen_to.get("missing") or seen_to.get("unknown"))


def _hm(ts) -> str:
    return pd.Timestamp(ts).tz_convert(ET).strftime("%H:%M")


def unobserved_words(seen_to: dict) -> str:
    """The minutes of ``coverage`` with no candle, in words ("" when there are none): the missing ones under their
    label, the ones with nothing after them, and what follows from both."""
    miss, unk = seen_to.get("missing") or [], seen_to.get("unknown") or []
    parts = []
    if miss:
        parts.append(f"{MISSING} ({len(miss)} min, {_hm(miss[0])}-{_hm(miss[-1] + pt.BAR)} ET)")
    if unk:
        parts.append(f"no free-feed candle from {_hm(unk[0])} ET on")
    return "; ".join(parts) + ": the stop and target there cannot be established" if parts else ""


def gap_before(seen_to: dict, over: dict) -> str:
    """For a setup whose exit was found on a held candle: the words to add when a missing candle lies BEFORE that
    candle ("" otherwise). The exit found is on the record; an earlier, different one cannot be excluded."""
    try:
        at = over.get("exit_candle")
        if not at or not any(m < pd.Timestamp(at) for m in seen_to.get("missing") or []):
            return ""
        return "; after a missing candle: an earlier exit cannot be excluded"
    except Exception:  # noqa: BLE001 - words on a record; never a reason to fail the pass
        log.exception("gap before a recorded exit not described")
        return ""


def _usable(v) -> bool:
    """Is this a price the exit check can compare (finite and above zero)? Candle values come from outside."""
    try:
        return not isinstance(v, bool) and math.isfinite(float(v)) and float(v) > 0
    except (TypeError, ValueError):
        return False


def _unknown(cause: str) -> dict:
    return {"class": NO_DATA, "exit": None, "exit_px": None, "exit_candle": None, "cause": cause[:WHY_MAX]}


def already_over(f: pd.DataFrame, row: dict, s: pt.Setup, t: pt.Trade, now: datetime) -> dict | None:
    """Should the long the book is about to open be RECORDED instead (owner 2026-11-25 and 2026-11-26, ``OVER``)?
    Decided by the setup's own specification (``rules_of``) on the closed candles the book holds. Returns None (its
    exit is still undetermined: opened as before) or what was found, with its class:

    - INVALIDATED: the stop is on a closed candle from the fill candle on (every kind), or the fill candle closed
      under the entry where the specification has the red-candle exit (out at the next candle's open; that open may
      not have printed on the feed yet, the decision has been made either way). A base break has no red-candle exit,
      so a red candle after its break is not a reason;
    - EXPIRED: the 2R target is on a closed candle from the fill candle on, or the hold window (or the session) has
      ended. (A fill older than LIVE_LAG never reaches this: ``tick`` records it as ``missed``, as before.)
    - NO_DATA: the answer cannot be given. The long's entry, stop or target is not a usable price; or a candle from
      the fill on has no usable price and nothing before it settles the question; or the check itself failed. The
      cause is in words on the row. It is recorded at once and not tried again: nothing is opened on a guess.

    The stop, target, time and red-candle tests are ``_exit`` with the finality rule of ``_advance``, on the row the
    book would have written: the same code, so "over" can never disagree with what the book would have done a moment
    later. A closed qualifying candle alone is never a reason, and a long bought at its break candle's close has no
    later candle yet, so it is never over. Reads only the candles the book already holds: no request, no clock but
    ``now``. Never raises."""
    try:
        r = {"kind": s.kind, "rules": rules_of(s), "est_entry": t.entry, "stop": s.stop, "target": target(s, t),
             "trigger": s.trigger}
        if not all(_usable(r[k]) for k in ("est_entry", "stop", "target")):
            return _unknown("the long's entry, stop or target is not a usable price")
        path = f[(f.ts >= t.entry_ts) & (f.ts < t.entry_ts + pt.HOLD)]
        bad = next((b.ts for b in path.itertuples() if not all(_usable(v) for v in (b.open, b.high, b.low, b.close))),
                   None)
        held = f if bad is None else f[f.ts < bad]       # what the candles BEFORE an unusable one already settle
        x = _exit(held, r, t.entry_ts)
        ended = pd.Timestamp(now) >= min(t.entry_ts + pt.HOLD, pd.Timestamp(default_close(row["session"])))
        if x is not None and (x.reason != "time" or (ended and bad is None)):
            return {"class": CLASS_OF[x.reason], "exit": x.reason, "exit_px": float(x.exit),
                    "exit_candle": iso(pd.Timestamp(x.exit_ts).to_pydatetime())}
        if _red_pending(held, r, t.entry_ts):
            return {"class": INVALIDATED, "exit": "red", "exit_px": None, "exit_candle": None}
        if bad is not None:
            hm = pd.Timestamp(bad).tz_convert(ET).strftime("%H:%M")
            return _unknown(f"the free-feed candle of {hm} ET has no usable price, so its stop and target cannot be checked")
        return None
    except Exception as exc:  # noqa: BLE001 - an unknown case is recorded with its reason, never opened on a guess
        log.exception("exit check of the long for alert %s failed before opening", row.get("id"))
        return _unknown(f"the exit check could not be computed ({type(exc).__name__})")


OVER_WHY = {"stop": "its stop", "target": "its target", "time": "its time exit", "red": "its red-candle exit"}
OVER_SHORT = {"stop": "stop already reached", "target": "target already reached", "time": "hold window ended",
              "red": "fill candle closed under the entry"}


def over_reason(over: dict) -> str:
    """The row's reason, in words: which exit was already determined, and where (free-feed candles); for an unknown
    case, why it could not be told."""
    if over.get("class") == NO_DATA:
        return f"it could not be checked when the book saw the fill: {over.get('cause') or 'no reason recorded'}"
    what = OVER_WHY.get(over.get("exit"), "its exit")
    px, at = over.get("exit_px"), over.get("exit_candle")
    if px is None or at is None:
        return f"{what} was already determined when the book saw the fill (out at the next candle's open)"
    hm = pd.Timestamp(at).tz_convert(ET).strftime("%H:%M")
    return f"{what} was already on a closed free-feed candle when the book saw the fill (${px:,.2f}, {hm} ET candle)"


def not_opened(v) -> dict:
    """``long_trades.not_opened`` read back ({} when absent or unreadable; a class outside CLASSES is not one)."""
    try:
        d = json.loads(v) if isinstance(v, str) and v else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) and d.get("class") in CLASSES else {}


def default_close(session: str) -> datetime:
    from sgt.intraday.calendar import default_calendar
    return default_calendar().bounds(date.fromisoformat(session)).rth_close


def _set(db: OpsStore, rid: int, expect: str, **cols) -> bool:
    keys = ", ".join(f"{k}=?" for k in cols)
    with db.tx() as c:
        done = c.execute(f"UPDATE long_trades SET {keys} WHERE id=? AND status=?",  # noqa: S608 - fixed column names
                         (*cols.values(), rid, expect)).rowcount == 1
    if done and ("status" in cols or "reason" in cols):          # a price mark alone (est_last) is not a decision
        db.decide("long", rid, None, expect, cols.get("status", expect), cols.get("reason"), RULE_VERSION,
                  **{k: v for k, v in cols.items() if k not in ("status", "reason")})
    return done


def nav(db: OpsStore, through: date | None = None) -> float:
    """Official long book value: each settled long's official net (settle) at its own weight; ``through`` = only
    sessions up to that date (the value before a later day's trades, as fade.nav)."""
    with db.tx() as c:
        rows = c.execute("SELECT weight, net FROM long_trades WHERE status='settled' AND net IS NOT NULL"
                         + (" AND session<=?" if through else "") + " ORDER BY id",
                         ((through.isoformat(),) if through else ())).fetchall()
    v = fade.NAV0
    for r in rows:
        v *= 1 + r["weight"] * r["net"]
    return v


STALE_DAYS = 3                                     # a closed long with no official SIP bars after this is void
SIP_DELAY = pd.Timedelta(minutes=20)               # free-plan SIP bars are 15 minutes late: score after close + this
SipBars = Callable[[str, str], pd.DataFrame]       # (symbol, session) -> that session's SIP RTH 1-minute bars (UTC ts)
Cost = Callable[[str, datetime, float], float]     # round-trip cost fraction at (symbol, entry time, entry price)
NO_FILL = "live order did not fill on SIP bars"


def settle(db: OpsStore, bars: SipBars, cost_fn: Cost, now: datetime | None = None) -> list[str]:
    """Official result of each closed live long (owner 2026-11-11, "real long scoring"): the live trade's OWN order
    replayed on the session's SIP bars by the tested simulator - from the live fill bar, with the live buy-stop trigger
    and stop; the 2R target from the SIP fill, as the rule sets it. The fade's method (official = SIP prices at the
    live entry). Before 2026-11-11 the official result was the shadow's SIP RE-DETECTION of the setup, which can be a
    different trade (KULR 11-10 lost live at the IEX trigger 2.155; the shadow's SIP trigger 2.115 won +1.63%); rows
    settled that way (no official entry stored) are re-scored once. The shadow stays as the rule's own measurement.
    Never left hanging (review F-1): no SIP bars within STALE_DAYS = void. A texted long whose order does not fill
    on SIP is NOT void (owner 2026-11-18: a trade that was texted happened): it stays ``est_closed`` with reason
    NO_FILL and ``sgt.fast.text_order.run`` (next in the nightly job) books the order a real account would have sent
    at the text."""
    now = now or utcnow()
    today = now.astimezone(ET).date().isoformat()
    with db.tx() as c:                    # final pass F-1: a long still open from an earlier session (listener down
        c.execute("UPDATE long_trades SET status='est_closed', reason='closed by settle (listener missed the exit)' "
                  "WHERE status='open' AND session<?", (today,))      # across the close) gets its official result
        rows = [dict(r) for r in c.execute(
            "SELECT id, symbol, session, kind, status, trigger, stop, entry_ts, net, rules, reason, not_opened FROM long_trades WHERE "
            "status='est_closed' OR (status='settled' AND entry IS NULL) OR (status IN "
            f"({','.join('?' * len(WATCHED))}) AND settled_at IS NULL) ORDER BY id", WATCHED)]  # noqa: S608 - fixed
    out = []
    stale = (now.astimezone(ET).date() - timedelta(days=STALE_DAYS)).isoformat()
    for r in rows:
        if pd.Timestamp(now) < pd.Timestamp(default_close(r["session"])) + SIP_DELAY:
            continue                                   # the session's SIP bars are not complete yet
        try:
            line = _score(db, r, bars, cost_fn, now, stale)
        except Exception:  # noqa: BLE001 - one trade failing never blocks the others; logged, retried next run
            log.exception("long %s official result failed", r["id"])
            continue
        if line:
            out.append(line)
    return out


def _parallel(db: OpsStore, rid: int, v: dict) -> None:
    """Store the price-decimal-v1 figure of a long the settle has just booked (owner 2026-11-25, option A): its own
    columns, written once, after the registered result and in a statement that touches nothing else. Read only by
    the nightly arithmetic line. A failure here is logged and changes nothing about the settled trade."""
    cols = {k: v[k] for k in calc_v1.LONG_COLS if v.get(k) is not None}
    if not cols:
        return
    try:
        with db.tx() as c:
            c.execute(f"UPDATE long_trades SET {', '.join(k + '=?' for k in cols)} WHERE id=? AND status='settled' "  # noqa: S608
                      "AND calc_v1 IS NULL", (*cols.values(), rid))
    except Exception:  # noqa: BLE001 - a parallel figure only
        log.exception("price-decimal-v1 figure of long %s not stored", rid)


def _score(db: OpsStore, r: dict, bars: SipBars, cost_fn: Cost, now: datetime, stale: str) -> str | None:
    """One long's official result (see settle). None = nothing changed (bars not there yet)."""
    f = bars(r["symbol"], r["session"])
    seen = r["status"] in WATCHED                      # a watched long: scored for the record, never becomes a trade
    if f is None or not len(f):
        if r["session"] <= stale and _set(db, r["id"], r["status"], reason="no official SIP bars",
                                          **({"settled_at": iso(now)} if seen else {"status": "void"})):
            return f"{r['symbol']} {r['kind']} void"
        return None                                    # review F-1 (shadow): an outage day is retried, never final
    if seen and not _usable(r["stop"]):               # recorded with no usable stop (insufficient data): there is no
        #                                                order to replay. Said once, never retried, never a number
        return (f"{r['symbol']} {r['kind']} not opened (insufficient data when seen): not replayed, its stop is not on "
                "record" if _set(db, r["id"], r["status"], settled_at=iso(now)) else None)
    trigger = None if r["trigger"] is None else float(r["trigger"])
    s = pt.Setup(r["kind"], "long", pd.Timestamp(r["entry_ts"]), trigger, float(r["stop"]))
    t = pt.simulate(f, s, latest=long_shadow._latest(r["session"]), red_exit=r.get("rules") == RULES)
    if t is None:
        if seen:
            return f"{r['symbol']} {r['kind']} void" if _set(db, r["id"], r["status"], reason=NO_FILL, settled_at=iso(now)) else None
        # 2026-11-18 (owner: "you can't cut trades that already happened"): not void; sgt.fast.text_order books it
        if str(r.get("reason") or "").startswith(NO_FILL) and r["status"] == "est_closed":
            return None                                # already waiting for it
        waits = f"{NO_FILL}; live exit {r.get('reason') or 'unknown'}"       # the live exit is kept: text_order reads it
        return (f"{r['symbol']} {r['kind']} not filled on the full tape: scored as bought at the text"
                if _set(db, r["id"], r["status"], status="est_closed", reason=waits) else None)
    rt = float(cost_fn(r["symbol"], t.entry_ts.to_pydatetime(), t.entry))
    net = t.gross - rt
    if not _set(db, r["id"], r["status"], status=r["status"] if seen else "settled", entry=t.entry,
                fill_ts=iso(t.entry_ts.to_pydatetime()), exit=t.exit, exit_ts=iso(t.exit_ts.to_pydatetime()),
                exit_reason=t.reason, gross=t.gross, cost_rt=rt, net=net, settled_at=iso(now),
                **({} if seen else {"calc": calc_v1.PRIMARY})):
        return None
    if not seen and r["status"] != "settled":        # a fresh settle only (review 2026-11-25): the one-time re-score
        #                                                  of a row settled long ago must not give that old trade a v1
        #                                                  figure: nothing settled before the parallel figure is restated
        _parallel(db, r["id"], calc_v1.long(f, s, t, rt, latest=long_shadow._latest(r["session"]),
                                            red_exit=r.get("rules") == RULES))
    if r["status"] == COSTLY:
        return f"{r['symbol']} {r['kind']} not bought (cost above {COST_CAP:.0%}): would have made {net:+.2%}"
    if r["status"] == SHORT_OPEN:
        return f"{r['symbol']} {r['kind']} not bought (our short was open): would have made {net:+.2%}"
    if r["status"] == OVER:
        return (f"{r['symbol']} {r['kind']} not opened ({not_opened(r.get('not_opened')).get('class', 'recorded only')} "
                f"when seen): its order replayed on official candles {net:+.2%} (hypothetical; no position existed)")
    if seen:
        return f"{r['symbol']} {r['kind']} seen, not traded: would have made {net:+.2%}"
    was = f" (re-scored, was {float(r['net']):+.2%})" if r["status"] == "settled" and r["net"] is not None else ""
    return f"{r['symbol']} {r['kind']} {net:+.2%}{was}"


def _usd(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}${abs(x):,.0f}"


def entry_text(db: OpsStore, symbol: str, s: pt.Setup, t: pt.Trade, extra: str = "", priced: dict | None = None) -> str:
    """The LONG IN card, laid out like the fade's entry card (owner 2026-11-20: "why are the texts different"): the
    trade in plain words, its tested record, the setup, the money and the levels, the live record, then ``extra``
    (the caller's trend-check and at-the-alert lines, each starting with a newline) and the chart link last.
    ``priced`` (owner 2026-12-09): the pricing record of a long priced from the offer; the card then shows that
    price, the size it priced and the distances from it, with the signal price named apart."""
    v = nav(db)
    at = float(priced["px"]) if priced else t.entry                    # the price the paper long is booked at
    usd = (float(priced["weight"]) if priced else weight(db, s, t, v)) * v      # the size actually booked (_insert)
    sized = " (sized to the stop)" if risk_weight(at, s.stop) < 1 else ""
    full = full_weight(db, s, t, v, entry=at) * v
    paper = f"(paper, test size; full size ${full:,.0f})" if full - usd > 0.5 and not (priced or {}).get("partial") else "(paper)"
    risk = (at - s.stop) / at
    reward = (target(s, t) - at) / at
    out = min(t.entry_ts + pt.HOLD, pd.Timestamp(default_close(t.entry_ts.tz_convert(ET).date().isoformat())))
    name, win = NAMES.get(s.kind, s.kind), TESTED_WIN.get(s.kind)
    cost = est_costs.cost("long", symbol, t.entry_ts.to_pydatetime(), at, (priced or {}).get("cost_rule")) or 0.0
    said = (f"💬 Paper buy priced at the offer ${at:.2f} ({priced['size']:,.0f} shares shown on one exchange, quote "
            f"{priced['age_s']:.0f} s old; not a fill): ${usd:,.0f} of {symbol}"
            + (f", {priced['priced_shares']:,.0f} of the {priced['intended_shares']:,.0f} shares the size rule wanted "
               "(the rest is not priced)" if priced.get("partial") else "")
            + f". Signal price ${t.entry:.2f}; we make money if it rises" if priced else
            f"💬 Paper buy reference ${t.entry:.2f}: ${usd:,.0f} of {symbol}; we make money if it rises")
    lines = [f"[SGT] ✅ {bold('LONG IN')} · {bold(f'BUY {symbol}')} @ {bold(f'${at:.2f}')}",
             said,
             "🎲 " + (f"Past win rate {bold(f'{win:.0%}')} · " if win is not None else "") + f"{name}: "
             + italic(f"avg {long_shadow.TESTED.get(s.kind, 0):+.1%}/trade over {TESTED_N.get(s.kind, 0):,} past trades")
             + " (live paper test)",
             "    " + italic("Past figures: a replay of past alerts on candles, no real fills. Averages, not a forecast "
                             "for this trade."),
             f"💵 ${usd:,.0f} {paper}{sized}",
             f"🛑 stop ${s.stop:.2f} ({-risk:.1%}; a trigger, not a cap) ≈ {_usd(-usd * (risk + cost))} · "
             f"🎯 target ${target(s, t):.2f} "
             f"(+{reward:.1%}) · ⏰ out {out.tz_convert(ET):%H:%M} ET"]
    with db.tx() as c:
        n, m = c.execute("SELECT COUNT(*), AVG(net) FROM long_trades WHERE status='settled'").fetchone()
    if n and m is not None:
        lines.append(f"📈 Live paper record: {n} trades, avg {m:+.1%}" + (" " + italic(live_note(m, "long"))
                                                                           if n < PROOF_N else ""))
    chart = news.chart_url(symbol)
    return "\n".join(lines) + extra + (f"\n🔗 {chart}" if chart else "")


def entry_brief(db: OpsStore, symbol: str, s: pt.Setup, t: pt.Trade, ref: dict | None,
                priced: dict | None = None) -> str:
    """The long's entry as it is TEXTED since 2026-12-08 (``sgt.fast.brief``); the same size, levels and exit time as
    ``entry_text``, which stays the stored card. ``priced``: as there."""
    v = nav(db)
    at = float(priced["px"]) if priced else t.entry
    usd = (float(priced["weight"]) if priced else weight(db, s, t, v)) * v
    out = min(t.entry_ts + pt.HOLD, pd.Timestamp(default_close(t.entry_ts.tz_convert(ET).date().isoformat())))
    return brief.long_entry(symbol, NAMES.get(s.kind, s.kind), at, usd, s.stop, target(s, t), out.to_pydatetime(),
                            test_size=full_weight(db, s, t, v, entry=at) * v - usd > 0.5 and not (priced or {}).get("partial"),
                            warnings=brief.long_warnings(ref, priced), link=chartserver.link(),
                            basis=str((ref or {}).get("basis") or ""), priced=priced, signal=t.entry)


# Owner 2026-12-09: "Label replay headline dollars separately from offer-priced live estimates." The last line of the
# exit text of a long priced from the offer: tonight's figure is not this estimate made final, it is another record.
OFFER_FINAL = ("This estimate is priced at the offer. Tonight's settled figure is the rule replay from the signal "
               "price, a separate record.")


def exit_brief(db: OpsStore, r: dict, t: pt.Trade, seen: dict | None = None, late: dict | None = None) -> str:
    """The long's exit as it is TEXTED since 2026-12-08: the same result as ``exit_text`` (same cost, weight and book
    value). ``late``: booked afterwards by the official-tape check (``brief.exit_text``)."""
    r = dict(r)
    cost = est_costs.cost("long", r["symbol"], r.get("entry_ts"), t.entry, r.get("cost_rule")) or 0.0
    net = t.gross - cost
    usd = (r["weight"] or fade.WEIGHT) * nav(db) * net
    session = r.get("session")
    n_day, day_usd = _day(db, session) if session else (0, 0.0)
    # ``seen`` (a stop seen on a print between candles) stays on the row and on the site; the text words every stop
    # the same way: a trigger, an estimate, not a fill.
    return brief.exit_text(
        "long", r["symbol"], usd=usd, pct=net, cost=cost, entry=t.entry, exit_px=t.exit, why=t.reason,
        stop=float(r["stop"]) if r.get("stop") else None, target=float(r["target"]) if r.get("target") else None,
        observed=None, source="our live feed's candles", late=late,
        day=brief.day_words("longs", n_day, day_usd) if n_day else "", link=chartserver.link(),
        final=OFFER_FINAL if r.get("ref_entry") is not None else None,
        blind_min=feed_health.blind_minutes(r.get("unmonitored")))


def seen_text(db: OpsStore, symbol: str, s: pt.Setup, t: pt.Trade) -> str:
    """The one text of a watched long while the book is measure-only: what it would have done, plainly not a trade."""
    risk = (t.entry - s.stop) / t.entry
    out = min(t.entry_ts + pt.HOLD, pd.Timestamp(default_close(t.entry_ts.tz_convert(ET).date().isoformat())))
    return (f"[SGT] 👀 LONG SEEN, not traded: {symbol} @ ${t.entry:.2f}\n"
            f"Setup: {NAMES.get(s.kind, s.kind)} · stop ${s.stop:.2f} ({-risk:.1%}) · target ${target(s, t):.2f} "
            f"(+{pt.RR * risk:.1%}) · would be out by {out.tz_convert(ET):%H:%M} ET\n"
            f"Measure-only (your choice): no position, not in the totals. What it would have made is on the site "
            f"tonight.\nTested on past alerts: {long_shadow.TESTED.get(s.kind, 0):+.1%}/trade over "
            f"{TESTED_N.get(s.kind, 0):,} trades")


EXIT_WHY = {"stop": "🛑 stop triggered", "target": "🎯 target hit", "time": "⏰ time exit",   # 2026-11-25: never "capped"
            "red": "🔻 fill candle closed red, out at the next open"}


def _day(db: OpsStore, session: str) -> tuple[int, float]:
    """(longs closed today, their estimated dollars after estimated costs): the LONG OUT card's day line."""
    with db.tx() as c:
        rows = c.execute("SELECT symbol, entry_ts, est_entry, est_exit, net, weight, cost_rule FROM long_trades WHERE "
                         "session=? AND status IN ('est_closed','settled')", (session,)).fetchall()
    v, n, usd = nav(db), 0, 0.0
    for r in rows:
        g = r["net"] if r["net"] is not None else est_costs.net("long", r["symbol"], r["entry_ts"], r["est_entry"],
                                                                r["est_exit"], r["cost_rule"])
        if g is not None:
            n, usd = n + 1, usd + (r["weight"] or fade.WEIGHT) * v * g
    return n, usd


def exit_text(db: OpsStore, r: dict, t: pt.Trade, seen: dict | None = None, late: bool = False) -> str:
    """The LONG OUT card, laid out like FADE OUT (owner 2026-11-20): result first, the two prices and why it closed,
    what the price did, the day so far, the links. Quoted after the estimated round-trip spread (2026-11-16).
    ``late`` (owner 2026-12-07): the exit was booked afterwards by the official-tape check; its price is the rule's
    assumption (the stop, or that minute's open when it opened under the stop) and is not worded as a sale."""
    at_offer = dict(r).get("ref_entry") is not None      # priced from the offer (long-offer-entry-v1): said as such
    paid = est_costs.entry_paid(dict(r).get("cost_rule"))
    cost = est_costs.cost("long", r["symbol"], dict(r).get("entry_ts"), t.entry, dict(r).get("cost_rule")) or 0.0
    net = t.gross - cost
    usd = (r["weight"] or fade.WEIGHT) * nav(db) * net               # final pass F-2: the long book's own value
    mark = "🛑" if t.reason == "stop" else ("🟢" if net > 0 else "🔴")
    sym, both = r["symbol"], f"{_usd(usd)} ({net:+.1%})"
    lines = [f"[SGT] {mark} {bold('LONG OUT')} · {bold(sym)} · {'made' if net > 0 else 'lost'} {bold(both)}"]
    bought = "Paper buy priced at the offer" if at_offer else "Paper buy reference"
    if late:
        level = dict(r).get("stop")
        how = "that minute's open, under the stop" if level and t.exit < float(level) - 1e-9 else "the stop level"
        lines.append(f"{bought} ${t.entry:.2f} → reconstructed exit by rule at ${t.exit:.2f} ({how}), not an "
                     f"observed fill · {EXIT_WHY.get(t.reason, t.reason)}")
    else:
        lines.append(f"{bought} ${t.entry:.2f} → estimated sale ${t.exit:.2f} · "
                     f"{EXIT_WHY.get(t.reason, t.reason)}")
    move = t.exit / t.entry - 1
    lines.append("💡 Why: " + (f"price rose {move:.1%} while we were long" if move > 0 else
                              f"price fell {abs(move):.1%} while we were long" if move < 0 else "price did not move"))
    if t.reason == "stop" and dict(r).get("stop"):     # owner 2026-11-25: the stop's loss in its parts, never "capped"
        lines += stop_lines("long", t.entry, float(r["stop"]), t.exit, cost, late=late)
    if seen:                                           # 2026-11-25: how this stop was seen, and what that is not
        at = pd.Timestamp(seen["print_at"]).tz_convert(ET)
        lines.append(italic(f"Seen on a free-feed print of ${seen['print_px']:.2f} at {at:%H:%M:%S} ET, before its candle "
                            f"closed. A paper measurement on a thin feed, not stop protection."))
    session = dict(r).get("session")
    n_day, day_usd = _day(db, session) if session else (0, 0.0)
    if n_day:
        lines.append(f"📅 Today: {n_day} long{'s' if n_day != 1 else ''}, {bold(_usd(day_usd))}")
    chart = news.chart_url(sym)
    if chart:
        lines.append(f"📈 {chart}")
    page = chartserver.link()
    if page:
        lines.append(f"🖼 All trades: {page}")
    lines.append(italic(
        f"Paper, live estimate: the entry spread is in the offer price; about {cost:.1%} is taken off for the sale "
        "(modeled spread). The settled figure tonight is the rule replay from the signal price, a separate record."
        if paid and cost > 0 else
        f"Paper, estimate after about {cost:.1%} costs (spread); official numbers in the midnight summary."
        if cost > 0 else "Paper, estimate before costs; official numbers in the midnight summary."))
    return "\n".join(lines)


def today_line(db: OpsStore, session: str) -> str | None:
    """Digest TODAY line for the long book (estimates until settled)."""
    with db.tx() as c:
        rows = c.execute("SELECT symbol, kind, status, entry_ts, est_entry, est_exit, net, weight, cost_rule, ref_entry "
                         "FROM long_trades WHERE session=? AND status IN ('open','est_closed','settled','void') ORDER BY id",
                         (session,)).fetchall()
    # review F-2: a void long has no official result: say so instead of showing its estimate
    if not rows:
        return None
    bits = []
    for r in rows:
        g = r["net"] if r["net"] is not None else est_costs.net("long", r["symbol"], r["entry_ts"], r["est_entry"],
                                                                r["est_exit"], r["cost_rule"])   # estimate: after est. costs
        state = "void" if r["status"] == "void" else ("open" if g is None else f"{g:+.1%}")
        if r["ref_entry"] is not None and r["status"] != "void" and g is not None:
            # owner 2026-12-09: the replay's dollars and the offer-priced live estimate are two records, named apart
            live = est_costs.net("long", r["symbol"], r["entry_ts"], r["est_entry"], r["est_exit"], r["cost_rule"])
            state += (" (rule replay from the signal price" + ("" if live is None else
                      f"; live estimate priced at the offer {live:+.1%}") + ")" if r["net"] is not None else
                      " (live estimate priced at the offer)")
        bits.append(f"{r['symbol']} {NAMES.get(r['kind'], r['kind'])} {state}")
    return f"longs (paper) {len(rows)} trades: " + ", ".join(bits)


def seen_line(db: OpsStore, session: str) -> str | None:
    """Digest line for the longs WATCHED that day while the book was measure-only (never part of a total)."""
    with db.tx() as c:
        rows = c.execute("SELECT symbol, kind, net FROM long_trades WHERE session=? AND status=? ORDER BY id",
                         (session, SEEN)).fetchall()
    if not rows:
        return None
    bits = [f"{r['symbol']} {NAMES.get(r['kind'], r['kind'])}" + ("" if r["net"] is None else f" {r['net']:+.1%}")
            for r in rows]
    return f"longs seen, not traded ({len(rows)}; not in the total): " + ", ".join(bits)


def costly_line(db: OpsStore, session: str) -> str | None:
    """Digest line for the day's longs NOT bought because their cost was above the cap (never part of a total)."""
    with db.tx() as c:
        rows = c.execute("SELECT symbol, kind, net FROM long_trades WHERE session=? AND status=? ORDER BY id",
                         (session, COSTLY)).fetchall()
    if not rows:
        return None
    bits = [f"{r['symbol']} {NAMES.get(r['kind'], r['kind'])}" + ("" if r["net"] is None else f" {r['net']:+.1%}")
            for r in rows]
    return f"longs not bought, cost above {COST_CAP:.0%} ({len(rows)}; not in the total): " + ", ".join(bits)


def cost_check_line(db: OpsStore) -> str | None:
    """The cost cap against its own test, every night: how many longs it has kept the book out of, what they would
    have made on the official tape, the tested figure, and the fixed count at which the owner rereads it. It never
    changes the rule."""
    with db.tx() as c:
        n, m, since = c.execute("SELECT COUNT(*), AVG(net), MIN(session) FROM long_trades WHERE status=? AND net IS NOT "
                                "NULL", (COSTLY,)).fetchone()
    if not n:
        return None
    return (f"long cost check (longs not bought, since {since[5:]}, in no total): {n} at {m:+.1%} "
            f"(tested {COST_TESTED:+.1%}; reread at {COST_REREAD})")


def short_open_line(db: OpsStore, session: str) -> str | None:
    """Digest line for the day's longs NOT bought because our own short on the stock was open (never in a total)."""
    with db.tx() as c:
        rows = c.execute("SELECT symbol, kind, net FROM long_trades WHERE session=? AND status=? ORDER BY id",
                         (session, SHORT_OPEN)).fetchall()
    if not rows:
        return None
    bits = [f"{r['symbol']} {NAMES.get(r['kind'], r['kind'])}" + ("" if r["net"] is None else f" {r['net']:+.1%}")
            for r in rows]
    return f"longs not bought, our short was open ({len(rows)}; not in the total): " + ", ".join(bits)


def short_check_line(db: OpsStore) -> str | None:
    """The short-open rule against its own test, every night (as cost_check_line). It never changes the rule."""
    with db.tx() as c:
        n, m, since = c.execute("SELECT COUNT(*), AVG(net), MIN(session) FROM long_trades WHERE status=? AND net IS NOT "
                                "NULL", (SHORT_OPEN,)).fetchone()
    if not n:
        return None
    return (f"long short-open check (longs not bought, since {since[5:]}, in no total): {n} at {m:+.1%} "
            f"(tested {SHORT_TESTED:+.1%}; reread at {SHORT_REREAD})")


def _why_short(status: str, why: dict) -> str:
    return OVER_SHORT.get(why.get("exit"), str(why.get("cause") or "no reason recorded")) if status == OVER else str(
        why.get("cause") or "no reason recorded")


def over_line(db: OpsStore, session: str) -> str | None:
    """Digest line for the day's long setups recorded and NOT opened, by class (expired, invalidated, insufficient
    data; never in a total). A figure, where there is one, is the order's replay on official candles: hypothetical."""
    with db.read() as c:
        rows = [dict(r) for r in c.execute("SELECT symbol, kind, status, net, not_opened FROM long_trades WHERE session=? "
                                           "AND not_opened IS NOT NULL ORDER BY id", (session,))]
    rows = [(r, not_opened(r["not_opened"])) for r in rows]
    rows = [(r, w) for r, w in rows if w]
    if not rows:
        return None
    parts = []
    for cls in CLASSES:
        got = [f"{r['symbol']} {NAMES.get(r['kind'], r['kind'])} ({_why_short(r['status'], w)})"
               + ("" if r["net"] is None else f" {r['net']:+.1%}") for r, w in rows if w["class"] == cls]
        parts.append(f"{cls} {len(got)}" + (": " + ", ".join(got) if got else ""))
    return (f"long setups recorded, not opened ({len(rows)}; no position, not in the total; a figure is the order's "
            "replay on official candles): " + "; ".join(parts))


def over_check_line(db: OpsStore) -> str | None:
    """Every night, so the change of what the live book holds is never silent: since the rule began, how many longs
    it opened and how many it recorded instead, by class, and what the replayed ones' orders came to on official
    candles. A count beside the book; it is in no total and no review, and it never changes the rule."""
    with db.read() as c:
        rows = [dict(r) for r in c.execute("SELECT session, net, not_opened, priced_official FROM long_trades WHERE "
                                           "not_opened IS NOT NULL")]
        rows = [(r, not_opened(r["not_opened"])) for r in rows]
        rows = [(r, w) for r, w in rows if w]
        if not rows:
            return None
        since = min(r["session"] for r, _ in rows)
        opened = c.execute("SELECT COUNT(*) FROM long_trades WHERE session>=? AND status IN ('open','est_closed',"
                           "'settled','void')", (since,)).fetchone()[0]
    by = ", ".join(f"{sum(w['class'] == cls for _, w in rows)} {cls}" for cls in CLASSES)
    nets = [float(r["net"]) for r, _ in rows if r["net"] is not None]
    scored = (f"; the {len(nets)} replayed on official candles average {sum(nets) / len(nets):+.1%} (hypothetical)"
              if nets else "")
    # owner 2026-12-09 (the opportunity funnel): a setup the OFFER check did not open is counted apart from one that
    # was already over when it was found, so "expired" never hides which check recorded it. Said only once one exists.
    tag = long_quote.PRICE_RULE.split()[0]
    at_offer = [w for _, w in rows if w.get("version") == tag]
    # 2026-12-10 (BNAI 12-09): what the full market's quote showed at those bookings, once the night's pass has read
    # it (``offer_official``). A count beside the funnel: it changes no class and no sample.
    # 2026-12-10 (owner): the population first. Every long row with a pricing record is an offer-check decision,
    # opened or not; setups that never reached the check have no booking quote and are counted apart.
    with db.read() as c:
        dec = [dict(r) for r in c.execute("SELECT session, status, priced_official FROM long_trades WHERE priced IS NOT "
                                          "NULL ORDER BY id")]
        first = min((d["session"] for d in dec), default=None)
        outside = c.execute("SELECT COUNT(*) FROM long_trades WHERE session>=? AND status!='none' AND priced IS NULL",
                            (first,)).fetchone()[0] if first else 0
    official = offer_official.clause([{"opened": d["status"] in ("open", "est_closed", "settled", "void"),
                                       "official": d["priced_official"]} for d in dec], outside)
    funnel = ""
    if at_offer:
        no_quote = sum(w["class"] == UNPRICEABLE for w in at_offer)
        funnel = (f" Of the recorded, {len(at_offer)} by the offer check ({tag}): {no_quote} with no usable offer, "
                  f"{len(at_offer) - no_quote} with the offer already at or beyond the stop or the target.")
    return (f"long entry check since {since[5:]} ({ENTRY_RULE.split()[0]}): {opened} opened, {len(rows)} recorded only "
            f"({by}){scored}. The recorded ones are in no total and do not join the registered sample" + (
                f".{funnel} Each stays in this count and is replayed nightly; the registered sample is made of trades "
                f"that were opened.{official}" if funnel else (f".{official}" if official else "")))


def stop_seen_line(db: OpsStore) -> str | None:
    """One sentence for the nightly report: of the long stop exits since the between-candle look began, how many were
    seen on a print before their candle closed. A count of how the paper book saw its stops; None before any."""
    with db.read() as c:
        first = c.execute("SELECT MIN(session) FROM long_trades WHERE stop_seen IS NOT NULL").fetchone()[0]
        if first is None:
            return None
        n, k = c.execute("SELECT COUNT(*), SUM(stop_seen IS NOT NULL) FROM long_trades WHERE session>=? AND reason='stop' "
                         "AND status IN ('est_closed', 'settled')", (first,)).fetchone()
    return (f"long stops since {first[5:]} (live paper estimate, {STOP_LOOK_VERSION.split()[0]}): {k or 0} of {n} seen on a free-feed print before the "
            f"candle closed, the rest when a candle closed. A measurement on a thin feed, not stop protection")


def record_line(db: OpsStore) -> str | None:
    with db.tx() as c:
        n, m = c.execute("SELECT COUNT(*), AVG(net) FROM long_trades WHERE status='settled'").fetchone()
    if not n:
        return None
    cap = probe_usd(db)
    # 2026-11-24: "until 300 live trades prove it" read as the book's review schedule. Two different rules: the SIZE
    # stays at the test amount until the owner's proof standard is met (``proven``); the paper REVIEW of the book is
    # the registered one (exec_baseline_2026-11-21 section 6), at its own counts.
    from sgt.fast import exec_book

    size = "" if cap is None else (
        f"; test size ${cap:,.0f} a long (size rule: until {PROOF_N} settled live trades with a 95% interval above "
        f"zero; the registered paper review is separate: early look at {exec_book.EARLY['long'][0]}, review at "
        f"{exec_book.REVIEW_N['long']} trades with no exclusion flag from {exec_book.REVIEW_FROM[5:]})")
    return (f"long book (paper) {n} trades, avg {m:+.2%}/trade, book ${nav(db):,.0f}; "
            f"tested {min(_live_tested()):+.1%} to {max(_live_tested()):+.1%}{size}")


def _live_tested() -> list[float]:
    """The tested per-trade results of the setups the live book takes now."""
    return [long_shadow.TESTED[k] for k in LIVE_KINDS if k in long_shadow.TESTED] or [0.0]
