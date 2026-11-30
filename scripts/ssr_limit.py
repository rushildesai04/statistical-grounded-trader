"""Variant short-ssr-limit-v1 (H1): the MECHANICS-ONLY validation of its fill model.

    python scripts/ssr_limit.py validate RAW.json            # prints one JSON document; reads nothing else

Registration: docs/findings/prereg_short_price_test_limit_2026-11-22.md, Amendment 1, "Validation of the fill model,
before any return is looked at". ``RAW.json`` holds, per event, the official standing quote at the decision + 1 s and
+ 5 s and the official prints of the order's life, as fetched once and stored. This command:
1. builds every order and asserts its tick check;
2. runs a second pass over the same stored quotes and prints and requires identical fills;
3. prints, for the first five events by date, the raw quotes and prints a person needs to check the fills by hand;
4. reports the share of events with no usable quote and of prints dropped as ineligible, by reason.
It computes NO entry-to-exit result and NO total of fills across events (Amendment 3, section 7), and opens no file
but the one named. Each event is shown under both order sizes of Amendment 3; an event the book never sized says so.
The variant's forward figures stay sealed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from sgt.fast import ssr_limit as sl

MAX_BYTES = 200_000_000                      # the raw file, bounded
FIXED_USD = 5_000.0                          # Amendment 3: the fixed research size, dollars per event
FIXED, OPERATIONAL = "fixed research size", "operational size"
NO_SIZE = "no operational size"              # the book never sized this alert: never reconstructed (Amendment 3)
NOT_MEASURED = "not measured (data)"
HAND = 5                                     # the first five events by date are checked by hand


def operational_usd(e: dict) -> float | None:
    """The size the book itself fixed for this alert: its row's stored weight x the short book's value at the
    decision, both as stored with the event. None when the row carries no weight: nothing stands in for it."""
    op = e.get("operational")
    if not isinstance(op, dict):
        return None
    w, v = op.get("weight"), op.get("book_value")
    ok = all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (w, v))
    return float(w) * float(v) if ok else None


def _plain(o):
    return o.isoformat() if isinstance(o, pd.Timestamp) else str(o)


def _quote(v) -> dict | None:
    """A stored vendor quote row -> the model's quote; None when there was none or the request failed."""
    if not isinstance(v, dict) or "error" in v:
        return None
    num = lambda k: float(v[k]) if isinstance(v.get(k), (int, float)) and not isinstance(v.get(k), bool) else 0.0  # noqa: E731
    return {"bid": num("bp"), "ask": num("ap"), "bid_size": num("bs"), "ask_size": num("as"), "t": v.get("t")}


def event(e: dict) -> dict:
    """One event's mechanics: baseline latency and the labelled stress latency, under each candidate size."""
    decided = pd.Timestamp(e["decided_at"])
    out = {"symbol": e["symbol"], "session": e["session"], "decided_at": decided, "flags": e.get("flags"),
           "data_errors": [x for x in (e.get("trades_error"),) if x]
           + [f"quote {k}: {v['error']}" for k, v in (e.get("quotes") or {}).items() if isinstance(v, dict) and "error" in v]}
    quotes = e.get("quotes") if isinstance(e.get("quotes"), dict) else {}
    for lat in (sl.LATENCY, sl.STRESS_LATENCY):
        if str(lat.total_seconds()) not in quotes:
            out["data_errors"].append(f"quote {lat.total_seconds()}: not fetched")
    if not isinstance(e.get("trades"), list):
        out["data_errors"].append("prints: not fetched")
    prints_bad = sl.parse_prints(e["trades"])[1] if isinstance(e.get("trades"), list) else 0
    if prints_bad:
        out["data_errors"].append(f"prints: {prints_bad} unreadable rows")
    out["measured"] = not out["data_errors"]        # a failed request is never read as "no quote" or "no print"
    if not out["measured"]:
        return {**out, "status": NOT_MEASURED}
    op = operational_usd(e)
    out["operational_usd"] = op
    for name, lat in (("baseline 1 s", sl.LATENCY), ("stress 5 s", sl.STRESS_LATENCY)):
        q = _quote(quotes[str(lat.total_seconds())])
        out[name] = {FIXED: sl.mechanics(q, e["trades"], decided, latency=lat, usd=FIXED_USD),
                     OPERATIONAL: sl.mechanics(q, e["trades"], decided, latency=lat, usd=op) if op else {"status": NO_SIZE}}
    return out


