"""Trade charts (owner request 2026-11-05): every fade trade on its own 1-minute candles, TradingView style.

Builds one self-contained HTML page (TradingView Lightweight Charts, Apache-2.0, pinned from unpkg) with, per
trade: candles + volume, session VWAP, alert / entry / exit markers, entry and stop lines, result, news and the
confidence that was shown. A marker names what its price IS (a paper reference, an estimate, a replay, a level booked
by rule) and, when it has one, sits at that price; none of them is a fill (2026-12-07). Pure: callers pass trades and bars; nothing here touches the network or the database.
Untrusted text (symbols, headlines) only ever reaches the page as JSON data rendered with textContent.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from sgt.fast import est_costs, signals
from sgt.ops import revisions

ET = ZoneInfo("America/New_York")
TEMPLATE = Path(__file__).with_name("templates") / "trade_charts.html"
# The runner's chart server sends the page as is, so it needs its own document head (an Artifact publish adds one).
DOC_HEAD = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n')
STOP = 0.20
HOLD = pd.Timedelta(minutes=60)                      # the fade's hold (sgt.fast.fade_rule.HOLD)
OWNER_EXIT = "your NO"                               # sgt.fast.fade_rule.VETO_EXIT: the owner's own exit keeps its time
PAD_BEFORE, PAD_AFTER = pd.Timedelta(minutes=45), pd.Timedelta(minutes=30)
MAX_BARS = 400                                       # one RTH session is 390 bars


def official_short_exit(bars: pd.DataFrame, entry_ts, entry: float | None, cover: float | None,
                        live_reason: str = "") -> tuple[pd.Timestamp, str] | None:
    """When and why a SETTLED short's official result ended (audit 2026-11-21). The card showed the official cover
    PRICE on the candle and with the label of the live feed's exit, which can be another minute and another reason
    (FISN 2026-11-09: texted "stop" on the free feed, officially held 60 minutes; MPU 2026-11-17 the reverse). The
    official result is the research rule on these bars: the first minute from the entry whose high reaches entry x
    1.2 is the stop; otherwise the last minute of the 60 (or of the session). None = cannot be read from the bars, or
    the owner's own NO exit (its time is the live one): the caller keeps what it had."""
    if entry is None or cover is None or not entry > 0 or live_reason == OWNER_EXIT or bars is None or not len(bars):
        return None
    start = pd.Timestamp(entry_ts)
    w = bars[(bars.ts >= start) & (bars.ts < start + HOLD)]
    if w.empty:
        return None
    level = entry * (1 + STOP)
    if cover >= level - 1e-9:
        hit = w[w.high >= level - 1e-9]
        return (hit.ts.iloc[0], "stop") if len(hit) else None
    return w.ts.iloc[-1], ("60 min" if bars.ts.iloc[-1] >= start + HOLD - pd.Timedelta(minutes=1) else "close")


def et_epoch(ts) -> int:
    """UTC instant -> seconds that a UTC-only chart axis prints as Eastern wall-clock time."""
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return int(t.timestamp() + t.tz_convert(ET).utcoffset().total_seconds())


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _bar_at(times: list[int], when) -> int | None:
    """The chart time of the bar containing ``when`` (bars are labelled by their start minute)."""
    if when is None or not times:
        return None
    t = et_epoch(when) // 60 * 60
    best = None
    for x in times:
        if x <= t:
            best = x
    return best if best is not None else times[0]


def _kind(reason: str) -> str:
    """The kind of an exit label, so "stop (official tape, seen late)" and "stop" count as the same exit."""
    r = (reason or "").strip().lower()
    return "stop" if r.startswith("stop") else r


def _px4(v: float) -> str:
    """A price as the cards print it: four decimals under $5 with up to two trailing zeros dropped, else cents."""
    if v >= 5:
        return f"{v:.2f}"
    s = f"{v:.4f}"
    return s[:-2] if s.endswith("00") else s[:-1] if s.endswith("0") else s


LATE_BY = "official-tape stop check"                 # the writer of the revision record (sgt.fast.tape_check)
LATE_REASON = "stop (official tape, seen late)"      # tape_check.LATE and long_tape_check.LATE (a test pins them equal)


