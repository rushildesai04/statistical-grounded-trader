"""The forward record reported by exclusion flag, ONCE, at amendment F1's decision point.

Definition: ``docs/findings/clarification_forward_borrow_split_2026-11-25.md`` (points C1 to C8, section 3a, and
extension E1 in section 3b), accepted by the owner on 2026-12-16. This module is the pure part: the label of one
alert from the stored stock-loan lists, the rows, the tables and the wording. ``scripts/forward_split.py`` does the
reading and decides whether the read is due. Nothing here knows a threshold, and nothing here has a verdict.

What a label is: a fact about one broker's list shortly before the alert. "No shares listed at IBKR" is never
"impossible to borrow". No position size is constructed for an alert the book did not take.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from sgt.fast import borrow

RULE = "forward-split-v1 2026-12-16"
START = "2026-11-23"                           # D begins here; earlier sessions are development data, in their own table
DECIDE_N = 300                                 # amendment F1: the first finished month with this many forward trades
LISTED, ZERO, ABSENT, UNKNOWN = "SHARES LISTED", "ZERO LISTED", "NOT ON THE LIST", "UNKNOWN"
LABELS = (LISTED, ZERO, ABSENT, UNKNOWN)
NO_LIST = "no list stored for the session"
TOO_OLD = "the last list is older than the age rule"
UNREADABLE = "the stored file cannot be read"
CAUSES = (NO_LIST, TOO_OLD, UNREADABLE)
PT_YES, PT_NO, PT_UNDET = "under the price test", "not under the price test", "price test undetermined"
PT = (PT_YES, PT_NO, PT_UNDET)
R_NEITHER, R_PT, R_ZERO, R_ABSENT, R_BOTH, R_UNKNOWN = (
    "neither (shares listed, not under the price test)", "price test only", "zero listed only",
    "not on the list only", "both (price test and no shares listed)", "unknown")
ROWS = (R_NEITHER, R_PT, R_ZERO, R_ABSENT, R_BOTH, R_UNKNOWN)
FLAGGED = (R_PT, R_ZERO, R_ABSENT, R_BOTH)
G_CALM, G_MID, G_JUMPY, G_UNKNOWN = "UNDER CALM", "CALM TO UNDER M", "M AND ABOVE", "UNKNOWN"
GROUPS = (G_CALM, G_MID, G_JUMPY, G_UNKNOWN)
ENOUGH, TOO_FEW, NOT_ASSESSABLE = "ENOUGH", "TOO FEW", "NOT ASSESSABLE"
MIN_JUMPY = 30                                 # E1: a row with fewer alerts in M AND ABOVE gives its counts only
MAX_RETRY_SHARE = 0.02                         # more failed requests than this share of the alerts: not read that night
MAX_FILES = 4                                  # stored lists opened for one alert, newest first
NAME_SLACK = timedelta(seconds=90)             # a file is named by its stamp's minute; a larger gap is a bad file


def due(summary: dict) -> tuple[str, str] | None:
    """F1's decision point, from the forward record's own published month counts: the first FINISHED month whose
    cumulative count is ``DECIDE_N`` or more -> (month, last session counted). None = not due. A malformed summary is
    "not due": the read never starts on a guess."""
    months = summary.get("months") if isinstance(summary, dict) else None
    if not isinstance(months, dict):
        return None
    for m in sorted(k for k in months if isinstance(k, str)):
        v = months[m]
        if not isinstance(v, dict):
            continue
        n, through = v.get("n"), v.get("through")
        if isinstance(n, int) and not isinstance(n, bool) and n >= DECIDE_N and isinstance(through, str) and through:
            return m, through
    return None


def _stored(root: Path, posted: datetime) -> list[tuple[datetime, Path]]:
    """The stored lists whose name (the stamp's minute, UTC) is at or before the posting, newest first; the
    posting's day and the day before."""
    out = []
    for d in (posted.date(), posted.date() - timedelta(days=1)):
        folder = root / f"{d:%Y%m%d}"
        if not folder.is_dir():
            continue
        for p in folder.glob("*.parquet"):
            s = p.stem
            if len(s) == 4 and s.isdigit() and int(s[:2]) < 24 and int(s[2:]) < 60:
                at = datetime(d.year, d.month, d.day, int(s[:2]), int(s[2:]), tzinfo=timezone.utc)
                if at <= posted:
                    out.append((at, p))
    return sorted(out, reverse=True)


def _read(path: Path, cache: dict) -> tuple[datetime, datetime | None, pd.DataFrame] | None:
    """One stored list: (its own stamp, when it was received or None, rows by symbol). None = cannot be read: a
    missing column, an empty file, a stamp with no zone, anything that raises."""
    if path not in cache:
        got = None
        try:
            df = pd.read_parquet(path)
            if len(df) and {"symbol", "avail", "snap"} <= set(df.columns):
                snap = datetime.fromisoformat(str(df.snap.iloc[0]))
                rec = None
                if "received" in df.columns and isinstance(df.received.iloc[0], str) and df.received.iloc[0]:
                    rec = datetime.fromisoformat(df.received.iloc[0])
                    rec = rec if rec.tzinfo is not None else None
                if snap.tzinfo is not None:
                    rows = df.drop_duplicates("symbol").set_index("symbol")
                    got = (snap.astimezone(timezone.utc), rec, rows)
        except Exception:  # noqa: BLE001 - a stored file that cannot be read is a label (UNKNOWN), never a crash
            got = None
        cache[path] = got
    return cache[path]


def listing(root: Path, symbol: str, posted: datetime, cache: dict) -> dict:
    """C1 / C2: the label of one alert from the last stored list stamped at or before its posting time, under the
    bot's own age rule (``borrow.STALE``). A file that cannot be read is UNKNOWN: an older list is never used in its
    place."""
    posted = posted.astimezone(timezone.utc)
    stored = _stored(root, posted)
    if not stored:
        return {"label": UNKNOWN, "why": NO_LIST}
    for at, path in stored[:MAX_FILES]:
        got = _read(path, cache)
        if got is None or abs(got[0] - at) > NAME_SLACK:
            return {"label": UNKNOWN, "why": UNREADABLE, "list": f"{path.parent.name}/{path.name}"}
        snap, received, rows = got
        if snap > posted:                       # stamped later inside the posting's own minute: the one before it
            continue
        if posted - snap > borrow.STALE:
            return {"label": UNKNOWN, "why": TOO_OLD, "list": f"{path.parent.name}/{path.name}"}
        out = {"list": f"{path.parent.name}/{path.name}", "snap": snap.isoformat(),
               "received_after_posting": bool(received is not None and received.astimezone(timezone.utc) > posted)}
        if symbol not in rows.index:
            return {**out, "label": ABSENT, "why": None}
        avail = pd.to_numeric(rows.avail.get(symbol), errors="coerce")
        if not (isinstance(avail, (int, float, np.integer, np.floating)) and math.isfinite(float(avail))):
            return {"label": UNKNOWN, "why": UNREADABLE, "list": out["list"]}
        if float(avail) <= 0:
            return {**out, "label": ZERO, "why": None, "avail": 0.0}
        fee = pd.to_numeric(rows.fee.get(symbol), errors="coerce") if "fee" in rows.columns else float("nan")
        return {**out, "label": LISTED, "why": None, "avail": float(avail),
                "fee": float(fee) if math.isfinite(float(fee)) else None}
    return {"label": UNKNOWN, "why": NO_LIST}


def price_test(flag: object) -> str:
    return PT_YES if flag is True else PT_NO if flag is False else PT_UNDET


def row_of(pt: str, label: str) -> str:
    """Exactly one row for every alert. Missing data (no list, or a price test that could not be determined) is its
    own row and is on neither side of the headline."""
    if label == UNKNOWN or pt == PT_UNDET:
        return R_UNKNOWN
    if pt == PT_YES:
        return R_PT if label == LISTED else R_BOTH
    return {LISTED: R_NEITHER, ZERO: R_ZERO, ABSENT: R_ABSENT}[label]


def group(sigma: np.ndarray, calm: float, m: float) -> np.ndarray:
    """E1: the registered volatility group of each alert (the shadow's own stored sigma; the registered cut points)."""
    known = np.isfinite(sigma) & (sigma > 0)
    return np.where(~known, G_UNKNOWN, np.where(sigma < calm, G_CALM, np.where(sigma < m, G_MID, G_JUMPY)))


def stats(x: pd.DataFrame) -> dict:
    """Count, mean of the forward record's own net, its plain standard error, share won, sessions. Trades of one day
    move together: the standard error is a description, not a test."""
    n = int(len(x))
    if not n:
        return {"n": 0, "mean": None, "se": None, "won": None, "sessions": 0}
    net = x.net.to_numpy(float)
    return {"n": n, "mean": float(net.mean()), "se": float(net.std(ddof=1) / math.sqrt(n)) if n > 1 else None,
            "won": float((net > 0).mean()), "sessions": int(x.session.nunique())}


def vol(x: pd.DataFrame, calm: float, m: float) -> dict:
    """E1 on one row: the count in each volatility group and the two registered statistics. A row with fewer than
    ``MIN_JUMPY`` alerts in M AND ABOVE gives its counts only."""
    g = group(x.sigma.to_numpy(float), calm, m) if len(x) else np.array([], dtype=object)
    out = {"groups": {name: int((g == name).sum()) for name in GROUPS}, "too_small": True, "vol_up": None,
           "calm_skip": None}
    if out["groups"][G_JUMPY] < MIN_JUMPY:
        return out
    net, up, keep = x.net.to_numpy(float), x.w_up.to_numpy(float), x.w_calm.to_numpy(float) > 0
    out["too_small"] = False
    out["vol_up"] = float((up * net).sum() / up.sum() - net.mean()) if up.sum() > 0 else None
    out["calm_skip"] = float(net[keep].mean() - net.mean()) if keep.any() else None
    return out


def diagnostic(x: pd.DataFrame) -> np.ndarray:
    """The "too few shares" reading, on SHARES LISTED rows only: assessable only for an alert the book took, against
    the trade's own recorded size. For any other alert it is NOT ASSESSABLE: no size is constructed."""
    size, avail = x["size"].to_numpy(float), x.avail.to_numpy(float)
    ok = x.taken.to_numpy(bool) & np.isfinite(size) & (size > 0) & np.isfinite(avail)
    return np.where(~ok, NOT_ASSESSABLE, np.where(avail >= size, ENOUGH, TOO_FEW))


def table(ev: pd.DataFrame, calm: float, m: float) -> dict:
    """The whole report of one period. ``ev``: one line an alert with symbol, session, net, pt, label, why, sigma,
    w_up, w_calm, avail, fee, stamp, taken, size, received_after_posting. Every count adds up to ``alerts``."""
    ev = ev.assign(row=[row_of(p, lab) for p, lab in zip(ev.pt, ev.label, strict=True)])
    rows = {r: {**stats(ev[ev.row == r]), "volatility": vol(ev[ev.row == r], calm, m)} for r in ROWS}
    listed = ev[ev.label == LISTED]
    fee = listed.fee.astype(float).dropna()
    stamp = ev.stamp.to_numpy(float)
    has = np.isfinite(stamp)
    known = (ev.label != UNKNOWN).to_numpy()
    agree = has & known & ((stamp > 0) == (ev.label == LISTED).to_numpy())
    diag = diagnostic(listed) if len(listed) else np.array([], dtype=object)
    res = {
        "alerts": int(len(ev)), "sessions": int(ev.session.nunique()),
        "headline": {"no exclusion flag": stats(ev[ev.row == R_NEITHER]),
                     "any exclusion flag": stats(ev[ev.row.isin(FLAGGED)]),
                     "unknown (on neither side)": stats(ev[ev.row == R_UNKNOWN])},
        "rows": rows,
        "grid": {p: {lab: stats(ev[(ev.pt == p) & (ev.label == lab)]) for lab in LABELS} for p in PT},
        "shares_listed_any_price_test": stats(listed),
        "all_alerts": {**stats(ev), "volatility": vol(ev, calm, m)},
        "unknown_causes": {**{c: int(((ev.label == UNKNOWN) & (ev.why == c)).sum()) for c in CAUSES},
                           "price test undetermined, listing known": int(((ev.pt == PT_UNDET) & known).sum())},
        "fee_of_shares_listed": {"with_a_fee": int(len(fee)), "no_fee_published": int(len(listed) - len(fee)),
                                 "q25": float(fee.quantile(0.25)) if len(fee) else None,
                                 "median": float(fee.median()) if len(fee) else None,
                                 "q75": float(fee.quantile(0.75)) if len(fee) else None},
        "too_few_diagnostic": {v: stats(listed[diag == v]) for v in (ENOUGH, TOO_FEW, NOT_ASSESSABLE)},
        "bot_stamp_beside_the_list": {"no stamp": int((~has).sum()), "stamp, list unknown": int((has & ~known).sum()),
                                      "agree": int(agree.sum()),
                                      "disagree (counted, not resolved)": int((has & known & ~agree).sum())},
        "lists_received_after_the_posting": int(ev.received_after_posting.fillna(False).astype(bool).sum()),
    }
    res["first_lines"] = first_lines(res)
    return res


def first_lines(res: dict) -> list[str]:
    """What the reader must see before any figure (section 3a, missingness; E1, the too-small line)."""
    out = []
    rows = res["rows"]
    if res["alerts"] and rows[R_UNKNOWN]["n"] == max(rows[r]["n"] for r in ROWS) and rows[R_UNKNOWN]["n"] > 0:
        out.append("UNKNOWN is the largest row: the split describes a minority of the alerts.")
    v = rows[R_NEITHER]["volatility"]
    if v["too_small"]:
        out.append(f"The headline row holds {v['groups'][G_JUMPY]} alerts in M AND ABOVE (fewer than {MIN_JUMPY}): "
                   "too small to read for the volatility challengers; counts only.")
    return out


def _pct(x: float | None, places: int = 2) -> str:
    return "n/a" if x is None else f"{x:+.{places}%}"


def _stat_cells(s: dict) -> str:
    se = "n/a" if s["se"] is None else f"{s['se'] * 100:.2f}"
    won = "n/a" if s["won"] is None else f"{s['won']:.0%}"
    return f"{s['n']} | {_pct(s['mean'])} | {se} | {won} | {s['sessions']}"


def render(doc: dict) -> str:
    """The report as text. Row order and wording are fixed here, before any number exists (section 3a, "No
    selection")."""
    out = [f"# Forward record by exclusion flag ({doc['rule']})", "",
           f"Read once, at amendment F1's decision point: month {doc['month']}, sessions {START} to {doc['through']}. "
           f"F1's own status on its record at that point: {doc['f1_status']}.",
           "The figure in every row is the forward record's own net (its registered rule, bar prices). A label is a "
           "fact about IBKR's list shortly before the alert; no row is called impossible to borrow. The split has no "
           "verdict of its own and changes neither F1's decision nor the volatility challengers'.", ""]
    for name, key in (("Sessions from 2026-11-23 (D)", "d"), ("Sessions before 2026-11-23 (development data, read "
                                                               "before; its own denominator)", "development")):
        t = doc[key]
        out += [f"## {name}: {t['alerts']} alerts, {t['sessions']} sessions", ""]
        out += [f"**{line}**" for line in t["first_lines"]] + ([""] if t["first_lines"] else [])
        out += ["| Headline | alerts | mean net | standard error (points) | won | sessions |", "|---|---|---|---|---|---|"]
        out += [f"| {k} | {_stat_cells(v)} |" for k, v in t["headline"].items()]
        out += ["", "| Row | alerts | mean net | standard error (points) | won | sessions |", "|---|---|---|---|---|---|"]
        out += [f"| {r} | {_stat_cells(t['rows'][r])} |" for r in ROWS]
        out += [f"| all alerts of this table | {_stat_cells(t['all_alerts'])} |", "",
                "| Price test \\ listing | " + " | ".join(LABELS) + " |", "|---|" + "---|" * len(LABELS)]
        out += [f"| {p} | " + " | ".join(f"{t['grid'][p][lab]['n']} ({_pct(t['grid'][p][lab]['mean'])})"
                                         for lab in LABELS) + " |" for p in PT]
        out += ["", "Volatility group (extension E1): alerts in each group, and the two registered statistics "
                    f"(shown only where the row holds {MIN_JUMPY} or more alerts in M AND ABOVE).", "",
                "| Row | " + " | ".join(GROUPS) + " | vol up minus equal, per dollar | calm skip kept minus all |",
                "|---|" + "---|" * (len(GROUPS) + 2)]
        for r in (*ROWS, "all alerts of this table"):
            v = (t["rows"][r] if r in t["rows"] else t["all_alerts"])["volatility"]
            two = ("counts only | counts only" if v["too_small"] else
                   f"{_pct(v['vol_up'])} | {_pct(v['calm_skip'])}")
            out.append(f"| {r} | " + " | ".join(str(v["groups"][g]) for g in GROUPS) + f" | {two} |")
        c, f, b = t["unknown_causes"], t["fee_of_shares_listed"], t["bot_stamp_beside_the_list"]
        out += ["", "UNKNOWN, by cause: " + "; ".join(f"{k} {v}" for k, v in c.items()) + ".",
                f"SHARES LISTED, any price-test state: {t['shares_listed_any_price_test']['n']} alerts, mean net "
                f"{_pct(t['shares_listed_any_price_test']['mean'])}.",
                "Listed annual fee of the SHARES LISTED alerts (described, not banded): "
                + (f"median {f['median']:.1f}%, quartiles {f['q25']:.1f}% and {f['q75']:.1f}% ({f['with_a_fee']} with a "
                   f"fee, {f['no_fee_published']} without)." if f["median"] is not None else
                   f"none published ({f['no_fee_published']} without a fee)."),
                "\"Too few shares\" (diagnostic only, SHARES LISTED alerts): "
                + "; ".join(f"{k} {v['n']} ({_pct(v['mean'])})" for k, v in t["too_few_diagnostic"].items()) + ".",
                "The bot's own stamp beside the list: " + "; ".join(f"{k} {v}" for k, v in b.items()) + ".",
                f"Lists that were stamped before the posting but received after it: {t['lists_received_after_the_posting']}.",
                ""]
    out += ["## Beside D", ""] + [f"- {k}: {v}" for k, v in doc["beside"].items()] + [""]
    out += ["## What follows from it", ""] + [f"- {line}" for line in doc["informs"]] + [""]
    out += ["## What this split speaks to (fixed wording, point C7)", "",
            "It speaks to ONE thing: whether shares were listed for loan at one broker shortly before the alert, and "
            "whether the stock was under the price test at the entry. It does not speak to what an intraday locate "
            "would have cost (a listed annual fee is an indicative rate, not a locate quote), to financing on a "
            "carried position, or to displayed size, halts or a broker's approval.",
            "The development table is in the forward record's own net. The figures published for those sessions on "
            "2026-11-21 (no flag -5.20% on 37 alerts, flagged +6.21% on 36) were the execution model's nets under the "
            "bot's zero-only stamp: a different unit and a different listing source, never compared row by row.", ""]
    return "\n".join(out)


def informs(f1_status: str, d: dict) -> list[str]:
    """C8 and E1: the only two things the split is allowed to say, each a fixed sentence."""
    listed, head = d["shares_listed_any_price_test"], d["rows"][R_NEITHER]
    out = []
    if f1_status.startswith("KEEP") and listed["n"] and listed["mean"] is not None and listed["mean"] <= 0:
        out.append("F1 reads KEEP and the SHARES LISTED alerts are at or under zero: the record's result does not "
                   "sit in alerts with shares listed. This comes before anything else that follows from the KEEP.")
    elif f1_status.startswith("KEEP"):
        out.append("F1 reads KEEP and the SHARES LISTED alerts are above zero.")
    else:
        out.append(f"F1 does not read KEEP ({f1_status}): the split is recorded and changes nothing.")
    v = head["volatility"]
    if v["too_small"]:
        out.append("Volatility challengers: the headline row is too small to read; nothing is said about them here.")
    else:
        for name, key in (("vol up", "vol_up"), ("calm skip", "calm_skip")):
            if v[key] is not None and v[key] <= 0:
                out.append(f"If `{name}` reads as ahead at its own 300-alert decision: its statistic on the headline "
                           f"row is {_pct(v[key])}, at or below zero. The lead does not sit in alerts a real account "
                           "could have sold. This comes before anything else that follows from that decision.")
            else:
                out.append(f"`{name}` on the headline row: {_pct(v[key])}. No verdict here; its own registration decides.")
    return out


def summary_line(doc: dict) -> str:
    """One line for the nightly report, from the day the read exists. No verdict."""
    h = doc["d"]["headline"]
    a, b, c = h["no exclusion flag"], h["any exclusion flag"], h["unknown (on neither side)"]
    return (f"forward record by exclusion flag (read once, month {doc['month']}): no flag {a['n']} alerts "
            f"{_pct(a['mean'])}, any flag {b['n']} {_pct(b['mean'])}, unknown {c['n']} {_pct(c['mean'])}; "
            "a description with no verdict; full table on the runner, reports/forward_split/report.md")[:300]
