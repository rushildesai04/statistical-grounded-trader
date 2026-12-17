"""Additional checks before a scoreboard result is recommended (amendment ``scoreboard-rec-checks-v1``, 2026-12-17).

Definition, fixed before this file was written: docs/findings/amendment_scoreboard_recommendation_checks_2026-12-17.md
(owner, 2026-12-17: "Preserve the original registered calculations and verdicts. Store the additional checks
separately, with their definition and amendment date. They may withhold promotion; they must not rewrite an original
result.").

The registered test asks whether a challenger's SUM of results per session beat the live rule's. It answers that
correctly, and it does not say whether the sum moved because fewer / more dollars were at work (exposure) or because
the dollars sat on better trades (selection). These checks separate the two and keep the absolute result in view:

    C0  the registered verdict is "READY: beats the live rule"            (the registered result, unchanged)
    C1  selection value D = Rx - Rc: its lower bound is above 0           (a bound, at the registered alpha)
    C2  the challenger's own per-dollar result Rx is above 0              (a point estimate; its bound is shown)
    C3  the forward test of the rule itself (amendment F1) is decided and is not DROP      (a registered verdict)
    C4  chosen among the family read together: adjusted p below 0.05      (a bound across the family)

Rx = sum(w * net) / sum(w) for a sizing challenger (a skip, w = 0, is in neither sum), sum(net_x) / n for a same-size
one; Rc = the live rule's sum(net) / n on the same events. Bounds come from resampling whole sessions, the same draws
for both legs and for every challenger of the family. Nothing here is computed before the read, the read is saved
once, and no registered row is touched.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

AMENDMENT, AMENDED = "scoreboard-rec-checks-v1", "2026-12-17"
DEFINITION = "docs/findings/amendment_scoreboard_recommendation_checks_2026-12-17.md"
SAVED = "recommendation_checks.json"
SEED, N_BOOT = 20261106, 10_000                 # the scoreboard's own constants
FAMILY_ALPHA, ABS_ALPHA = 0.05, 0.05
DECIDE_N = 300                                  # the scoreboard's decision count (and F1's first)
BEATS = "READY: beats"
NOTHING = "no registered recommendation to check"
CHANGED = "withheld: recommended at the read; the registered verdict has changed since"
KEYS = {"evaluable", "reason", "sizing", "rx", "rc", "d", "d_lower", "rx_lower", "rc_lower", "p_adj", "family_size"}
LINE_MAX = 300                                  # the digest shows a research line only up to this length


@dataclass(frozen=True, slots=True)
class Leg:
    """One challenger at the read: ``frame`` has session, c (the live rule's net), x (the challenger's net, already
    times its size for a sizing challenger) and, for a sizing challenger only, w (the size)."""
    name: str
    source: str
    alpha: float
    frame: pd.DataFrame

    @property
    def family(self) -> str:
        return "fade" if self.source.startswith("fade_") else self.source


def not_evaluable(f: pd.DataFrame) -> str | None:
    """Why this challenger has no per-dollar result at all, or None. Resample-level instability is found later."""
    if f.session.nunique() < 2:
        return "fewer than two sessions"
    if not {"c", "x"} <= set(f):
        return "a result column is missing"
    cols = ["c", "x"] + (["w"] if "w" in f else [])
    v = f[cols].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    if not np.isfinite(v).all():
        return "a result or a size is not a finite number"
    if "w" in f:
        w = pd.to_numeric(f.w, errors="coerce").to_numpy(float)
        if (w < 0).any():
            return "a negative size"
        if w.sum() <= 0:
            return "zero exposure"
    return None


def _sums(f: pd.DataFrame, index: dict[str, int]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Per session: the challenger's dollars-times-result, its dollars, the live rule's result, the event count."""
    k = len(index)
    s = f.session.map(index).to_numpy(int)
    x, c = f.x.to_numpy(float), f.c.to_numpy(float)
    w = f.w.to_numpy(float) if "w" in f else np.ones(len(f))
    return (np.bincount(s, x, k), np.bincount(s, w, k), np.bincount(s, c, k), np.bincount(s, minlength=k).astype(float))