def late_exit(t: dict) -> dict | None:
    """The revision record of an exit the official-tape check booked afterwards, read for display: ``level`` (the
    booked price: the stop level, a rule's assumption), ``candle`` (start of the official minute that reached it; not
    a print time), ``seen`` (when our check decided it), ``last`` / ``last_at`` (our live feed's last print then).
    None when the row has no such record or it cannot be read."""
    try:
        rev = json.loads(t.get("exit_rev") or "")
        if not isinstance(rev, dict) or rev.get("by") != LATE_BY:
            return None
        was = rev.get("replaced") if isinstance(rev.get("replaced"), dict) else {}
        level = float(rev["src_px"])
        if not math.isfinite(level):
            return None
        return {"level": level, "candle": pd.Timestamp(rev["src_at"]).tz_convert(ET),
                "seen": pd.Timestamp(rev["decided_at"]).tz_convert(ET), "last": _num(was.get("est_last")),
                "last_at": (pd.Timestamp(was["est_last_print_at"]).tz_convert(ET)
                            if was.get("est_last_print_at") else None)}
    except Exception:  # noqa: BLE001 - stored JSON read for display: unreadable = no record, never a broken card
        return None


def late_exit_note(t: dict) -> str | None:
    """For a live exit that the official-tape check booked afterwards (BFRG 2026-12-02: the card showed "cover 3.64"
    at 14:11 and nothing said the book only learned of it at 14:27): what was booked is a rule's assumption, not an
    execution, when the tape reached the stop, when our check saw it, and what our own feed last showed then. Built
    from the revision record the check wrote (``exit_rev``); None when the row has none or it cannot be read. A
    display line: it changes no price and no result."""
    try:
        rev = late_exit(t)
        if rev is None:
            if t.get("exit_rev") and LATE_BY in str(t.get("exit_rev")):
                logging.getLogger(__name__).warning("late-exit note not built for trade %s", t.get("id"))
            return None
        seen, candle, last, last_at = rev["seen"], rev["candle"], rev["last"], rev["last_at"]
        late = (seen - candle).total_seconds() / 60
        note = (f"reconstructed exit by rule at ${_px4(rev['level'])}: not an observed fill. The official tape "
                f"reached the stop in the minute starting {candle:%H:%M} ET; our check saw it at {seen:%H:%M:%S} ET, "
                f"{late:.0f} min later")
        if last is not None:
            note += (f". Our live feed's last print then: ${_px4(last)}"
                     + (f" at {last_at:%H:%M:%S} ET" if last_at is not None else ""))
        return note
    except Exception:  # noqa: BLE001 - a display line built from stored JSON: it must never take a card down
        logging.getLogger(__name__).warning("late-exit note not built for trade %s", t.get("id"))
        return None


