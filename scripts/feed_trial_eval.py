"""Evaluate the full-tape trial's capture against its fixed measures (reads only; decides nothing).

    python scripts/feed_trial_eval.py report               # the trial report (M9, M10 only until the trial is complete)
    python scripts/feed_trial_eval.py report --rehearsal   # read every measure on whatever exists, labelled a rehearsal
    python scripts/feed_trial_eval.py candles --day 2026-12-09 --symbols NUS,BNAI --start 14:30 --end 16:30
                                                           # delayed data only: finished candles against their prints

Measures and criteria: docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 5 and its amendments. The
official record is the vendor's full tape once it is free (about 15 minutes old); the live book's rows are read from
the operations database opened read-only. Nothing here is a trade result.
"""
from __future__ import annotations

import argparse
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT, OPS_DB = Path("reports/feed_trial"), Path("reports/ops/ops.db")
PAGES = 6
# The keys are the live listener's: its requests share the plan's limit (200 a minute on the free plan). This reader
# sends at most one request a second, so an evaluation can never starve a book of its reads. (2026-12-10: an unpaced
# check of 300 minutes was refused part of the way; the refused reads were counted as missing, as designed.)
MIN_GAP_S = 1.0


class Tape:
    """The official record through the vendor's historical endpoints (GET only, bounded pages, the client's timeout).
    A failed read is None: the evaluator counts it as missing, never as "no trade"."""

    def __init__(self, client, *, clock=time.monotonic, sleep=time.sleep) -> None:
        self.c, self._bars, self._clock, self._sleep, self._last = client, {}, clock, sleep, None

    def _pace(self) -> None:
        now = self._clock()
        if self._last is not None and now - self._last < MIN_GAP_S:
            self._sleep(MIN_GAP_S - (now - self._last))
        self._last = self._clock()

    def _pages(self, path: str, key: str, symbol: str, **params):
        out, token = [], None
        for _ in range(PAGES):
            self._pace()
            try:
                r = self.c.get(path, params={**params, **({"page_token": token} if token else {})})
                if r.status_code != 200:
                    return None
                body = r.json()
            except Exception:  # noqa: BLE001 - external data: unreadable is "missing", said by the caller
                return None
            got = body.get(key) if isinstance(body, dict) else None
            rows = got.get(symbol) if isinstance(got, dict) else got
            out += rows if isinstance(rows, list) else []
            token = body.get("next_page_token") if isinstance(body, dict) else None
            if not token:
                return out
        return None                                         # more pages than the bound: not a complete read

    def bars(self, symbol: str, day: date):
        if (symbol, day) not in self._bars:
            start = datetime.combine(day, datetime.min.time(), timezone.utc)
            self._bars[symbol, day] = self._pages(f"/v2/stocks/{symbol}/bars", "bars", symbol, timeframe="1Min", feed="sip",
                                                  start=start.isoformat(), end=(start + timedelta(days=1)).isoformat(),
                                                  limit=10000)
        return self._bars[symbol, day]

    def trades(self, symbol: str, start: datetime, end: datetime):
        return self._pages(f"/v2/stocks/{symbol}/trades", "trades", symbol, feed="sip", start=start.isoformat(),
                           end=end.isoformat(), limit=10000)


class Rows:
    """The live long book's own rows of a session, read-only: what the free feed gave the book (setup kind, the
    minute it filled, how it left). An alert the book found no setup for is an empty record."""

    def __init__(self, path: Path = OPS_DB) -> None:
        self.path = path

    def longs(self, day: date):
        try:
            c = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=5.0)
        except sqlite3.Error:
            return None
        try:
            c.row_factory = sqlite3.Row
            out = {}
            for r in c.execute("SELECT fade_id, kind, entry_ts, exit_reason, status FROM long_trades WHERE session=?",
                               (day.isoformat(),)):
                minute = None
                if r["entry_ts"]:
                    t = datetime.fromisoformat(r["entry_ts"])
                    minute = t.replace(second=0, microsecond=0).isoformat()
                out[int(r["fade_id"])] = ({} if r["status"] == "none" or not r["kind"] else
                                          {"kind": r["kind"], "fill_minute": minute, "exit": r["exit_reason"]})
            return out
        except sqlite3.Error:
            return None
        finally:
            c.close()


def bounds(day: date):
    from sgt.intraday.calendar import default_calendar
    try:
        b = default_calendar().bounds(day)
    except Exception:  # noqa: BLE001 - not a session
        return None
    return (b.rth_open, b.rth_close) if b is not None else None