def compute(legs: list[Leg], n_boot: int = N_BOOT, seed: int = SEED) -> dict[str, dict]:
    """The numbers of the checks for every leg (C1, C2 and C4; C0 and C3 are verdicts looked up by ``outcome``).

    Whole sessions are resampled; within a family one set of draws serves both legs of every comparison (paired)
    and every challenger (so the maximum over the family keeps their dependence). Ratios are recomputed inside each
    resample. A family is resampled over its own sessions, so one family's numbers do not depend on whether
    another family is in the read.
    """
    out: dict[str, dict] = {}
    for fam in sorted({leg.family for leg in legs}):
        members = [leg for leg in legs if leg.family == fam]
        sessions = sorted({str(s) for leg in members for s in leg.frame.session.astype(str)})
        index = {s: i for i, s in enumerate(sessions)}
        k = max(len(sessions), 1)
        pick = np.random.default_rng(seed).integers(0, k, size=(n_boot, k))
        boot: dict[str, np.ndarray] = {}
        for leg in members:
            f = leg.frame.assign(session=leg.frame.session.astype(str))
            r: dict = {"source": leg.source, "family": fam, "alpha": leg.alpha, "n": int(len(f)),
                       "sessions": int(f.session.nunique()), "sizing": "w" in f, "evaluable": False, "reason": None,
                       "exposure": None, "rx": None, "rc": None, "d": None, "d_lower": None, "rx_lower": None,
                       "rc_lower": None, "se": None, "t": None, "p_adj": None, "family_size": None}
            r["reason"] = not_evaluable(f)
            if r["reason"] is None:
                num, den, c, n = _sums(f, index)
                den_b, n_b = den[pick].sum(1), n[pick].sum(1)
                if (den_b <= 0).any() or (n_b <= 0).any():
                    r["reason"] = "its exposure is missing from at least one resample (too few sessions carry it)"
                else:
                    rx_b, rc_b = num[pick].sum(1) / den_b, c[pick].sum(1) / n_b
                    d_b = rx_b - rc_b
                    rx, rc = float(num.sum() / den.sum()), float(c.sum() / n.sum())
                    se = float(d_b.std())
                    r.update(evaluable=True, exposure=float(den.sum()), rx=rx, rc=rc, d=rx - rc,
                             d_lower=float(np.quantile(d_b, leg.alpha)), rx_lower=float(np.quantile(rx_b, ABS_ALPHA)),
                             rc_lower=float(np.quantile(rc_b, ABS_ALPHA)), se=se, t=(rx - rc) / se if se > 0 else None)
                    if se > 0:
                        boot[leg.name] = (d_b - (rx - rc)) / se
            out[leg.name] = r
        if boot:
            tmax = np.max(np.stack(list(boot.values())), axis=0)
            for name in boot:
                out[name]["p_adj"] = float((tmax >= out[name]["t"]).mean())
                out[name]["family_size"] = len(boot)
    return out


def f1_state(path: Path) -> str:
    """The verdict of the forward test of the rule itself (amendment F1), LOOKED UP from what the forward record
    wrote at its own decision points (``alert_fade_forward.decisions``: the first finished month-end with 300 or
    more trades and, after a "continue", the first with 600 or more). Nothing is re-derived here.

    "KEEP", "DROP", "continue to 600" (F1 is extended: not decided), "not decided" (no month-end has 300 trades
    yet), or "unknown": the file cannot be read, or a month-end has 300 trades and the record states no verdict
    (written by a version from before 2026-12-17, or damaged). Only "KEEP" lets C3 hold."""
    try:
        doc = json.loads(Path(path).read_text())
        reached = any(int(m["n"]) >= DECIDE_N for m in doc["months"].values())
        said = doc.get("decisions")
        if said is None or said == {}:
            return "unknown" if reached else "not decided"
        verdicts = [str(said[m]) for m in sorted(said)]
        if not reached or not all(isinstance(v, str) for v in said.values()):
            return "unknown"
        if any(v.startswith("DROP") for v in verdicts):
            return "DROP"
        if verdicts[-1].startswith("KEEP"):
            return "KEEP"
        return "continue to 600" if verdicts[-1].startswith("continue") else "unknown"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "unknown"


def _pc(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.2%}"


def absolute(r: dict) -> str:
    """The fixed wording of the absolute result (C2's point estimate beside its bound)."""
    if not r.get("evaluable"):
        return "per-dollar result not evaluable"
    if r["rx"] <= 0:
        return f"loses per dollar ({_pc(r['rx'])})"
    if r["rx_lower"] > 0:
        return f"per-dollar result above zero ({_pc(r['rx'])}), lower bound above zero ({_pc(r['rx_lower'])})"
    return (f"per-dollar result above zero on the point estimate ({_pc(r['rx'])}); not established "
            f"(lower bound {_pc(r['rx_lower'])})")