def _marks(t: dict, times: list[int], *, alert, entered, exited, entry, exit_px, settled: bool, long: bool) -> list[dict]:
    """The chart's markers. Each says what its price is, and carries that ``price`` so the page draws it there
    instead of above or below its candle (owner 2026-12-07, ICCM: an arrow "cover 1.45" under the 10:01 candle read
    as a cover made then, at a price the book never traded; the book learned of the stop at 10:17).

    - a daily model book's card: its own decisions at the closes, worded as before;
    - a settled card: the nightly replay's prices ("replay ...");
    - a live card: the entry is a paper reference, a live exit an estimate;
    - an exit the official-tape check booked afterwards: "stop level" at the booked level on the candle that
      reached it (``rule``: not an arrow, it is no trade), and ``seen`` on the candle in which our check decided,
      at our live feed's last print when there is one. On a settled card the two are kept as the live record's."""
    open_k, close_k = ("buy", "sell") if long else ("short", "cover")
    out_word = "sale" if long else "cover"
    model = str(t.get("alert_type") or "") == "model"
    late = None if model else late_exit(t)
    by_rule = not model and not settled and (late is not None or str(t.get("reason") or "") == LATE_REASON)
    px = lambda v: _px4(float(v))  # noqa: E731
    if model:
        o_text, x_text = (f"{open_k} {entry:.2f}" if entry else open_k), (f"{close_k} {exit_px:.2f}" if exit_px else close_k)
    elif settled:
        o_text = f"replay {open_k} {px(entry)}" if entry else f"replay {open_k}"
        x_text = f"replay {out_word} {px(exit_px)}" if exit_px else f"replay {out_word}"
    else:
        o_text = f"{open_k} ref {px(entry)}" if entry else f"{open_k} ref"
        x_text = f"est. {out_word} {px(exit_px)}" if exit_px else f"est. {out_word}"
    marks = [{"time": _bar_at(times, alert), "kind": "alert", "text": "alert"},
             {"time": _bar_at(times, entered), "kind": open_k, "text": o_text, "price": entry or None}]
    if exited is not None and by_rule:
        level = late["level"] if late is not None else exit_px
        marks.append({"time": _bar_at(times, exited), "kind": close_k, "rule": True, "price": level or None,
                      # short on purpose (2026-12-07): a marker's label is centred on its candle and the chart cuts
                      # what passes the pane's edge; on the deployed ICCM card the longer wording lost its first words
                      "text": (f"rule stop {px(level)}" if level else "rule stop") + " · no fill"})
    elif exited is not None:
        marks.append({"time": _bar_at(times, exited), "kind": close_k, "text": x_text, "price": exit_px or None})
    if late is not None:
        if settled:                                    # the live record's reconstruction, beside the replay's markers
            marks.append({"time": _bar_at(times, late["candle"]), "kind": "live_stop", "rule": True, "price": late["level"],
                          "text": f"live rule stop {px(late['level'])} · no fill"})
        # only once the candles reach that minute (intraday they end about 16 minutes ago): never on an earlier bar
        reached = bool(times) and times[-1] >= et_epoch(late["seen"]) // 60 * 60
        marks.append({"time": _bar_at(times, late["seen"]) if reached else None, "kind": "seen", "price": late["last"],
                      "text": f"seen {late['seen']:%H:%M:%S} ET"
                              + (f" · our feed last {px(late['last'])}" if late["last"] is not None else "")})
    return [m for m in marks if m["time"] is not None]