def candles(tape: Tape, day: date, symbols: list[str], start: datetime, end: datetime) -> list[str]:
    """Delayed data only: each finished candle of the window against the prints of its minute. Says how often the
    candle's open, high, low and close are the first, highest, lowest and last print under three readings: the
    VENDOR'S documented minute-candle table per tape (``print_rules.vendor_bar``), the frozen one-list reading
    (``price_setting``), and EVERY print; and the minutes that have prints and no candle. Each candle whose open
    differs from the vendor-table reading is listed with its minute (bounded)."""
    from sgt.fast import feed_trial_eval as ev

    n = 0
    tallies = {name: {k: 0 for k in "ohlc"} for name in ("vendor", "frozen", "every")}
    no_candle, no_candle_only_excluded, unread, with_excluded = 0, 0, 0, 0
    differs: list[str] = []
    for sym in symbols:
        fin = tape.bars(sym, day)
        if fin is None:
            unread += 1
            continue
        by = {ev._t(b.get("t")): b for b in fin if isinstance(b, dict)}
        m = start
        while m < end:
            prints = tape.trades(sym, m, m + timedelta(minutes=1))
            if prints is None:
                unread += 1
            else:
                key = lambda t: ev._t(t.get("t")) or m                      # noqa: E731
                srcs = {"vendor": sorted(ev.bar_setting(prints), key=key),
                        "frozen": sorted(ev.price_setting(prints), key=key), "every": sorted(prints, key=key)}
                ps = srcs["vendor"]
                b = by.get(m)
                if b is None:
                    if prints:
                        no_candle += 1
                        no_candle_only_excluded += not ps
                elif ps:
                    n += 1
                    with_excluded += len(ps) != len(srcs["every"])
                    for name, src in srcs.items():
                        if not src:
                            continue
                        px = [float(t["p"]) for t in src]
                        want = {"o": px[0], "h": max(px), "l": min(px), "c": px[-1]}
                        for k in "ohlc":
                            tallies[name][k] += abs(float(b[k]) - want[k]) < 1e-9
                    if abs(float(b["o"]) - float(ps[0]["p"])) >= 1e-9 and len(differs) < 10:
                        differs.append(f"{sym} {m:%H:%M} UTC: candle open {b['o']}, first candle-setting print {ps[0]['p']} "
                                       f"(conditions {ps[0].get('c')}, tape {ps[0].get('z')})")
            m += timedelta(minutes=1)
    line = lambda t: f"open {t['o']}, high {t['h']}, low {t['l']}, close {t['c']}"          # noqa: E731
    return [f"finished candles against their prints, {day}, {', '.join(symbols)}, {start:%H:%M}-{end:%H:%M} UTC "
            f"(delayed official data; no capture, no trade result):",
            f"  candles compared: {n} (of them {with_excluded} had at least one print that does not set a candle's price)",
            f"  equal under the vendor's documented minute-candle table, per tape: {line(tallies['vendor'])}",
            f"  equal under the frozen one-list reading (opening and closing prints excluded): {line(tallies['frozen'])}",
            f"  equal to every print, excluded ones included: {line(tallies['every'])}",
            f"  minutes with prints and no candle: {no_candle} (of them {no_candle_only_excluded} had no candle-setting print)",
            f"  reads that failed (not counted above): {unread}",
            *[f"  open differs under the vendor table: {d}" for d in differs]]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("report", "candles"))
    ap.add_argument("--rehearsal", action="store_true")
    ap.add_argument("--day")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--start", default="14:30")
    ap.add_argument("--end", default="15:30")
    ap.add_argument("--plan-limit", type=int)
    ap.add_argument("--paper-usd", type=float)
    ap.add_argument("--full-usd", type=float)
    args = ap.parse_args(argv)
    import fade_live

    from sgt.fast import feed_trial_eval as ev

    from sgt.ops import vendor_budget

    with fade_live.data_client(vendor_budget.DIAGNOSTIC) as client:    # never ahead of a book's read
        tape = Tape(client)
        if args.step == "candles":
            day = date.fromisoformat(args.day)
            hm = lambda s: datetime.combine(day, datetime.strptime(s, "%H:%M").time(), timezone.utc)     # noqa: E731
            print("\n".join(candles(tape, day, [s for s in args.symbols.split(",") if s], hm(args.start), hm(args.end))))
            return 0
        sizes = ({"short": {"paper_usd": args.paper_usd, "full_usd": args.full_usd}}
                 if args.paper_usd and args.full_usd else None)
        rep = ev.evaluate(ev.sessions(ROOT), bounds=bounds, official=tape, live=Rows(), sizes=sizes,
                          plan_limit=args.plan_limit, rehearsal=args.rehearsal)
        print(ev.text(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