def outcome(status: str, r: dict | None, f1: str) -> dict:
    """The recommendation for one challenger: {"recommended", "short" (<= 80 characters, for the page), "text"}.
    ``status`` is the registered verdict of the saved read; it is read here and never changed."""
    def out(rec: bool, short: str, text: str) -> dict:
        return {"recommended": rec, "short": short[:80], "text": text}

    if not str(status).startswith(BEATS):
        return out(False, NOTHING, "the registered verdict is not a recommendation")
    if r is None:
        return out(False, "withheld: not in the saved read", "withheld: not in the saved read; decided separately (owner)")
    if not r["evaluable"]:
        return out(False, "withheld: per-dollar result not evaluable", f"withheld: not evaluable ({r['reason']})")
    if not r["d_lower"] > 0:
        why = "the registered gain is not separated from a change of exposure" if r["sizing"] else \
            "its gain over the live rule is not shown per dollar"
        return out(False, "withheld: selection value not shown",
                   f"withheld: selection value not shown ({why}; per dollar {_pc(r['d'])}, bound "
                   f"{_pc(r['d_lower'])}); {absolute(r)}")
    if not r["rx"] > 0:
        return out(False, "withheld: beats the live rule and still loses per dollar",
                   f"withheld: beats the live rule and still loses per dollar ({_pc(r['rx'])} against {_pc(r['rc'])})")
    if f1 != "KEEP":
        short = {"DROP": "withheld: the forward test dropped the rule (F1)",
                 "continue to 600": "withheld, pending: the forward test (F1) continues to 600 trades",
                 "not decided": "withheld, pending: the forward test (F1) is not decided"}.get(
                     f1, "withheld: the forward test's verdict (F1) could not be read")
        return out(False, short, f"{short}; {absolute(r)}")
    if r["p_adj"] is None or not r["p_adj"] < FAMILY_ALPHA:
        p = "n/a" if r["p_adj"] is None else f"{r['p_adj']:.3f}"
        return out(False, "withheld: not separated from the best of the family by chance",
                   f"withheld: not separated from the best of {r['family_size']} read together (adjusted p {p}); "
                   f"{absolute(r)}")
    return out(True, "recommended after the checks (paper; owner decision)",
               f"recommended (paper; owner decision): selection value {_pc(r['d'])} per dollar (bound "
               f"{_pc(r['d_lower'])}, adjusted p {r['p_adj']:.3f}); {absolute(r)}")


def load(path: Path) -> tuple[dict | None, str | None]:
    """(the saved read, None), (None, None) when there is none yet, (None, why) when the file cannot be used."""
    if not Path(path).exists():
        return None, None
    try:
        doc = json.loads(Path(path).read_text())
        if doc["amendment"] != AMENDMENT or not isinstance(doc["checks"], dict) or not isinstance(doc["rows"], list) \
                or not isinstance(doc["read_on"], str) or not isinstance(doc.get("not_in_read", []), list) \
                or not all(isinstance(r, dict) and "challenger" in r for r in doc["rows"]) \
                or not all(isinstance(r, dict) and KEYS <= set(r) for r in doc["checks"].values()):
            raise ValueError("not a saved read of this amendment")
        return doc, None
    except (OSError, ValueError, KeyError, TypeError) as e:
        return None, f"the saved read cannot be used ({type(e).__name__})"


def save_once(path: Path, doc: dict) -> bool:
    """Write the saved read; never replaces a file that is there (exclusive create, then an atomic rename)."""
    path = Path(path)
    if path.exists():
        return False
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")   # its own name: two writers never share a draft
    tmp.write_text(json.dumps(doc, indent=2))
    try:
        os.link(tmp, path)                      # fails if ``path`` appeared meanwhile: the first read stays
    except FileExistsError:
        return False
    finally:
        tmp.unlink(missing_ok=True)
    return True


def read_now(legs: list[Leg], rows: list[dict], asof: str) -> dict | None:
    """The saved read for tonight, or None when no fade challenger has reached the decision count. The count is
    the registered row's own (``rows``); only the challengers at or above it are read; the registered rows of the
    night are stored beside the checks, unchanged."""
    at = {str(r["challenger"]) for r in rows if isinstance(r.get("n"), int) and r["n"] >= DECIDE_N}
    ready = [leg for leg in legs if leg.name in at]
    if not any(leg.family == "fade" for leg in ready):
        return None
    return {"amendment": AMENDMENT, "amended": AMENDED, "definition": DEFINITION, "read_on": asof,
            "constants": {"seed": SEED, "resamples": N_BOOT, "family_alpha": FAMILY_ALPHA, "absolute_alpha": ABS_ALPHA,
                          "decide_n": DECIDE_N},
            "rows": rows, "checks": compute(ready),
            "not_in_read": sorted(leg.name for leg in legs if leg.name not in at)}


def outcomes(doc: dict, f1: str) -> dict[str, dict]:
    """Per challenger of the saved read's registered rows: the recommendation, from the SAVED verdict and checks."""
    return {str(r["challenger"]): outcome(str(r.get("status", "")), doc["checks"].get(r["challenger"]), f1)
            for r in doc["rows"]}


