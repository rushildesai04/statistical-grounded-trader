"""Displayed size against the execution model's orders (``sgt.fast.exec_depth``, `exec-depth-v1`): a reading
PREPARED FOR REVIEW. It reads the frozen ledger and the official quotes; it never writes the ledger.

    python scripts/exec_depth.py report            # print the reading for the registered reviews' counted trades
    python scripts/exec_depth.py report --write    # ... and append the per-trade records to its OWN file
                                                   #     (reports/exec_model/depth_v1.jsonl)
    python scripts/exec_depth.py report --rows     # ... and print one line a trade

Two quote requests a counted trade, on the ``diagnostic`` class of the host's request budget (never ahead of a
book's read; ``sgt.ops.vendor_budget``). Run it outside 09:25-16:10 ET.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent) if "__file__" in globals() else "/app/scripts")

from sgt.fast import exec_depth, fade  # noqa: E402
from sgt.ops import vendor_budget  # noqa: E402

OPS_DB = Path("reports/ops/ops.db")


def weights(path: Path = OPS_DB) -> dict[tuple[str, object], float]:
    """Each trade's own weight from the operations database, read-only. A table or column that cannot be read gives
    no entry: the record then says the default was used."""
    out: dict[tuple[str, object], float] = {}
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
    except sqlite3.Error:
        return out
    try:
        for book, table in (("short", "fade_trades"), ("long", "long_trades")):
            try:
                for tid, w in c.execute(f"SELECT id, weight FROM {table} WHERE weight IS NOT NULL"):  # noqa: S608
                    if isinstance(w, (int, float)) and w > 0:
                        out[(book, tid)] = float(w)
            except sqlite3.Error:
                continue
    finally:
        c.close()
    return out


def row_line(r: dict) -> str:
    e, x = r.get("entry_depth") or {}, r.get("exit_depth") or {}
    f = lambda v: "n/a" if v is None else f"{v:,.0f}"               # noqa: E731
    return (f"  {r.get('session')} {r.get('symbol')} #{r.get('id')} ({r.get('reason')}): order {f(r.get('order_shares'))} sh; "
            f"displayed at entry {f(e.get('displayed'))}; filled in {f(r.get('filled_in'))}; not displayed "
            f"{f(r.get('entry_shortfall'))}; displayed at exit {f(x.get('displayed'))}; open with no displayed exit "
            f"{f(r.get('exit_shortfall'))}; {r.get('status')}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("report",))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--rows", action="store_true")
    ap.add_argument("--book", choices=("short", "long"))
    args = ap.parse_args(argv)
    import exec_ledger

    from sgt.core.secrets import get_secret

    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    books = (args.book,) if args.book else ("short", "long")
    with vendor_budget.client(vendor_budget.DIAGNOSTIC, base_url=exec_ledger.BASE, headers=h,
                              timeout=exec_ledger.TIMEOUT) as client:
        api = exec_ledger.Api(client, throttle=1.0)                 # one request a second, and the budget's own hold
        recs = exec_depth.run(api.quote, weights(), {b: fade.WEIGHT for b in books}, books=books)
    for b in books:
        print(exec_depth.text(recs, b))
        if args.rows:
            print("\n".join(row_line(r) for r in recs if r.get("book") == b))
    if args.write:
        exec_depth.write(recs)
        print(f"wrote {len(recs)} records to {exec_depth.OUT} (the ledger is not changed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