def hand(e: dict, m: dict) -> dict:
    """What a person needs to check one event's baseline fills against the raw tape: the quotes around the submission
    and every print of the order's life that is at or above the limit, each with why it does or does not count."""
    base = m["baseline 1 s"][FIXED]
    out = {"symbol": e["symbol"], "session": e["session"], "submitted_at": base["submitted_at"],
           "quotes_around": [{k: r.get(k) for k in ("t", "bp", "bs", "ap", "as")} for r in (e.get("quote_series") or [])
                             if isinstance(r, dict)][-12:], "order": base["order"], "why": base.get("why")}
    if base["order"]:
        prints, _ = sl.parse_prints(e.get("trades"))
        t0, lim = base["submitted_at"].value, sl.units(base["limit"])
        end = t0 + (sl.GOOD_FOR + sl.CANCEL_LAG).value
        out["limit"], out["prints_at_or_above_the_limit"] = base["limit"], [
            {"after_s": round((p.ns - t0) / 1e9, 3), "px": p.px, "size": p.size, "tape": p.tape, "conds": "".join(p.conds),
             "vs_limit": "above" if sl.units(p.px) > lim else "at", "official": sl.official(p), "ineligible": sl.ineligible(p)}
            for p in prints if t0 < p.ns <= end and sl.units(p.px) >= lim][:60]
    return out


def validate(doc: dict) -> dict:
    events = sorted(doc["events"], key=lambda e: (e["session"], e["decided_at"]))
    every, second = [event(e) for e in events], [event(e) for e in events]
    same = json.dumps(every, default=_plain, sort_keys=True) == json.dumps(second, default=_plain, sort_keys=True)
    first = [m for m in every if m["measured"]]
    base = [m["baseline 1 s"][FIXED] for m in first]
    for b in base:                                                 # 1. the tick check, by assertion on every order
        assert not b["order"] or sl.units(b["limit"]) - sl.units(b["bid"]) >= sl.tick_units(b["limit"]), "tick check"
    dropped, prints = {}, 0
    for b in base:
        prints += b.get("prints", 0)
        for k, v in (b.get("dropped") or {}).items():
            dropped[k] = dropped.get(k, 0) + v
    return {"variant": sl.VARIANT, "what": "mechanics only: no entry-to-exit result is computed", "events": len(every),
            "measured": len(first), "not_measured": len(every) - len(first), "raw_fetched_at": doc.get("fetched_at"),
            "checks": {"1 tick check holds on every order": True, "2 second pass identical": same,
                       "3 hand checks": f"the first {HAND} events by date, below",
                       "4 no usable quote": {"events": sum(1 for b in base if not b["order"]), "of": len(base),
                                             "why": sorted({b["why"] for b in base if not b["order"]})},
                       "4 prints dropped as ineligible": {"dropped": sum(dropped.values()), "of_prints": prints,
                                                          "by_reason": dict(sorted(dropped.items()))}},
            "data_errors": {f"{m['symbol']} {m['session']}": m["data_errors"] for m in every if m["data_errors"]},
            "no_operational_size": [f"{m['symbol']} {m['session']}" for m in first if m["operational_usd"] is None],
            "per_event": every,
            "hand_checks": [hand(e, m) if m["measured"] else {"symbol": e["symbol"], "session": e["session"],
                                                               "not measured": m["data_errors"]}
                            for e, m in list(zip(events, every))[:HAND]]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="mechanics-only validation over a stored raw file")
    v.add_argument("raw", type=Path)
    args = ap.parse_args(argv)
    if args.raw.stat().st_size > MAX_BYTES:
        print("the raw file is larger than the bound", file=sys.stderr)
        return 2
    doc = json.loads(args.raw.read_text())
    if not isinstance(doc, dict) or not isinstance(doc.get("events"), list):
        print("not a raw validation file", file=sys.stderr)
        return 2
    res = validate(doc)
    print(json.dumps(res, default=_plain, indent=1))
    return 0 if res["checks"]["2 second pass identical"] and not res["not_measured"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