def trade_view(t: dict, bars: pd.DataFrame, usd: float | None = None, side: str = "short",
               pad_before: pd.Timedelta = PAD_BEFORE, pad_after: pd.Timedelta = PAD_AFTER) -> dict:
    """One trade's chart data. ``bars``: the session's RTH 1-minute bars (ts UTC, open, high, low, close, volume).
    ``side``: "short" (the fade, the scanner) or "long" (the live paper long book, owner 2026-11-10: longs first;
    the row carries its own stop/target and setup name)."""
    long = side == "long"
    b = bars.copy()
    b["ts"] = pd.to_datetime(b.ts, utc=True)
    b = b.sort_values("ts").drop_duplicates("ts").tail(MAX_BARS)
    pv = (b.high + b.low + b.close) / 3 * b.volume
    b["vwap"] = pv.cumsum() / b.volume.cumsum().where(b.volume.cumsum() > 0)
    # EMA 9/21 for display (owner request 2026-11-05); as an exit they lose to the 60-min hold (prereg_fade_exits)
    b["ema9"] = b.close.ewm(span=9, adjust=False).mean()
    b["ema21"] = b.close.ewm(span=21, adjust=False).mean()
    official = _num(t.get("net"))
    settled = official is not None and _num(t.get("entry")) is not None and t.get("entry_ts")
    alert = pd.Timestamp(t["posted_at"])
    entered = pd.Timestamp(t["entry_ts"] if settled else (t.get("est_entry_at") or t["posted_at"]))
    exited = pd.Timestamp(t["est_exit_at"]) if t.get("est_exit_at") else None
    # audit 2026-11-21: a settled trade shows the OFFICIAL exit (time and reason); what the live feed texted is kept
    # beside it when it was something else. Longs carry theirs (long_rows); a short's is read from these bars.
    live_reason = str(t.get("reason") or "")
    reason = str(t.get("exit_reason") or live_reason) if settled and long else live_reason
    if settled and not long:
        off = official_short_exit(b, entered, _num(t.get("entry")), _num(t.get("cover")), live_reason)
        if off is not None:
            exited, reason = off
    lo, hi = alert - pad_before, (exited or entered) + pad_after
    seen_late = None if str(t.get("alert_type") or "") == "model" else late_exit(t)
    if seen_late is not None:                      # the candles reach the minute in which the late stop was seen
        hi = max(hi, seen_late["seen"].tz_convert("UTC") + pd.Timedelta(minutes=20))        # room for its label
    mask = (b.ts >= lo) & (b.ts <= hi)
    w = b[mask]
    times = [et_epoch(x) for x in w.ts]
    candles = [{"time": tt, "open": _num(r.open), "high": _num(r.high), "low": _num(r.low), "close": _num(r.close)}
               for tt, r in zip(times, w.itertuples(index=False))]
    volume = [{"time": tt, "value": _num(r.volume) or 0.0, "up": bool(r.close >= r.open)}
              for tt, r in zip(times, w.itertuples(index=False))]
    vwap = [{"time": tt, "value": _num(v)} for tt, v in zip(times, w.vwap) if _num(v) is not None]
    ema = {k: [{"time": tt, "value": _num(v)} for tt, v in zip(times, w[k]) if _num(v) is not None]
           for k in ("ema9", "ema21")}
    # Tape oscillators (owner request 2026-11-05): causal RSI / MACD over the whole session, shown for the window.
    ser = signals.series(b)
    sel = {k: [v for v, keep in zip(ser[k], mask) if keep] for k in ser}
    # One point per candle (value None = whitespace) so the panes' bar indices line up with the main chart for sync.
    rsi = [{"time": tt, "value": v} for tt, v in zip(times, sel["rsi"])]
    macd = [{"time": tt, "line": m, "signal": s, "hist": h}
            for tt, m, s, h in zip(times, sel["macd"], sel["signal"], sel["hist"])]
    sig = signals.snapshot(b, entered)       # the day-trader read of the tape at the short entry
    # settled = the official SIP result at the tested timing; otherwise the live IEX estimate
    entry, exit_px = ((_num(t.get("entry")), _num(t.get("cover"))) if settled else
                      (_num(t.get("est_entry")), _num(t.get("est_exit"))))
    # 2026-11-16: a live estimate is shown after its estimated costs (est_costs), like the official net it becomes
    ret = official if official is not None else est_costs.net(
        "long" if long else "short", t.get("symbol"), t.get("est_entry_at"), entry, exit_px, t.get("cost_rule"))
    # 2026-11-24 (GLXG: texted +4.7%, settled -21.2%): a settled card kept the live path's exit REASON but not its
    # prices or result, so the estimate that was texted was nowhere on the page. Both records are shown; ``revised``
    # is the nightly report's own rule (5 points, or the sign). Neither is a broker fill.
    live = None
    if settled:
        le, lx = _num(t.get("est_entry")), _num(t.get("est_exit"))
        lret = est_costs.net("long" if long else "short", t.get("symbol"), t.get("est_entry_at"), le, lx,
                             t.get("cost_rule"))
        when = t.get("live_exit_at") or (None if long else t.get("est_exit_at"))
        live = {"entry": le, "exit": lx, "ret": lret, "revised": revisions.large(lret, official),
                "stop": _num(t.get("stop")) if long else (le * (1 + STOP) if le else None),
                "entry_at": et_epoch(t["est_entry_at"]) if t.get("est_entry_at") else None,
                "exit_at": et_epoch(when) if when else None}
    # owner 2026-12-09: "Label replay headline dollars separately from offer-priced live estimates." A long priced
    # from the offer says so on its card, with the signal price the settled replay enters at and which costs its
    # estimate carries. Text for the page; it changes no figure.
    offer_note = None
    if long and _num(t.get("ref_entry")) is not None:
        # 2026-12-10 (owner: "Correct a demonstrated calculation or labeling defect; preserve original records"): a
        # long priced from the offer BEFORE the cost correction ran (NUS #163) keeps the estimate its texts carried,
        # and the page now states the same estimate on the corrected basis beside it. The stored row is untouched.
        fixed = (None if est_costs.entry_paid(t.get("cost_rule")) else
                 est_costs.net("long", t.get("symbol"), t.get("est_entry_at"), _num(t.get("est_entry")),
                               _num(t.get("est_exit")), est_costs.OFFER_RULE))
        offer_note = (f"priced at the offer ${_num(t.get('est_entry')):.2f} (one exchange's displayed quote, not a "
                      f"fill); signal price ${_num(t.get('ref_entry')):.2f}. "
                      + ("The estimate takes off the exit half of the modeled spread only: the entry spread is in "
                         "the offer price." if est_costs.entry_paid(t.get("cost_rule")) else
                         "This estimate also takes off the modeled entry spread (booked before the correction of "
                         "2026-12-09): the entry cost is counted twice in it."
                         + ("" if fixed is None else f" On the corrected basis (exit half only) it is {fixed:+.2%}; "
                            "the figure above is the one that was texted and is kept."))
                      + " The settled figure is the rule replay from the signal price on official bars.")
    markers = _marks(t, times, alert=alert, entered=entered, exited=exited, entry=entry, exit_px=exit_px,
                     settled=bool(settled), long=long)
    return {
        "id": t.get("id"), "symbol": str(t["symbol"]), "session": str(t["session"]),
        "alert_type": str(t.get("alert_type") or ""), "status": str(t.get("status") or ""),
        # a stored reason that begins "official" is how the result was made (e.g. scored at the live entry), not a
        # label the live feed texted: it is shown as a note
        "reason": reason, "result_note": live_reason if _kind(live_reason).startswith("official") else None,
        "exit_note": late_exit_note(t),
        "live_reason": (None if _kind(live_reason).startswith("official") or _kind(live_reason) == _kind(reason)
                        else live_reason),
        "alert_at": et_epoch(alert),
        "entry": entry, "exit": exit_px, "side": side, "setup": t.get("setup"),
        "stop": _num(t.get("stop")) if long else (entry * (1 + STOP) if entry else None),
        "target": _num(t.get("target")) if long else None,
        "ret": ret, "official": official is not None, "usd": usd, "live": live, "offer_note": offer_note,
        # owner note on CISS 2026-11-10: the candles stopped before the exit. Intraday the page only has bars to
        # about 16 minutes ago (SIP delay); the Notes page says so when the exit is past the last candle.
        "exit_at": et_epoch(exited) if exited is not None else None, "bars_end": times[-1] if times else None,
        "conf": t.get("conf"), "news": bool(t.get("news_own")), "headline": t.get("news_head"),
        "candles": candles, "volume": volume, "vwap": vwap, **ema, "rsi": rsi, "macd": macd, "signals": sig,
        "markers": markers,
    }


