"""Learning scoreboard: every shadow challenger vs the live rule on forward trades (owner 2026-11-06: "keep making it
more intelligent, not stagnant").

    python scripts/learning_report.py          # nightly on the runner, after the shadow jobs

Reads each shadow's per-event file, computes the paired per-session difference vs the champion with a session
bootstrap at that study's pre-registered alpha, and marks a challenger READY when forward n reaches the decision point.
Writes reports/learning/scoreboard.md (+ .json) and a one-line summary the nightly digest shows. Promotion is never
automatic: a READY + beats line is a recommendation that needs the owner's OK and a prereg amendment.

2026-12-17 (owner brief #64; a departure from the registrations, corrected): three sizing registrations (time of day,
confidence, price) recommend only when the paired bound is above 0 AND "the forward mean weight is within 0.9-1.1".
The scoreboard tested the bound alone. ``Source.mean_w`` now carries that registered range, the mean size is shown
for every sizing row, and a sizing challenger whose bound passes with a mean size outside its range is marked
"READY: not a recommendation", never "beats". Sources whose registration names no such range are unchanged.

2026-12-17, amendment ``scoreboard-rec-checks-v1`` (owner: "Proceed with B"; definition in
docs/findings/amendment_scoreboard_recommendation_checks_2026-12-17.md; code in ``recommendation_checks.py``): on the
first night a fade challenger has 300 events the additional checks are computed ONCE and saved to
reports/learning/recommendation_checks.json beside that night's registered rows. They are shown in their own section,
under their own key and at the end of the nightly line; they can withhold a recommendation and never change a
registered row, statistic or verdict. Nothing of them is computed before that night.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import recommendation_checks as rc

ROOT = Path("reports")
OUT = ROOT / "learning"
DECIDE_N, SEED, N_BOOT = 300, 20261106, 10_000
ET = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class Source:
    dir: str
    prereg: str
    alpha: float
    kind: str                       # "cols": net_champion + net_<id> columns; "size": net and a size weight w
    mean_w: tuple[float, float] | None = None       # registered range of the forward mean size, where one is registered


SOURCES = (Source("fade_challengers", "prereg_fade_challengers_2026-11-04", 0.05 / 4, "cols"),
           Source("fade_exits", "prereg_fade_exits_2026-11-05", 0.05 / 4, "cols"),
           Source("fade_hold", "prereg_fade_hold_2026-11-05", 0.05 / 2, "cols"),
           Source("fade_brain", "prereg_fade_brain_2026-11-05", 0.05, "size"),
           Source("fade_tod", "prereg_fade_tod_2026-11-06", 0.05, "size", (0.9, 1.1)),
           Source("fade_confsize", "prereg_fade_confsize_2026-11-06", 0.05, "size", (0.9, 1.1)),
           Source("fade_pricesize", "prereg_fade_pricesize_2026-11-06", 0.05, "size", (0.9, 1.1)),
           Source("fade_calmskip", "prereg_fade_calmskip_2026-11-08", 0.05, "size"),
           Source("fade_volup", "prereg_fade_calmskip_2026-11-08", 0.05, "size"),
           Source("fade_evsize", "prereg_fade_evsize_2026-11-09", 0.05, "size"),
           Source("megacap_overlay", "prereg_megacap_overlay_2026-11-06", 0.05, "cols"))


def challengers(t: pd.DataFrame, s: Source) -> dict[str, pd.DataFrame]:
    """Per challenger: a frame with session, champion net and challenger net (events both legs traded)."""
    if s.kind == "size":
        if not {"session", "net", "w"} <= set(t):
            return {}
        return {s.dir.replace("fade_", "") + " sizing": pd.DataFrame({"session": t.session, "c": t.net,
                                                                      "x": t.net * t.w, "w": t.w})}
    out = {}
    for col in [c for c in t if c.startswith("net_") and c != "net_champion"]:
        f = pd.DataFrame({"session": t.session, "c": t.net_champion, "x": t[col]}).dropna()
        out[col[4:]] = f
    return out


def score(f: pd.DataFrame, alpha: float) -> dict:
    daily = f.groupby("session")[["c", "x"]].sum()
    diff = (daily.x - daily.c).to_numpy(float)
    if len(diff) < 2:
        return {"n": len(f), "sessions": len(diff), "champ": float(f.c.mean()), "chal": float(f.x.mean()),
                "diff": float(diff.mean()) if len(diff) else None, "lower": None, "upper": None}
    means = diff[np.random.default_rng(SEED).integers(0, len(diff), size=(N_BOOT, len(diff)))].mean(1)
    return {"n": len(f), "sessions": len(diff), "champ": float(f.c.mean()), "chal": float(f.x.mean()),
            "diff": float(diff.mean()), "lower": float(np.quantile(means, alpha)),
            "upper": float(np.quantile(means, 1 - alpha))}


def mean_size(f: pd.DataFrame) -> float | None:
    """Mean size weight of a sizing challenger's events (None for a column challenger, or with no finite weight)."""
    if "w" not in f or not len(f):
        return None
    m = float(pd.to_numeric(f.w, errors="coerce").mean())
    return m if np.isfinite(m) else None


