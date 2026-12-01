"""A PARALLEL, diagnostic calculation beside the frozen execution-model ledger: the same model, the same records, with
the average-price-per-tape cleaning (docs/findings/print_eligibility_audit_2026-11-30.md, section 5, option A).

    python scripts/exec_parallel.py nightly        # on the runner, after the ledger's append; prints one counts line

Owner, 2026-12-01: "prospective parallel calculation only. Frozen cleaning remains authoritative for existing
registered reviews." So this step:
- reads the ops database and the ledger READ-ONLY and writes only its own file (`OUT`); the ledger, the registered
  reviews, sample membership, trading and every stored record are untouched, and nothing reads this file but a report;
- covers settled trades of sessions from `EFFECTIVE_FROM` on, a date named before that session began; never earlier;
- for every such record in a tape A or B stock recomputes the model TWICE from the same fetched quotes and prints,
  once with the frozen cleaning and once with the average-price-per-tape cleaning, whether or not an average-price
  print occurred, so the coverage of the comparison is visible; and says for each: identical, different (which
  fields), or not computed (why);
- lists a record in a tape C stock as not computed, with the reason (there the two cleanings read the average-price
  code alike, so the record is not an eligible one);
- keeps both version identifiers and both outputs on every line.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import exec_ledger as el  # noqa: E402
from sgt.decision.intrabar import clean_trades  # noqa: E402
from sgt.fast import exec_model as em  # noqa: E402
from sgt.fast import print_rules as pr  # noqa: E402

EFFECTIVE_FROM = "2026-12-03"       # the first session covered; named on 2026-12-01, before it began
OUT = Path("reports/exec_parallel/parallel_average_price.jsonl")      # its own folder: never beside the ledger
LEDGER = Path("reports/exec_model/ledger.jsonl")
FROZEN = "exec_model v1 + intrabar.clean_trades (frozen; the authoritative figure)"
PARALLEL = f"exec_model v1 + {pr.CLEANING} (diagnostic only)"
IDENTICAL, DIFFERENT, NOT_COMPUTED = "identical", "different", "not computed"
FIELDS = ("status", "entry", "entry_at", "entry_how", "exit", "exit_at", "exit_how", "reason", "gross", "net", "stress_extreme_net")
MAX_BYTES = 50_000_000


class Source:
    """One night's official data for one record, fetched ONCE and shared by both cleanings, so that a difference
    between the two results can only come from the cleaning. ``base``: an object with ``raw_trades``, ``quote``,
    ``day`` and ``prior`` (the ledger's own ``Api`` plus raw rows)."""

    def __init__(self, base) -> None:
        self.base, self._rows, self._quotes = base, {}, {}

    def raw(self, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> list:
        k = (symbol, start.value, end.value)
        if k not in self._rows:
            self._rows[k] = self.base.raw_trades(symbol, start, end)
        return self._rows[k]

    def quote(self, symbol: str, at: pd.Timestamp):
        k = (symbol, at.value)
        if k not in self._quotes:
            self._quotes[k] = self.base.quote(symbol, at)
        return self._quotes[k]

    def average_price_prints(self) -> int:
        """Prints carrying the average-price code of their tape, among every row either calculation read."""
        seen = {}
        for rows in self._rows.values():
            for r in rows:
                if isinstance(r, dict):
                    seen[(r.get("i"), r.get("x"), r.get("t"), r.get("p"), r.get("s"))] = r
        return sum(1 for r in seen.values() if pr.AVERAGE.get(pr.PLAN.get(r.get("z")), "B") in (r.get("c") or []))

    def view(self, clean):
        src = self

        class View:
            quote = staticmethod(src.quote)
            day = staticmethod(src.base.day)
            prior = staticmethod(src.base.prior)

            @staticmethod
            def trades(symbol, start, end):
                return clean(src.raw(symbol, start, end))

            @staticmethod
            def tape(symbol, session):
                f = src.base.day(symbol, session)
                return em.Tape(src.quote, View.trades, f[f.rth].reset_index(drop=True), f.attrs["close"])
        return View


def _key(m: dict) -> dict:
    """The compared fields of one model result; a time is compared as an instant, whether it is still a timestamp
    (tonight's calculation) or the text the ledger stored."""
    def at(v):
        t = pd.to_datetime(v, utc=True, errors="coerce")
        return None if v is None or pd.isna(t) else t.isoformat()
    return {k: (at(m.get(k)) if k.endswith("_at") else m.get(k)) for k in FIELDS}


def compare(frozen: dict, parallel: dict) -> tuple[str, list[str]]:
    """identical / different (the fields that differ) for two results of the model; labels and flags count too."""
    a = {**_key(frozen.get("model") or {}), "label": frozen.get("label"), "flags": sorted(frozen.get("flags") or [])}
    b = {**_key(parallel.get("model") or {}), "label": parallel.get("label"), "flags": sorted(parallel.get("flags") or [])}
    diff = sorted(k for k in a if a[k] != b[k])
    return (DIFFERENT if diff else IDENTICAL), diff


def record(base, book: str, row: dict, tape: str | None, stored: dict | None) -> dict:
    """One settled trade: the comparison, or why there is none. Never raises: an error is a reason, by its type."""
    out = {"book": book, "id": row["id"], "symbol": row["symbol"], "session": row["session"], "tape": tape,
           "effective_from": EFFECTIVE_FROM, "cleaning_frozen": FROZEN, "cleaning_parallel": PARALLEL}
    if tape == "C":
        return {**out, "status": NOT_COMPUTED, "retry": False,
                "why": "tape C stock: both cleanings read the average-price code alike there; not an eligible record"}
    if tape not in ("A", "B"):
        return {**out, "status": NOT_COMPUTED, "retry": True, "why": "the stock's tape could not be read"}
    try:
        src = Source(base)
        fn = el.short_row if book == "short" else el.long_row
        frozen, parallel = fn(src.view(clean_trades), dict(row)), fn(src.view(pr.clean_trades_average_price_per_tape), dict(row))
        # A data gap shows on the FROZEN side (both sides read the same fetched rows, so a failed request fails both).
        # If only the parallel side has no data, the cleaning emptied its tape: that is a real difference, recorded as
        # one, never filed as "not computed" (review 2026-12-01).
        if (frozen.get("model") or {}).get("status") in ("no_data", "error"):
            return {**out, "status": NOT_COMPUTED, "retry": True, "why": "the official data could not be read (or was cut at "
                    "its page bound): no comparison is made on an incomplete tape"}
        status, diff = compare(frozen, parallel)
        same_as_ledger = None if stored is None else _key(stored.get("model") or {}) == _key(frozen.get("model") or {})
        return {**out, "status": status, "retry": False, "fields_that_differ": diff,
                "average_price_prints_read": src.average_price_prints(),
                "frozen_recomputed": {"model": frozen.get("model"), "label": frozen.get("label"), "flags": frozen.get("flags")},
                "parallel": {"model": parallel.get("model"), "label": parallel.get("label"), "flags": parallel.get("flags")},
                # tonight's frozen recomputation against the line the ledger stored: False means the tape or the row
                # changed since; the comparison above is still like for like (same data, two cleanings)
                "ledger_line_equals_frozen_recomputation": same_as_ledger}
    except Exception as exc:  # noqa: BLE001 - a diagnostic never stops the night; the reason is the error's type
        return {**out, "status": NOT_COMPUTED, "retry": True, "why": f"error ({type(exc).__name__})"}


def have(path: Path = OUT) -> dict:
    """The last line of each record already written. A missing or oversized file is no lines."""
    out: dict = {}
    if not path.exists() or path.stat().st_size > MAX_BYTES:
        return out
    for ln in path.read_text().splitlines():
        try:
            r = json.loads(ln)
            out[(r["book"], r["id"])] = r
        except (ValueError, KeyError, TypeError):
            continue
    return out


def nightly(base, rows: dict[str, list[dict]], tape_of, stored: dict, path: Path = OUT, now: str | None = None) -> dict:
    """Every settled trade of a session from EFFECTIVE_FROM on gets one final line; one that could not be computed for
    a reason that may pass (data, an error) is written as such and tried again on a later night."""
    done, stamp = have(path), now or pd.Timestamp.now(tz="UTC").isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    for book in ("short", "long"):
        for row in rows.get(book, []):
            if str(row.get("session") or "") < EFFECTIVE_FROM:
                continue                                            # prospective only: never a session before the named one
            was = done.get((book, row["id"]))
            if was is not None and not was.get("retry"):
                continue
            rec = {**record(base, book, row, tape_of(row["symbol"], row["session"]), stored.get((book, row["id"]))), "written_at": stamp}
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a") as fh:
                fh.write(json.dumps(rec, default=el._plain) + "\n")
            done[(book, row["id"])] = rec
    return summary(done)


def summary(done: dict) -> dict:
    ab = [r for r in done.values() if r.get("tape") in ("A", "B")]
    return {"records": len(done), "tape_ab": len(ab),
            IDENTICAL: sum(r["status"] == IDENTICAL for r in ab), DIFFERENT: sum(r["status"] == DIFFERENT for r in ab),
            "ab_not_computed": sum(r["status"] == NOT_COMPUTED for r in ab),
            "tape_c_not_eligible": sum(r.get("tape") == "C" for r in done.values()),
            "tape_unknown": sum(r.get("tape") not in ("A", "B", "C") for r in done.values()),
            "to_retry": sum(bool(r.get("retry")) for r in done.values())}


def line(c: dict) -> str:
    return (f"parallel average-price cleaning (diagnostic; the frozen figures stay authoritative), sessions from {EFFECTIVE_FROM}: "
            f"{c['records']} settled trades; {c['tape_ab']} in tape A/B stocks: {c[IDENTICAL]} identical, {c[DIFFERENT]} different, "
            f"{c['ab_not_computed']} not computed; {c['tape_c_not_eligible']} in tape C stocks (not eligible: same reading); "
            f"{c['tape_unknown']} tape not read; {c['to_retry']} to be tried again.")


def run() -> int:
    import sqlite3

    import httpx
    from sgt.core.secrets import get_secret

    class Api(el.Api):
        def raw_trades(self, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> list:
            rows, token = [], None
            for _ in range(el.TRADE_PAGES):
                p = {"feed": "sip", "start": start.isoformat(), "end": end.isoformat(), "limit": el.PAGE}
                if token:
                    p["page_token"] = token
                j = self._get(f"/v2/stocks/{symbol}/trades", p)
                got = j.get("trades")
                if got is not None and not isinstance(got, list):
                    raise em.NoData("trades: bad payload")
                rows += [x for x in (got or []) if isinstance(x, dict)]
                token = j.get("next_page_token")
                if not isinstance(token, str) or not token:
                    return rows
            raise em.NoData("trades: more than the page bound in one span")

    c = sqlite3.connect(f"file:{el.OPS_DB}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    rows = {"short": [dict(r) for r in c.execute("SELECT * FROM fade_trades WHERE status='settled' AND session>=? ORDER BY id", (EFFECTIVE_FROM,))],
            "long": [dict(r) for r in c.execute("SELECT * FROM long_trades WHERE status='settled' AND session>=? ORDER BY id", (EFFECTIVE_FROM,))]}
    how = {r["id"]: (r["via"], r["recovered_at"]) for r in c.execute(
        "SELECT id, via, recovered_at FROM fade_trades WHERE session>=? AND via IS NOT NULL", (EFFECTIVE_FROM,))}
    for r in rows["long"]:                                           # the alert's label, as the ledger attaches it
        r["via"], r["recovered_at"] = how.get(r["fade_id"], (None, None))
    from sgt.fast import exec_book

    stored = {(r["book"], r["id"]): r for r in exec_book.rows(LEDGER)}
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    tapes: dict = {}
    with httpx.Client(base_url=el.BASE, headers=h, timeout=el.TIMEOUT) as client:
        api = Api(client)

        def tape_of(symbol: str, session: str):
            if (symbol, session) not in tapes:
                try:
                    j = api._get(f"/v2/stocks/{symbol}/trades", {"feed": "sip", "start": f"{session}T14:30:00Z", "end": f"{session}T21:00:00Z", "limit": 1})
                    z = ((j.get("trades") or [{}])[0] or {}).get("z")
                    tapes[(symbol, session)] = z if z in ("A", "B", "C") else None
                except em.NoData:
                    tapes[(symbol, session)] = None
            return tapes[(symbol, session)]
        counts = nightly(api, rows, tape_of, stored)
    print(line(counts))
    return 1 if counts["to_retry"] else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["nightly"])
    ap.parse_args(argv)
    try:
        return run()
    except Exception as exc:  # noqa: BLE001 - a diagnostic step: the type, and the ledger is untouched whatever happened
        print(f"parallel average-price cleaning: stopped by an error ({type(exc).__name__}); the ledger and every registered "
              "figure are untouched.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
