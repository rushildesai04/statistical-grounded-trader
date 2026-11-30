"""Variant short-ssr-limit-v1 (H1): the MECHANICS-ONLY validation of its fill model.

    python scripts/ssr_limit.py validate RAW.json            # prints one JSON document; reads nothing else

Registration: docs/findings/prereg_short_price_test_limit_2026-11-22.md, Amendment 1, "Validation of the fill model,
before any return is looked at". ``RAW.json`` holds, per event, the official standing quote at the decision + 1 s and
+ 5 s and the official prints of the order's life, as fetched once and stored. This command:
1. builds every order and asserts its tick check;
2. runs a second pass over the same stored quotes and prints and requires identical fills;
3. prints, for the first five events by date, the raw quotes and prints a person needs to check the fills by hand;
4. reports the share of events with no usable quote and of prints dropped as ineligible, by reason.
It computes NO entry-to-exit result and opens no file but the one named. The variant's forward figures stay sealed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from sgt.fast import ssr_limit as sl

MAX_BYTES = 200_000_000                      # the raw file, bounded
# Order size. The registration says "the short book's paper size for that alert, in shares". For an alert the book
# did not take there is no such size; which dollar figure stands in is the owner's decision (pull request). Until
# then the mechanics are shown under both candidates, and nothing is classified for the registered count.
SIZES_USD = {"test size, 5% of the book": 5_000.0, "live size at the 25% scale": 1_250.0}
HAND = 5                                     # the first five events by date are checked by hand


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
    out["measured"] = not out["data_errors"]        # a failed request is never read as "no quote" or "no print"
    if not out["measured"]:
        return out
    for name, lat in (("baseline 1 s", sl.LATENCY), ("stress 5 s", sl.STRESS_LATENCY)):
        q = _quote(quotes[str(lat.total_seconds())])
        out[name] = {size: sl.mechanics(q, e["trades"], decided, latency=lat, usd=usd) for size, usd in SIZES_USD.items()}
    return out


def hand(e: dict, m: dict) -> dict:
    """What a person needs to check one event's baseline fills against the raw tape: the quotes around the submission
    and every print of the order's life that is at or above the limit, each with why it does or does not count."""
    base = next(iter(m["baseline 1 s"].values()))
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
    base = [next(iter(m["baseline 1 s"].values())) for m in first]
    for b in base:                                                 # 1. the tick check, by assertion on every order
        assert not b["order"] or sl.units(b["limit"]) - sl.units(b["bid"]) >= sl.tick_units(b["limit"]), "tick check"
    dropped, prints = {}, 0
    for b in base:
        prints += b.get("prints", 0)
        for k, v in (b.get("dropped") or {}).items():
            dropped[k] = dropped.get(k, 0) + v
    counts = {size: {model: {f: sum(1 for m in first if m["baseline 1 s"][size][model]["fill"] == f)
                             for f in ("full", "partial", "none")} for model in ("as_written", "as_specified")}
              for size in SIZES_USD}
    return {"variant": sl.VARIANT, "what": "mechanics only: no entry-to-exit result is computed", "events": len(every),
            "measured": len(first), "not_measured": len(every) - len(first), "raw_fetched_at": doc.get("fetched_at"),
            "checks": {"1 tick check holds on every order": True, "2 second pass identical": same,
                       "3 hand checks": f"the first {HAND} events by date, below",
                       "4 no usable quote": {"events": sum(1 for b in base if not b["order"]), "of": len(base),
                                             "why": sorted({b["why"] for b in base if not b["order"]})},
                       "4 prints dropped as ineligible": {"dropped": sum(dropped.values()), "of_prints": prints,
                                                          "by_reason": dict(sorted(dropped.items()))}},
            "data_errors": {f"{m['symbol']} {m['session']}": m["data_errors"] for m in every if m["data_errors"]},
            "fills_baseline": counts, "per_event": every,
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
