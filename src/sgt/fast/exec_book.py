"""The reconciled ledger on disk: each paper trade as the execution model prices it, next to its original result.

``scripts/exec_ledger.py --append`` writes one JSON line per trade to ``reports/exec_model/ledger.jsonl`` every night
(model: docs/findings/exec_model_2026-11-21.md). This module only READS that file: the nightly summary line and the
continue / pause / retire read of each experimental book (docs/findings/exec_baseline_2026-11-21.md). The original
ledger in the ops database is never changed; a missing or damaged file means "no line", never a number.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

LEDGER = Path("reports/exec_model/ledger.jsonl")
MAX_BYTES = 20_000_000                      # about 1 kB a trade: years of trades; bounds a bad file
BOOKS = {"short": "shorts", "long": "longs"}
# The registered review of each book (exec_baseline_2026-11-21.md, section 6; fixed 2026-11-21, before any trade of the
# sample existed). Only trades from REVIEW_FROM count, only those labelled MODELED (no exclusion flag), in the order
# they were made; the review reads the FIRST ``REVIEW_N`` of them, never a later or a hand-picked window.
REVIEW_FROM = "2026-11-23"
REVIEW_N = {"short": 50, "long": 30}        # the review point
EARLY = {"short": (25, -0.05), "long": (15, -0.03)}     # the one early look: (trades, pause if their average is under)
RETIRE_AT = {"short": -0.02, "long": 0.0}   # retire at an average at or under this
KEEP_BOUND = {"short": -0.02, "long": -0.01}            # keep needs an average above 0 AND its lower bound above this
EXTEND_N = {"short": 100, "long": 60}       # an inconclusive review is extended once, to this many trades
EXTEND_UNTIL = "2027-02-26"                 # ... or to this date, whichever comes first; then the review is final
MIN_FINAL_N = 10                            # a book with fewer trades at the final date cannot be judged
BOOT_N, BOOT_SEED, BOUND_Q = 10_000, 20261123, 0.10     # lower bound: 10th percentile of session-resampled means


def rows(path: Path = LEDGER) -> list[dict]:
    """Every readable line, the LAST one per (book, id) winning; malformed lines are skipped."""
    try:
        if not path.exists() or path.stat().st_size > MAX_BYTES:
            return []
        out: dict[tuple, dict] = {}
        with path.open() as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("book") in BOOKS and r.get("id") is not None:
                    out[(r["book"], r["id"])] = r
        return list(out.values())
    except OSError:
        return []


def reconcile(expected: dict[str, set], path: Path = LEDGER) -> dict:
    """The ledger against the trades it should hold (audit 2026-11-22: an import must be checkable, not trusted).
    ``expected``: book -> ids of the settled trades in the ops database. Per book: how many are expected, held,
    missing (never written), extra (in the file, not settled in the database), still without data (written as
    no_data / error and due a retry), and how many lines of the file were superseded by a later line of the same
    trade. ``ok`` only when nothing is missing or extra."""
    lines = 0
    try:
        if path.exists() and path.stat().st_size <= MAX_BYTES:
            with path.open() as fh:
                lines = sum(1 for ln in fh if ln.strip())
    except OSError:
        lines = 0
    held = rows(path)
    out, total = {}, 0
    for book in BOOKS:
        mine = {r["id"]: r for r in held if r["book"] == book}
        want = set(expected.get(book) or ())
        total += len(mine)
        out[book] = {"expected": len(want), "held": len(mine), "missing": sorted(want - set(mine)),
                     "extra": sorted(set(mine) - want),
                     "no_data": sorted(i for i, r in mine.items() if (r.get("model") or {}).get("status") in ("no_data", "error"))}
    out["superseded_lines"] = max(0, lines - total)
    out["ok"] = all(not out[b]["missing"] and not out[b]["extra"] for b in BOOKS)
    return out


def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def summary(path: Path = LEDGER, since: str | None = None, before: str | None = None) -> dict:
    """Per book: trades in the ledger (sessions from ``since``, and earlier than ``before``), the MODELED ones (the
    baseline), their average under the model and in the original record, the stress average (stops at their minute's
    extreme), how many are UNRESOLVED, and ``span``: the first and last session of those trades (None with none)."""
    out = {}
    for book in BOOKS:
        rs = [r for r in rows(path) if r["book"] == book and (since is None or str(r.get("session") or "") >= since)
              and (before is None or str(r.get("session") or "") < before)]
        mod = [(m, o, sx) for r in rs if r.get("label") == "MODELED"
               for m, o, sx in [(_num((r.get("model") or {}).get("net")), _num((r.get("orig") or {}).get("net")),
                                 _num((r.get("model") or {}).get("stress_extreme_net")))] if m is not None]
        n = len(mod)
        se = math.sqrt(sum((m - sum(x[0] for x in mod) / n) ** 2 for m, _, _ in mod) / (n - 1) / n) if n > 1 else None
        both = [(m, o) for m, o, _ in mod if o is not None]
        days = sorted(str(r["session"]) for r in rs if r.get("session"))
        out[book] = {"trades": len(rs), "modeled": n, "unresolved": sum(r.get("label") == "UNRESOLVED" for r in rs),
                     "span": (days[0], days[-1]) if days else None,
                     "model": sum(m for m, _, _ in mod) / n if n else None, "se": se,
                     "original": sum(o for _, o in both) / len(both) if both else None,
                     "stress": sum(sx if sx is not None else m for m, _, sx in mod) / n if n else None}
    return out


def sensitivity(path: Path = LEDGER, since: str | None = None) -> dict:
    """Per book, among the MODELED trades from ``since``: ``thin`` = the quote showed fewer shares than the order at a
    fill (the model still fills the whole order at that quote: its stated assumption, not a finding), and ``flips`` =
    the result has the opposite sign with the 5 s delay than with the 1 s one (GLXG 2026-11-24: -20.5% and +6.0%,
    one cent of entry price apart). Labels for the nightly line. Neither enters the registered average, the review
    or the sample; neither delay is "the" result."""
    out = {}
    for book in BOOKS:
        mod = [r for r in rows(path) if r["book"] == book and r.get("label") == "MODELED"
               and (since is None or str(r.get("session") or "") >= since)]
        thin = sum("thin" in (list(r.get("flags") or ()) + list((r.get("model") or {}).get("flags") or ())) for r in mod)
        flips = 0
        for r in mod:
            a, b = _num((r.get("model") or {}).get("net")), _num(r.get("stress_latency_net"))
            flips += a is not None and b is not None and ((a > 0 > b) or (a < 0 < b))
        out[book] = {"thin": thin, "flips": flips}
    return out


GAP_FROM = "2026-11-25"      # the first session whose long rows carry ``entry_quote``


def reference_gap(path: Path = LEDGER, since: str = GAP_FROM) -> dict:
    """Longs: the booked reference price against the official offer standing at the booking instant (``entry_quote``,
    written by the nightly ledger from GAP_FROM). A measurement of the reference, beside the registered figures and
    never inside them: no review, average or verdict in this module reads it. ``n`` rows with both prices; ``mean`` /
    ``median`` of offer / booked - 1; ``thin``: the offer showed fewer shares than the order; ``age``: median age of
    the quote in seconds; ``unread``: long rows from ``since`` with no usable quote."""
    gaps, ages, thin, unread = [], [], 0, 0
    for r in rows(path):
        if r.get("book") != "long" or not since <= str(r.get("session") or ""):
            continue
        q = r.get("entry_quote")
        gap = _num(q.get("ask_vs_booked")) if isinstance(q, dict) else None
        if gap is None:
            unread += 1
            continue
        gaps.append(gap)
        thin += q.get("covers_order") is False
        if _num(q.get("age_s")) is not None:
            ages.append(float(q["age_s"]))
    gaps.sort(), ages.sort()
    mid = lambda v: (v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2) if v else None  # noqa: E731
    return {"n": len(gaps), "mean": sum(gaps) / len(gaps) if gaps else None, "median": mid(gaps), "thin": thin,
            "age": mid(ages), "unread": unread}


def reference_gap_line(path: Path = LEDGER, since: str = GAP_FROM) -> str | None:
    """One sentence for the nightly report; None while no long carries the quote."""
    g = reference_gap(path, since)
    if not g["n"]:
        return None
    one = g["n"] == 1
    out = (f"long entries since {since[5:]}, booked reference against the official offer at the booking (a quote, not a "
           f"fill): {g['n']} long{'' if one else 's'}, the offer {'was' if one else 'averaged'} {g['mean']:+.1%} "
           f"from the booked price" + ("" if one else f" (median {g['median']:+.1%})"))
    if g["age"] is not None:
        out += f", quote age {'' if one else 'median '}{g['age']:.1f} s"
    out += f"; {g['thin']} of {g['n']} offered fewer shares than the order"
    return out + (f"; {g['unread']} with no quote read" if g["unread"] else "")


def behind(expected: dict[str, set], path: Path = LEDGER) -> str:
    """A clause for the nightly line when settled trades of EARLIER sessions are not in the ledger (its job failed,
    was cut short, or has not caught up): the averages beside it are then older than they look. "" when it is whole.
    ``expected``: book -> ids of the settled trades of sessions before the report's day (tonight's are written after
    the report, at 21:25 ET)."""
    r = reconcile(expected, path)
    n = sum(len(r[b]["missing"]) for b in BOOKS)
    retry = sum(len(r[b]["no_data"]) for b in BOOKS)
    parts = ([f"{n} settled trade{'s' if n != 1 else ''} of earlier sessions not in the ledger yet"] if n else []) + \
            ([f"{retry} written without market data, to be priced again"] if retry else [])
    return "; ⚠️ ledger incomplete: " + ", ".join(parts) if parts else ""


def _bound(sessions: list[str], nets: list[float]) -> float | None:
    """Lower bound of the average: the 10th percentile of the means of BOOT_N resamples of whole SESSIONS (trades of
    one day move together, so days are resampled, not trades). None with fewer than two sessions."""
    import numpy as np

    u, idx = np.unique(np.array(sessions), return_inverse=True)
    if len(u) < 2:
        return None
    s, n = np.bincount(idx, np.array(nets, dtype=float), len(u)), np.bincount(idx, minlength=len(u)).astype(float)
    pick = np.random.default_rng(BOOT_SEED).integers(0, len(u), size=(BOOT_N, len(u)))
    return float(np.quantile(s[pick].sum(1) / n[pick].sum(1), BOUND_Q))


def _verdict(book: str, sample: list[tuple[str, float]], final: bool) -> dict:
    nets = [x for _, x in sample]
    mean, low = sum(nets) / len(nets), _bound([d for d, _ in sample], nets)
    if mean <= RETIRE_AT[book]:
        state = "RETIRE"
    elif mean > 0 and low is not None and low > KEEP_BOUND[book]:
        state = "KEEP (paper; never by itself a reason for real money)"
    else:
        state = "NOT ESTABLISHED: the review is final, the book stays paper-only or ends (owner)" if final else \
            "INCONCLUSIVE: remains paper-only, extended once"
    return {"state": state, "n": len(nets), "mean": mean, "lower": low, "sessions": len({d for d, _ in sample})}


def _made(i: object) -> tuple[int, int, str]:
    """A trade id's place in the order the trades were made. 2026-12-12: the ids are the books' row numbers, and the
    sample used to be ordered by their TEXT, which is their numeric order only while every id has the same number of
    digits: within one session "1000" would have been read before "998". No recorded order changes (every id in the
    review so far has three digits); this keeps "the first 25" and "the first 50" the first ones made when the row
    numbers reach 1000. An id that is not a whole number keeps its text order, after the numbered ones."""
    if isinstance(i, int) and not isinstance(i, bool):
        return (0, i, "")
    return (0, int(i), "") if isinstance(i, str) and i.isascii() and i.isdigit() else (1, 0, str(i))


def _sample(book: str, path: Path = LEDGER) -> list[tuple[str, object, float]]:
    """The registered sample of ``book`` as (session, id, modeled result), in the order the trades were made."""
    s = sorted(((str(r.get("session")), r["id"], _num((r.get("model") or {}).get("net"))) for r in rows(path)
                if r["book"] == book and r.get("label") == "MODELED" and str(r.get("session") or "") >= REVIEW_FROM),
               key=lambda x: (x[0], _made(x[1])))
    return [x for x in s if x[2] is not None]


def review(book: str, path: Path = LEDGER, today: str | None = None) -> dict:
    """Where ``book`` stands against its registered criteria. ``today`` (ISO date) only matters after EXTEND_UNTIL."""
    sample = [(d, x) for d, _, x in _sample(book, path)]
    n, late = len(sample), bool(today and today > EXTEND_UNTIL)
    if n >= REVIEW_N[book]:
        first = _verdict(book, sample[:REVIEW_N[book]], final=False)
        if first["state"].startswith("INCONCLUSIVE") and (n >= EXTEND_N[book] or late):
            return _verdict(book, sample[:EXTEND_N[book]], final=True)
        return first
    if late:
        return _verdict(book, sample, final=True) if n >= MIN_FINAL_N else \
            {"state": "NOT ESTABLISHED: too few trades by the final date", "n": n, "mean": None, "lower": None, "sessions": None}
    en, under = EARLY[book]
    early = n >= en and sum(x for _, x in sample[:en]) / en < under
    return {"state": "EARLY LOOK MET: pause for a decision (owner)" if early else "collecting", "n": n,
            "mean": sum(x for _, x in sample) / n if n else None, "lower": None, "sessions": len({d for d, _ in sample})}


def early(book: str, path: Path = LEDGER) -> dict:
    """The one early look of ``book`` (section 6: "at a fixed count, reading one fixed number"): the plain mean of the
    FIRST ``EARLY[book][0]`` trades of the registered sample, and nothing else.

    2026-12-15 (owner: "Evaluate the first 25 using the registered definition", "Do not substitute the approximate
    all-trades mean for that review"): ``review`` decides the same flag but returns the mean of EVERY counted trade
    while it collects, which is a different number as soon as a 26th trade exists. This returns the registered one,
    with the trades it was read from. ``due`` False until the sample holds the count: then no mean is given at all.
    ``awaiting``: trades made before the last of those read that the ledger wrote without market data and will price
    again; one of them priced later would enter the first trades and change the look."""
    en, under = EARLY[book]
    sample = _sample(book, path)
    out = {"book": book, "due": len(sample) >= en, "n": len(sample), "need": en, "under": under, "of": REVIEW_N[book]}
    if not out["due"]:
        return out
    first = sample[:en]
    last = (first[-1][0], _made(first[-1][1]))
    wait = sorted((r["id"] for r in rows(path) if r["book"] == book and str(r.get("session") or "") >= REVIEW_FROM
                   and (r.get("model") or {}).get("status") in ("no_data", "error")
                   and (str(r.get("session")), _made(r["id"])) < last), key=_made)
    mean = sum(x for _, _, x in first) / en
    return {**out, "mean": mean, "crossed": mean < under, "trades": [list(t) for t in first], "awaiting": wait}


def mismatch(book: str, path: Path = LEDGER, outside=(), today: str | None = None) -> dict | None:
    """The trades the review reads that the tested population never held, and the same sample without them.

    Owner 2026-12-08 (fade 480, JZ 2026-11-24): the registration's sample is "trades of sessions from 2026-11-23 on,
    labelled MODELED by the nightly ledger, in the order they were made" (exec_baseline_2026-11-21.md, section 6).
    Nothing in it makes a trade ineligible for the alert it was taken on, so a short taken after its stock's
    registered news event of the day (``exec_check.EVENT_NOTE``; the live rule skips such an alert since 2026-12-07)
    STAYS counted. The mismatch is said where the review is reported, and the sample without those trades is a
    diagnostic beside it: its count always, its average only once the review itself is read (a registered count or
    the final date), never earlier and never in place of the review. ``outside`` = the marked trade ids of the book.
    None when no read trade is marked."""
    v, out = review(book, path, today), set(outside or ())
    read = _sample(book, path)[:v["n"]]                  # the trades the review reads today, from the first
    ids = [i for _, i, _ in read if i in out]
    if not ids:
        return None
    rest = [x for _, i, x in read if i not in out]
    due = not v["state"].startswith(("collecting", "EARLY LOOK"))
    return {"ids": ids, "n": len(rest), "mean": sum(rest) / len(rest) if due and rest else None}


FEASIBILITY = "execution feasibility not established"
# Owner 2026-12-10: "Label execution-model costs precisely. Use 'net of modeled spread and delay; excludes listed fees,
# impact, and depth effects' where applicable. A quote-based price is not proof of a fill." What the model's figure
# holds (``exec_model``): it fills at the standing quote one second after the decision, so the spread is in its
# prices; a short's figure also takes off an ASSUMED 0.5% locate; a long's has no separate cost term. What it leaves
# out: regulatory and other listed fees, market impact, and any fill worse than the top of the book (depth).
COSTS = ("net of modeled spread and delay (shorts also net of an assumed 0.5% locate); excludes listed fees, impact, "
         "and depth effects; a quote-based price is not proof of a fill")


SSR_READS = Path("reports/ssr_limit")              # the single read of short-ssr-limit-v1 is stored here, once
SSR_READ_MAX = 2_000_000


def ssr_label(folder: Path = SSR_READS) -> str | None:
    """The registered label of the price-test class (``ssr_limit_read.label``) from the stored single read; None when
    no read is on file or the file cannot be used (hostile bytes: bounded, strictly parsed, never guessed)."""
    from sgt.fast import ssr_limit_read

    try:
        files = sorted(Path(folder).glob("read_*.json"))
        if not files or files[-1].stat().st_size > SSR_READ_MAX:
            return None
        rep = json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return ssr_limit_read.label(rep) if isinstance(rep, dict) else None


def line(path: Path = LEDGER, today: str | None = None, outside: dict | None = None,
         ssr_reads: Path = SSR_READS) -> str | None:
    """One line for the nightly summary: the forward sample only (trades from REVIEW_FROM); None while it is empty.
    ``outside`` = per book, the ids of trades marked outside the tested population (see ``mismatch``)."""
    s, parts, sens = summary(path, REVIEW_FROM), [], sensitivity(path, REVIEW_FROM)
    for book, name in BOOKS.items():
        b = s[book]
        if not b["trades"]:
            continue
        v = review(book, path, today)
        orig = f" (original record {b['original']:+.1%})" if b["original"] is not None else ""
        avg = f"{b['model']:+.1%} a trade at real quotes{orig}, {b['stress']:+.1%} with stops at the worst price of their " \
              "minute" if b["modeled"] else "none priced yet"
        # 2026-11-24: two labels on the counted trades (never part of the average or the review, see ``sensitivity``)
        k = sens[book]
        note = (f"; {k['thin']} filled against a quote smaller than the order (assumed filled in full at that quote)"
                if k["thin"] else "") + \
               (f"; {k['flips']} change{'s' if k['flips'] == 1 else ''} sign with a 5 s delay in place of 1 s (both "
                "kept as sensitivity, neither chosen)" if k["flips"] else "")
        m = mismatch(book, path, (outside or {}).get(book), today)
        if m:       # 2026-12-08: counted by the registration, outside the tested population; said here every night
            one = len(m["ids"]) == 1
            note += (f"; {len(m['ids'])} of the counted (#{', #'.join(str(i) for i in m['ids'])}) "
                     f"{'was' if one else 'were'} taken on an alert posted after the stock's registered event of the "
                     "day (a news alert, or an alert refused for borrow): outside the tested population, and skipped by "
                     "the live rule (since 12-07 after a news event, since 12-09 after a borrow refusal). Counted, as the "
                     f"registration defines the sample; without {'it' if one else 'them'} {m['n']} trade{'' if m['n'] == 1 else 's'}"
                     + (f" averaging {m['mean']:+.1%}" if m["mean"] is not None else "")
                     + " (a diagnostic, never the review)")
        parts.append(f"{name} {b['modeled']} of {REVIEW_N[book]} with no exclusion flag: {avg}{note}; "
                     f"{b['unresolved']} flagged (no listed shares or price test) and not counted; review: {v['state']}")
    # 2026-11-24: the ledger is written at 21:25 ET, after the 20:50 summary that shows this line, so the line is one
    # session behind the day's settled results beside it. It says which session it runs through.
    last = max((s[b]["span"][1] for b in BOOKS if s[b]["span"]), default=None)
    through = f", trades through {last[5:]}" if last else ""
    # Owner 2026-12-09: "Use 'execution feasibility not established' while broker approval, order feasibility, or
    # costs are unresolved." "Listed shares and a positive replay never establish an executable edge." The ledger's
    # registered name ("executable baseline": the trades with no exclusion flag) stays; the label says what it is not.
    # 2026-12-26: the registration of short-ssr-limit-v1 puts "a permanent label on this class in every report".
    lab = ssr_label(ssr_reads)
    if lab and parts:
        parts.append(f"price-test shorts (never counted above): {lab}")
    return f"executable baseline since {REVIEW_FROM[5:]}{through} (a model, not fills; {COSTS}; {FEASIBILITY}; a " \
        "research ledger, not stop protection): " + "; ".join(parts) if parts else None