def book_view(e: dict, bars: pd.DataFrame, *, decided, entered, exited, timeframe: str, book: str,
              forecast: dict | None = None, tested: dict | None = None, score: dict | None = None) -> dict:
    """Chart data for one daily-book trade (sgt.ops.model_trades.episodes; owner 2026-11-14: every trade gets a card).

    ``bars``: 5-minute bars from the entry session to the exit (short holds) or daily bars (long holds); ``decided`` =
    when the order was written (15:50 ET), ``entered`` / ``exited`` = the closes it filled at. A closed trade is shown
    at the book's own fill prices and dollars. An open one carries the book's own dollars through the book's last mark
    (``last_at``); only bars after that mark add an estimate, at the last bar's close."""
    side = e["side"]
    last = _num(bars.close.iloc[-1]) if len(bars) else None
    closed = e["status"] == "closed"
    row = {"id": e["id"], "symbol": e["symbol"], "session": e["entry_session"], "alert_type": "model",
           "status": e["status"], "posted_at": decided, "est_entry_at": entered, "est_entry": e["entry"],
           "est_exit": e["exit"] if closed else last, "est_exit_at": exited if closed else None,
           "reason": ((f"closed at the {e['exit_session'][5:]} open (recovery: held with no decision behind it; "
                       f"assumed opening print)" if e.get("exit_at_open") else
                       f"closed at the {e['exit_session'][5:]} close") if closed else "open"), "setup": book}
    daily = timeframe == "1Day"
    v = trade_view(row, bars, None, side=side, pad_before=pd.Timedelta(days=60 if daily else 1),
                   pad_after=pd.Timedelta(days=7) if daily else PAD_AFTER)
    s = 1 if side == "long" else -1
    entry = _num(e["entry"])
    if closed:
        ret, usd, official = _num(e["net"]), _num(e["usd"]), True
    elif entry and last and _num(e.get("last_px")):
        ret, official = s * (last / entry - 1), False               # marked to the last bar: an estimate
        # 2026-11-15: bars the book has already marked add nothing (their dollars are in e["usd"], to the cent)
        ahead = pd.to_datetime(bars.ts.iloc[-1], utc=True).tz_convert(ET).date().isoformat() > str(e.get("last_at") or "")
        usd = (_num(e["usd"]) or 0.0) + (
            _num(e["last_w"]) * float(e.get("nav") or 100_000.0) * (last / e["last_px"] - 1) if ahead else 0.0)
    else:
        ret, usd, official = None, None, False
    v.update(kind="model", book=book, strategy=e["strategy"], key=e["key"], timeframe=timeframe,
             weight=_num(e["weight"]), sessions=int(e["sessions"]), entry_session=e["entry_session"],
             exit_session=e["exit_session"], exit_scheduled=e.get("exit_scheduled"),
             ret=ret, usd=usd, official=official, stop=None, target=None, signals=None, conf=None,
             forecast=forecast, tested=tested, score=score)
    for m in v["markers"]:
        if m["kind"] == "alert":
            m["text"] = "decided"                                    # the 15:50 ET decision, not a channel alert
    if not closed:
        v["exit"] = last
    return v


