"""The two daily texts as they are SENT since 2026-12-08 (owner: "The current texts are overwhelming"; "I should
understand each message in approximately ten seconds").

The nightly report was about 9,700 characters in seven parts; the midnight summary about 1,200. Both builders are kept
as they were (``sgt.ops.digest.build``, ``sgt.ops.summary.build``) and their full text goes to the site's report page
(``sgt.ops.report_page``). What is texted is built here, from the SAME figures:

- ``night``: today's result and what kind of record it is, the result by trading book, what is open, what needs the
  owner, the broker paper account's line, a link to the full report. Its dollars are the ones ``digest.build``
  computed (passed in as ``facts``): this module adds nothing up on its own.
- ``midnight``: the final figures by book, from ``sgt.ops.summary``'s own functions.

Records, research samples, indicator reads, benchmark comparisons and diagnostics are not in these texts. They are
on the report page, unchanged.

"Needs you" lines (owner 2026-12-09; ``sgt.ops.needs``). Each line is shown under what it asks of the owner: "Action
required", "Restriction active" or "Historical notice", in whole short sentences (what it is, its consequence, what
is asked and by when); the statistics stay on the report page. An action and a restriction are texted every night
while they stand. A historical notice is texted once: on a later night, unchanged, it is named on one "earlier
notices, unchanged" line. It comes back in full when its wording changes, every REPEAT_DAYS days while it stays, and
ALWAYS when it is a failure that is not resolved (``ALWAYS``). Numbers inside a line change every night (a count, a
date), so "the same" compares the words with the digits taken out. Known limit, stated: a notice whose ONLY change
is a number is treated as unchanged until its repeat day; its full text is on the report page every night.
No line is ever cut inside a sentence. A text that still does not fit one part is split at line ends by the sender
(``sms_style.parts``); nothing is dropped.

Nothing here decides, prices, sizes or changes a record.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date, datetime

from sgt.ops import needs as nd, summary
from sgt.ops.digest import NOT_COUNTED, TOM, TRADING, clean, group, holdings, name, usd
from sgt.ops.sms_style import UNITS_MAX, bold, units
from sgt.ops.store import OpsStore

log = logging.getLogger(__name__)

SEEN_FLAG = "needs_seen"                # {key: {"first": "YYYY-MM-DD", "fp": words-hash}} of last night's lines
SEEN_MAX = 60                           # lines remembered at most
REPEAT_DAYS = 7                         # an unchanged line is texted in full again this often
NEED_CAPS = (170, 120, 80)              # characters of a line of no known shape: fewer whole sentences in steps
LABEL = 70                              # characters of an unchanged line's name
ALWAYS = re.compile(r"FAILED|(?i:not delivered)|PAUSED|NOT closed|: blocked|NO opening print|could not be read|DOWN\b|"
                    r"^pending |^approval #|unavailable|unreadable")
BOOK_WORDS = {"fade": "Shorts on alerts", "longs": "Longs on alerts", TRADING: "Megacap long stock picks",
              TOM: "Turn-of-month SPY", "scanner": "Scanner", "books": "Other books"}
_DIGITS = re.compile(r"\d+")
_SPACE = re.compile(r"\s+")


def _words(text: str) -> str:
    return _SPACE.sub(" ", _DIGITS.sub("", text)).strip().lower()


need_label = nd.label                   # the name of a line: its words before the first colon


def need_key(text: str) -> str:
    return hashlib.sha256(_words(need_label(text)).encode()).hexdigest()[:16]


def _fp(text: str) -> str:
    return hashlib.sha256(_words(text).encode()).hexdigest()[:16]


def _cut(text: str, cap: int) -> str:
    """``text`` within ``cap`` characters: unchanged when it fits, else its leading WHOLE sentences (owner
    2026-12-09: never a cut inside a sentence, never a trailing "more in the full report" on every line)."""
    text = _SPACE.sub(" ", text).strip()
    return text if len(text) <= cap else nd.sentences(text, cap)


plain_need = nd.plain                   # a standing line in whole plain sentences (None = not a known shape)
short_name = nd.short_name              # the few words that name a line where it is listed as unchanged


def load_seen(db: OpsStore) -> dict:
    """Last night's remembered lines. Unreadable or missing = none remembered: every line is then texted in full."""
    try:
        d = json.loads(db.flag(SEEN_FLAG) or "{}")
    except ValueError:
        log.error("%s flag unreadable: every line is treated as new", SEEN_FLAG)
        return {}
    return {str(k): v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}


def store_seen(db: OpsStore, seen: dict) -> None:
    """Called AFTER the text went out: a report that failed to send remembers nothing, so the next one repeats it."""
    db.set_flag(SEEN_FLAG, json.dumps(dict(list(seen.items())[:SEEN_MAX])))