def status(r: dict, mean_w: tuple[float, float] | None = None) -> str:
    """``mean_w``: the registered range of the forward mean size (None when the registration names none). A bound
    above 0 with the mean size outside that range, or with no mean size to check, is not the registered
    recommendation: the difference then mixes selection with a change of total exposure."""
    if r["n"] < DECIDE_N:
        return f"collecting {r['n']}/{DECIDE_N}"
    if r["lower"] is not None and r["lower"] > 0:
        if mean_w is not None:
            m = r.get("mean_w")
            if m is None:
                return f"READY: not a recommendation (mean size unknown, registered {mean_w[0]:.2f}-{mean_w[1]:.2f})"
            if not mean_w[0] <= m <= mean_w[1]:
                # three decimals: a mean of 1.104 must not print as "1.10x ... registered 0.90-1.10"
                return f"READY: not a recommendation (mean size {m:.3f}x, registered {mean_w[0]:.2f}-{mean_w[1]:.2f})"
        return "READY: beats the live rule (owner decision)"
    if r["upper"] is not None and r["upper"] < 0:
        return "READY: worse than the live rule (retire)"
    return "READY: no difference (keep the live rule)"


def collect(root: Path = ROOT) -> list[tuple[Source, str, pd.DataFrame]]:
    """Every challenger with its events, in the scoreboard's order."""
    out = []
    for s in SOURCES:
        p = root / s.dir / "shadow.csv"
        if not p.exists():
            continue
        t = pd.read_csv(p)
        if t.empty or "session" not in t:
            continue
        t["session"] = t.session.astype(str)
        out += [(s, name, f) for name, f in challengers(t, s).items()]
    return out


def registered(found: list[tuple[Source, str, pd.DataFrame]]) -> list[dict]:
    """The registered rows: unchanged by the amendment of 2026-12-17."""
    rows = []
    for s, name, f in found:
        r = {**score(f, s.alpha), "mean_w": mean_size(f), "mean_w_range": list(s.mean_w) if s.mean_w else None}
        rows.append({"challenger": name, "source": s.dir, "prereg": s.prereg, "alpha": s.alpha, **r,
                     "status": status(r, s.mean_w)})
    return rows


def build(root: Path = ROOT) -> list[dict]:
    return registered(collect(root))


def legs(found: list[tuple[Source, str, pd.DataFrame]]) -> list[rc.Leg]:
    """The challengers as the additional checks read them: the registered frames themselves. A result or a size
    that is missing makes that challenger not evaluable (and so withheld); nothing is dropped or filled."""
    return [rc.Leg(name, s.dir, s.alpha, f) for s, name, f in found]


def checks(found: list[tuple[Source, str, pd.DataFrame]], rows: list[dict], out: Path, read_on: str) -> tuple[dict | None, str | None]:
    """The saved read of the additional checks: loaded if there is one, made and saved ONCE on the first night a
    fade challenger has the decision count, else (None, None). (None, why) when it cannot be used, made or saved:
    then nothing is recommended, the file is left as it is, and the registered scoreboard is written all the same."""
    try:
        saved, problem = rc.load(out / rc.SAVED)
        if saved is not None or problem is not None:
            return saved, problem
        doc = rc.read_now(legs(found), json.loads(json.dumps(rows)), read_on)
        if doc is None:
            return None, None
        rc.save_once(out / rc.SAVED, doc)
        return rc.load(out / rc.SAVED)                  # what is on disk is the read, whoever wrote it
    except Exception as e:  # noqa: BLE001  the amendment must never stop the registered scoreboard; said, not hidden
        print(f"additional checks failed: {type(e).__name__}: {e}", file=sys.stderr)
        return None, f"the read could not be made or saved ({type(e).__name__})"