LEARN_KEYS = ("challenger", "prereg", "n", "champ", "chal", "diff", "lower", "status")


def scoreboard_rows(doc) -> list | None:
    """The rows of reports/learning/scoreboard.json for the page. 2026-12-17 (amendment scoreboard-rec-checks-v1):
    the outcome of the additional recommendation checks rides beside a row as ``rec``; the registered rows
    themselves are passed on as they are. None when the file holds no rows."""
    if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list):
        return None
    checks = doc.get("checks")
    seen = checks.get("page") if isinstance(checks, dict) else None
    if not isinstance(seen, dict):
        return doc["rows"]
    return [{**r, "rec": seen[r["challenger"]]}
            if isinstance(r, dict) and isinstance(r.get("challenger"), str) and isinstance(seen.get(r["challenger"]), str)
            else r for r in doc["rows"]]


def learning_rows(rows: list[dict] | None) -> list[dict]:
    """Scoreboard rows for the page (owner 2026-11-06: make the learning visible): known keys only, finite numbers,
    short strings (rendered with textContent)."""
    out = []
    for r in (rows or [])[:40]:
        x = {}
        for k in LEARN_KEYS:
            v = r.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                x[k] = float(v) if math.isfinite(float(v)) else None
            else:
                x[k] = str(v)[:80] if v is not None else None
        if r.get("rec") is not None:      # 2026-12-17: the additional checks' outcome, beside the registered status
            x["rec"] = str(r["rec"])[:80]
        out.append(x)
    return out


def finite(x):
    """``x`` with every NaN / infinite number replaced by None (audit 2026-11-15): JSON has no such numbers, and one
    of them in one card used to be able to stop the whole page from building. The page shows a missing number as
    blank, never as a made-up one."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [finite(v) for v in x]
    return x


def render(views: list[dict], generated: datetime, title: str = "SGT Fade Tape", standalone: bool = True,
           learning: list[dict] | None = None, models: dict | None = None, journal: list[dict] | None = None,
           scan_views: list[dict] | None = None, overview: dict | None = None,
           book_views: list[dict] | None = None, alerts: list[dict] | None = None,
           gates: list[dict] | None = None) -> str:
    from sgt.ops import theme            # presentation only: the shared design system (tokens, fonts, polish)

    data = {"title": title, "generated": generated.astimezone(ET).strftime("%a %b %-d, %-I:%M %p ET"),
            "asof": generated.astimezone(ET).isoformat(timespec="seconds"),   # the status pill's "built ... ago"
            "trades": views, "learning": learning_rows(learning), "models": models, "journal": journal or [],
            "scan_views": scan_views or [], "overview": overview, "book_views": book_views or [],
            "alerts": alerts or [],                      # every alert and what the agent did (ops.alert_feed, 2026-11-16)
            "gates": gates or []}                        # what each gate stopped and what it would have made (2026-11-18)
    payload = json.dumps(finite(data), allow_nan=False).replace("<", "\\u003c")   # untrusted text can never end the script
    page = theme.apply(TEMPLATE.read_text()).replace("/*TRADES*/null", payload, 1)   # theme first: data never meets a marker
    return DOC_HEAD + page if standalone else page