def sort_needs(needs: list[str], seen: dict, day: date) -> tuple[list[str], list[tuple[str, str]], dict]:
    """(lines to text, [(name, first seen)] of unchanged historical notices, what to remember tonight)."""
    full, same, keep = [], [], {}
    for n in needs:
        k, fp = need_key(n), _fp(n)
        was = seen.get(k) if isinstance(seen.get(k), dict) else None
        try:
            first = date.fromisoformat(str(was["first"])) if was else day
        except (KeyError, ValueError):
            first, was = day, None
        nights = (day - first).days
        keep[k] = {"first": first.isoformat(), "fp": fp}
        # owner 2026-12-09: only a historical notice is ever folded into the "unchanged" line; an action that is
        # still required and a restriction that is still in force are said every night, in their short wording
        if (nd.classify(n) != nd.NOTICE or was is None or was.get("fp") != fp or nights <= 0
                or nights % REPEAT_DAYS == 0 or ALWAYS.search(n)):
            full.append(n)
        else:
            same.append((short_name(n), f"{first:%m-%d}"))
    return full, same, keep


def _alert_books(db: OpsStore, day: date) -> tuple[dict, dict]:
    return summary.fade_day(db, day), summary.long_day(db, day)


def _trades(d: dict, estimates: bool = True) -> str:
    """The day's trades by name with their dollars. ``estimates`` False (the nightly text, whose book dollars count
    settled trades only): a trade that is not settled is named without dollars, so the names add up to the book."""
    bits = [f"{t['symbol']} {usd(t['usd'])}" if t["official"] else
            f"{t['symbol']} {usd(t['usd'])} ({'estimate priced at the offer' if t.get('offer') else 'estimate'})"
            if estimates else f"{t['symbol']} (not settled)"
            for t in d["trades"][:8]]
    more = len(d["trades"]) - 8
    return ", ".join(bits) + (f" and {more} more" if more > 0 else "")


def _long_words(d: dict, label: str = "Longs on alerts") -> str:
    """The longs' label for a daily text (owner 2026-12-09: "Label replay headline dollars separately from
    offer-priced live estimates"). When a long of the day was priced from the offer, its settled dollars are named
    for what they are: the rule replay, which enters at the signal price. A trade not settled yet is marked by
    ``_trades`` as an estimate priced at the offer."""
    return f"{label} (settled = rule replay from the signal price)" if any(t.get("offer") for t in d["trades"]) else label


def _open(db: OpsStore, day: date) -> tuple[list[str], int]:
    """(lines about what is open now, how many measurement / yardstick books hold something)."""
    out: list[str] = []
    with db.read() as c:
        shorts = [r[0] for r in c.execute("SELECT symbol FROM fade_trades WHERE status IN ('open','pending') "
                                          "ORDER BY id LIMIT 12")]
        longs = [r[0] for r in c.execute("SELECT symbol FROM long_trades WHERE status='open' ORDER BY id LIMIT 12")]
        rows = c.execute("SELECT strategy, holdings FROM book_nav b WHERE session=(SELECT MAX(session) FROM book_nav "
                         "WHERE strategy=b.strategy) ORDER BY strategy").fetchall()
    if shorts or longs:                              # at report time no alert trade should be open: said first
        out.append("⚠️ Alert trades still open: " + ", ".join([f"{s} short" for s in shorts] + [f"{s} long" for s in longs])
                   + ". They should have been closed by now.")
    aside = 0
    for r in rows:
        try:
            h = {k: float(w) for k, w in json.loads(r["holdings"] or "{}").items() if abs(float(w)) > 1e-6}
        except (TypeError, ValueError):
            out.append(f"{name(r['strategy'])}: holdings could not be read")
            continue
        if not h:
            continue
        if group(r["strategy"]) in NOT_COUNTED:
            aside += 1
            continue
        gross = sum(abs(w) for w in h.values())
        out.append(f"{name(r['strategy'])}: {holdings(h)}" + (f" ⚠️ {gross:.0%} of the book in total" if gross > 1.005 else ""))
    return out, aside