def tonight(rows: list[dict], doc: dict | None, problem: str | None, f1: str) -> dict[str, dict]:
    """What the page and the nightly line say beside TONIGHT's registered rows: one entry for every challenger whose
    registered verdict read "beats" in the saved read or reads "beats" tonight, so that a registered "beats" is
    never shown alone. Tonight's rows are read here and never changed."""
    def held(short: str) -> dict:
        return {"recommended": False, "short": short[:80], "text": short}

    saved = outcomes(doc, f1) if doc else {}
    out: dict[str, dict] = {}
    for row in rows:
        k, beats = str(row.get("challenger")), str(row.get("status", "")).startswith(BEATS)
        o = saved.get(k)
        if problem:
            if beats:
                out[k] = held("withheld: the saved read of the additional checks cannot be used")
        elif doc is None:
            if beats:
                out[k] = held("withheld, pending: the additional checks are not read yet")
        elif o is not None and o["short"] != NOTHING:
            # recommended at the read, and the registered row no longer reads "beats": both are said, and it is
            # not put forward tonight (the page, the line and the counts agree)
            out[k] = o if beats or not o["recommended"] else {
                "recommended": False, "short": CHANGED,
                "text": f"{CHANGED} (tonight: {row.get('status')}); at the read: {o['text']}"}
        elif beats:
            out[k] = held("withheld: not in the saved read (decided separately, owner)"
                          if o is None or k in doc.get("not_in_read", [])
                          else f"withheld: the saved read ({doc['read_on']}) did not read \"beats\"")
    return out


def summary(rows: list[dict], doc: dict | None, problem: str | None, f1: str, short: bool = False) -> str | None:
    """What is appended to the nightly line: None when nothing reads "beats" tonight or in the saved read."""
    res = tonight(rows, doc, problem, f1)
    if not res:
        return None
    if problem:
        return f"additional checks ({AMENDED}): {problem}; nothing is recommended"
    ok = sorted((k for k, v in res.items() if v["recommended"]),
                key=lambda k: (doc["checks"][k]["p_adj"] if doc and k in doc["checks"] else 1.0, k))
    held = sorted(k for k, v in res.items() if not v["recommended"])
    line = f"after the {AMENDED} checks" + (f" (read {doc['read_on']})" if doc else "") + ": " + \
        ("recommended (paper; owner decision): " + ", ".join(ok) if ok else "none recommended")
    if held and short:
        line += f"; withheld: {len(held)} (see the scoreboard)"
    elif held:
        line += "; withheld: " + ", ".join(f"{k} ({res[k]['short'].split(': ', 1)[-1]})" for k in held)
    return line


def markdown(rows: list[dict], doc: dict | None, problem: str | None, f1: str) -> str:
    """The separate section of the scoreboard page: the saved checks under the amendment's name and date."""
    head = [f"## Additional recommendation checks (amendment {AMENDMENT}, {AMENDED})", "",
            f"Definition: {DEFINITION}. They may withhold a recommendation; the registered table above is unchanged.", ""]
    now = tonight(rows, doc, problem, f1)
    if problem:
        return "\n".join(head + [f"**{problem}; nothing is recommended.**", ""])
    if doc is None:
        return "\n".join(head + [f"Not read yet: computed once, on the first night a fade challenger has {DECIDE_N} "
                                 "events. Nothing of these checks is computed before that."]
                         + [f"- {k}: {v['text']}" for k, v in sorted(now.items())] + [""])
    res = outcomes(doc, f1)
    lines = head + [f"Read once on {doc['read_on']} and saved. Forward test of the rule itself (F1): {f1}.", "",
                    "| challenger | registered verdict (saved read) | live rule per dollar [bound] | challenger per "
                    "dollar [bound] | selection value per dollar [bound at its alpha] | adjusted p (family) | outcome |",
                    "|---|---|---|---|---|---|---|"]
    for row in doc["rows"]:
        k = str(row["challenger"])
        r = doc["checks"].get(k)
        text = now[k]["text"] if k in now else res[k]["text"]
        if r is None or not r["evaluable"]:
            if r is None and k not in now:
                text = "not in the saved read"
            lines.append(f"| {k} | {row.get('status')} | - | - | - | - | {text} |")
            continue
        p = "-" if r["p_adj"] is None else f"{r['p_adj']:.3f} ({r['family_size']})"
        lines.append(f"| {k} | {row.get('status')} | {_pc(r['rc'])} [{_pc(r['rc_lower'])}] | {_pc(r['rx'])} "
                     f"[{_pc(r['rx_lower'])}] | {_pc(r['d'])} [{_pc(r['d_lower'])}] | {p} | {text} |")
    late = sorted(k for k in now if k not in res)
    lines += [f"| {k} | (not a row of the saved read) | - | - | - | - | {now[k]['text']} |" for k in late]
    if doc.get("not_in_read"):
        lines += ["", "Not in the saved read (below the decision count that night; decided separately, owner): "
                  + ", ".join(doc["not_in_read"]) + "."]
    return "\n".join(lines) + "\n"