def night_line(rows: list[dict], saved: dict | None, problem: str | None, f1: str) -> str | None:
    """The nightly line: the scoreboard's own line, word for word, and after it (only once a registered verdict
    reads "beats") the outcome of the additional checks. Kept within the digest's length, which drops a longer
    line whole: the registered names are never sent without the checks' outcome beside them."""
    line = summary_line(rows)
    if line is None or rc.summary(rows, saved, problem, f1) is None:
        return line
    res = rc.tonight(rows, saved, problem, f1)
    ok = sum(v["recommended"] for v in res.values())
    for tail in (rc.summary(rows, saved, problem, f1), rc.summary(rows, saved, problem, f1, short=True),
                 f"{rc.AMENDED} checks: {ok} recommended, {len(res) - ok} withheld (see the scoreboard)"):
        if len(f"{line}; {tail}") <= rc.LINE_MAX:
            return f"{line}; {tail}"
    n = max(r["n"] for r in rows)
    return (f"learning: {n}/{DECIDE_N} forward trades; registered verdicts and the {rc.AMENDED} checks ({ok} "
            f"recommended, {len(res) - ok} withheld): see the scoreboard")


def markdown(rows: list[dict], now: datetime) -> str:
    lines = [f"# Learning scoreboard ({now:%Y-%m-%d %H:%M} UTC)", "",
             "Forward (live) trades only. Champion = the live rule (short at the alert, 20% stop, 60 minutes). "
             f"A challenger is decided at n >= {DECIDE_N}; promotion needs the owner's OK.", "",
             "| challenger | study | n | live rule /trade | challenger /trade | mean size [registered range] | "
             "diff per session [bound] | status |",
             "|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -(r["diff"] or -9)):
        bound = f" [{r['lower']:+.2%}]" if r["lower"] is not None else ""
        diff = f"{r['diff']:+.2%}{bound}" if r["diff"] is not None else "-"
        rng = r.get("mean_w_range")
        size = "-" if r.get("mean_w") is None else f"{r['mean_w']:.3f}x" + (f" [{rng[0]:.2f}-{rng[1]:.2f}]" if rng else "")
        lines.append(f"| {r['challenger']} | {r['prereg']} | {r['n']} | {r['champ']:+.2%} | {r['chal']:+.2%} | "
                     f"{size} | {diff} | {r['status']} |")
    return "\n".join(lines) + "\n"


def summary_line(rows: list[dict]) -> str | None:
    if not rows:
        return None
    n = max(r["n"] for r in rows)
    ready = [r for r in rows if r["status"].startswith("READY: beats")]
    lead = max(rows, key=lambda r: r["diff"] if r["diff"] is not None else -9)
    head = f"learning: {n}/{DECIDE_N} forward trades; "
    if ready:
        return head + "READY to promote: " + ", ".join(r["challenger"] for r in ready)
    return head + f"best so far {lead['challenger']} {lead['diff']:+.2%}/session vs live rule (not decided)"


def amended(rows: list[dict], saved: dict | None, problem: str | None, f1: str) -> tuple[str, str | None, dict]:
    """(the second section of the page, the nightly line, the ``checks`` key of scoreboard.json). If the saved read
    cannot be shown, the same three are built with that said and nothing recommended: the registered table, rows
    and line are written whatever happens here."""
    def view(doc: dict | None, why: str | None) -> tuple[str, str | None, dict]:
        return (rc.markdown(rows, doc, why, f1), night_line(rows, doc, why, f1),
                {"amendment": rc.AMENDMENT, "amended": rc.AMENDED, "definition": rc.DEFINITION, "f1": f1,
                 "problem": why, "read_on": doc["read_on"] if doc else None,
                 "page": {k: v["short"] for k, v in rc.tonight(rows, doc, why, f1).items()},
                 "outcomes": rc.outcomes(doc, f1) if doc else {}, "numbers": doc["checks"] if doc else {}})
    try:
        return view(saved, problem)
    except Exception as e:  # noqa: BLE001  as in ``checks``: said on the page and in the log, never hidden
        print(f"additional checks could not be shown: {type(e).__name__}: {e}", file=sys.stderr)
        return view(None, f"the saved read could not be shown ({type(e).__name__})")


def main() -> int:
    now = datetime.now(timezone.utc)
    found = collect(ROOT)
    rows = registered(found)
    OUT.mkdir(parents=True, exist_ok=True)
    saved, problem = checks(found, rows, OUT, now.astimezone(ET).date().isoformat())
    section, line, extra = amended(rows, saved, problem, rc.f1_state(ROOT / "alert_fade" / "forward_summary.json"))
    (OUT / "scoreboard.md").write_text(markdown(rows, now) + "\n" + section)
    (OUT / "scoreboard.json").write_text(json.dumps({"asof": now.isoformat(), "rows": rows, "line": line,
                                                     "line_registered": summary_line(rows), "checks": extra}, indent=2))
    (OUT / "shadow_summary.json").write_text(json.dumps({"asof": now.isoformat(), "line": line}))   # digest reader
    print(line or "no shadow data yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