def night(db: OpsStore, now_et: datetime, facts: dict, *, link: str = "", seen: dict | None = None,
          report_ok: bool = True) -> tuple[str, dict]:
    """(the nightly text, what to remember about its "needs you" lines). ``facts``: filled by ``digest.build`` of the
    same run (total, groups, aside, needs, setup, revised, open_day, closed_words)."""
    day = now_et.date()
    groups, aside = dict(facts.get("groups") or {}), dict(facts.get("aside") or {})
    total = float(facts["total"])
    closed = f"{facts.get('closed_words')}. " if facts.get("open_day") is False and facts.get("closed_words") else ""
    lines = [f"[SGT] 📊 {bold(f'{now_et:%a %m-%d}')}: {closed}{bold(usd(total))} today",
             "Paper result (settled on official prices, not broker fills). Each book is its own simulated account; "
             "the dollars are added up and are not one account's return."]
    if facts.get("preview"):                         # 2026-12-09: a text built before the close says it is a preview
        lines.insert(1, f"\u23F3 {facts['preview']}")
    fd, lg = _alert_books(db, day)
    lines.append("")
    for key, d in (("fade", fd), ("longs", lg)):
        v = float(groups.pop(key, 0.0))
        if d["n"]:
            wait = sum(not t["official"] for t in d["trades"])
            lines.append(f"• {_long_words(d) if key == 'longs' else BOOK_WORDS[key]}: {usd(v)}, "
                         f"{d['n']} trade{'s' if d['n'] != 1 else ''}: "
                         f"{_trades(d, estimates=False)}" + (f". {wait} not settled yet: not in the total" if wait else ""))
        else:
            lines.append(f"• {BOOK_WORDS[key]}: no trades")
    for key, v in sorted(groups.items(), key=lambda kv: -abs(kv[1])):
        if abs(v) >= 0.5:
            lines.append(f"• {BOOK_WORDS.get(key, key)}: {usd(v)}")
    shown = ", ".join(f"{k} {usd(v)}" for k, v in aside.items() if abs(v) >= 0.5)
    if shown:
        lines.append(f"Not in the total: {shown}.")
    try:
        held, n_aside = _open(db, day)
    except Exception:  # noqa: BLE001 - said, never silent; the report still goes out
        log.exception("open positions unavailable")
        held, n_aside = ["open positions: could not be read"], 0
    lines.append("")
    lines.append("Open now: " + ("; ".join(held) if held else "nothing in the trading books")
                 + (f". The {n_aside} measurement books hold positions too (site, Books page)." if n_aside else "."))

    # 2026-12-09: several model books holding without a decision for one reason are one item in the text
    needs = nd.together([str(n) for n in (facts.get("needs") or [])], name)
    full, same, keep = sort_needs(needs, seen or {}, day)
    revised = [ln.removeprefix("• ").split(". ", 1)[0] for ln in (facts.get("revised") or []) if ln.startswith("• ")]
    other = [ln for ln in (facts.get("revised") or []) if not ln.startswith("• ") and not ln.startswith("✏️")]
    tail: list[str] = []
    if revised:
        tail.append("✏️ Changed at the settle: " + "; ".join(revised) + ".")
    tail += [_cut(ln, 200) for ln in other]
    if facts.get("broker"):                          # the one broker paper account: its day, or that it was not read
        tail.append(f"🏦 {_cut(str(facts['broker']), 160)}")
    if facts.get("setup"):
        tail.append(f"🔧 {facts['setup']}")
    if facts.get("checks"):                          # 2026-12-15: an automatic check completed or faulted tonight
        tail.append(_cut(str(facts["checks"]), 220))
    tail.append(f"Full report: {link}report" if link and report_ok else
                "Full report: the page was not rebuilt tonight (see the job log)." if link else
                "Full report: site link not configured.")

    # The lines are worded with less room in steps until the text fits one part. When no step fits, the text goes
    # out in two parts anyway (the sender splits at line ends), so the fullest wording is the one sent
    # (2026-12-09: the smallest room had named lines instead of saying them, and still needed two parts).
    text = ""
    for cap in (*NEED_CAPS, NEED_CAPS[0]):
        block = [""]
        grouped = nd.by_class(full)
        if needs and not grouped[nd.ACTION]:
            block.append("✅ No action is required tonight.")
        for kind in nd.ORDER:                        # action required, restriction active, historical notice
            if grouped[kind]:
                block.append(f"{nd.MARK[kind]} {kind} ({len(grouped[kind])}):")     # plain: styled letters cost double
                block += [f"• {nd.short(n, cap)}" for n in grouped[kind]]
        if same:
            # named once, without its numbers; the wording in full is on the report page every night
            block.append(f"Earlier notices, unchanged ({len(same)}): " + "; ".join(lb for lb, _ in same) + ".")
        if not needs:
            block.append("✅ Nothing needs you. Jobs OK (24h).")
        text = clean("\n".join(lines + block + tail))
        if units(text) <= UNITS_MAX:
            break
    return text, keep                                # past the loop: the last pass was the fullest wording again


def night_basic(full: str, *, link: str = "", report_ok: bool = True, cap: int = 190) -> str:
    """The compact stand-in when ``night`` cannot be built (2026-12-08, owner: a failure of the short text must not
    bring the seven-part report back). It is the HEAD of the full report itself, as ``digest.build`` wrote it: the
    headline, the split by book, and every "needs you" line (each shortened, never dropped), up to the first blank
    line after them. Text handling only: no figure is computed here, so what broke ``night`` cannot break this."""
    head: list[str] = []
    for i, ln in enumerate(full.split("\n")):
        if ln.startswith("\U0001F4B5") or (i > 0 and ln.startswith("\U0001F4C8")):      # the TODAY / RECORD blocks: detail
            break
        head.append(ln)
    while head and not head[-1].strip():
        head.pop()
    tail = ["⚠️ Tonight's short report could not be built (fault logged). This is the head of the full report.",
            f"Full report: {link}report" if link and report_ok else
            "Full report: the page was not rebuilt tonight (see the job log)." if link else
            "Full report: site link not configured."]
    text = ""
    for c in (cap, 130, 90, 60):
        text = clean("\n".join([_cut(ln, c) if ln.strip() else "" for ln in head] + tail))
        if units(text) <= UNITS_MAX:
            break
    return text


def recorder_words(line: str) -> str:
    """The feed recorder's line for the midnight text. While its OFF file is present that is a restriction in force
    (the owner's own instruction), said in one whole sentence; any other line keeps its words, whole sentences only."""
    if "[OFF file present" in line:
        return (f"{nd.MARK[nd.RESTRICTION]} {nd.RESTRICTION}: the feed recorder is off (its OFF file is present) and "
                "stays off until you say otherwise." + (" Nothing was measured for this session."
                                                         if "not measured" in line else ""))
    return _cut(line, 170)


def midnight(db: OpsStore, day: date, *, link: str = "", report_ok: bool = True, notes: list[str] | None = None) -> str:
    """The midnight text: the day's figures by book (``sgt.ops.summary``'s own figures and total). ``notes``: lines
    that must be read tonight (a text the carrier did not deliver); they lead the text."""
    f, lg = _alert_books(db, day)
    books = summary.books_day(db, day)
    counted = [(s, v) for s, v in books if group(s) not in NOT_COUNTED]
    total = f["usd"] + lg["usd"] + sum(v for _, v in counted)        # summary.build's total, the same books
    waiting = sum(not t["official"] for d in (f, lg) for t in d["trades"])
    # "final" only when every alert trade of the day is settled: an estimate in the total is said in the headline
    word = "final" if not waiting else f"not final ({waiting} trade{'s' if waiting != 1 else ''} not settled, estimated)"
    lines = [f"[SGT] 🌙 {bold(f'{day:%a %b} {day.day}')}, {word}: {bold(usd(total))}"]
    lines += [f"{nd.MARK[nd.classify(str(n))]} {nd.short(str(n), 260)}" for n in (notes or []) if n]
    lines += ["Paper result; separate simulated books, dollars added up (not one account's return)."]
    for label, d in (("Shorts on alerts", f), ("Longs on alerts", lg)):
        if d["n"]:
            lines.append(f"• {_long_words(d, label) if label.startswith('Longs') else label}: {usd(d['usd'])}, "
                         f"{d['n']} trade{'s' if d['n'] != 1 else ''} "
                         f"({d['wins']} won): {_trades(d)}")
        else:
            lines.append(f"• {label}: no trades")
    lines += [f"• {BOOK_WORDS.get(group(s), name(s)) if group(s) != 'books' else name(s)}: {usd(v)}"
              for s, v in counted if abs(v) >= 0.5]
    for g, label in NOT_COUNTED.items():
        v = sum(x for s, x in books if group(s) == g)
        if abs(v) >= 0.5:
            lines.append(f"Not in the total, {label}: {usd(v)}.")
    real = summary.real_day(db, day)
    if real and real["orders"]:                      # broker records: the one line here that is not paper
        lines.append(f"💵 {bold('REAL')} (Schwab): {real['orders']} fills, ${real['traded']:,.0f} traded, fades "
                     f"{usd(real['usd'])}")
    try:
        from sgt.ops import revisions

        items, _ = revisions.collect(db, day)
        big = [i for i in items if i.large and not i.late]
        if big:
            lines.append("✏️ Changed at the settle (texted estimate → settled): " + ", ".join(
                f"{i.symbol} {i.live.net:+.1%} → " + (f"{i.settled.net:+.1%}" if i.settled else "void")
                for i in big[:6]) + ".")
    except Exception:  # noqa: BLE001 - one line; said, never silent
        log.exception("revisions unavailable")
        lines.append("✏️ Changes at the settle: could not be read.")
    try:
        rl = summary.recorder_line(db, day)
    except Exception:  # noqa: BLE001 - never read as a pass
        log.exception("recorder line unavailable")
        rl = "📡 feed recorder: not measured: the check could not be read"
    if rl:
        lines.append(recorder_words(rl))
    lines.append(f"Full report: {link}report" if link and report_ok else
                 "Full report: the page was not rebuilt tonight (see the job log)." if link else
                 "Full report: site link not configured.")
    return clean("\n".join(lines))
