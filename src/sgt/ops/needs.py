"""The "needs you" lines by what they ask of the owner, and their short wording (owner 2026-12-09).

"Distinguish 'action required' from 'restriction active' and 'historical notice'." "Use complete short sentences. Do
not cut each bullet mid-sentence with 'more in the full report'." "Keep essential action, consequence, and deadline in
the text; put supporting statistics behind the report link." "Label the 179-event drift population accurately:
every-alert forward replay, not executed live trades."

Every line the nightly report puts in front of the owner is one of three things:

- ACTION       something is failing, waiting or due, and it stays so until someone acts;
- RESTRICTION  a guard the system applied is in force (a size hold, a pause). Nothing is failing; it is said so that
               it is never silent, and it ends only on the owner's word;
- NOTICE       something that happened and is over, or an alarm that tripped earlier and has not tripped since. It
               is on the record; nothing is waiting on it.

A line this module does not recognise is ACTION: an unknown line is never demoted (fail closed).

``short`` is the wording for the TEXT: purpose-written whole sentences for the shapes that stand in the report night
after night (each part read from the line itself, as text), and for any other line its leading whole sentences. A
sentence is never cut in the middle: a first sentence longer than the room asked for is kept whole (up to
FIRST_MAX), and only a longer one is named with its detail left to the report page, where every line stands in full
every night.

A model book that holds positions no applied decision backs (``model_books.open_problems``) has a wording of its own,
and several books in that state for one reason are ONE item (``together``): the books by name, the dollars in total,
what happens next. Each book's own line stays in the full report.

Text handling only: nothing here decides, prices, sizes or changes a record.
"""
from __future__ import annotations

import re

ACTION, RESTRICTION, NOTICE = "Action required", "Restriction active", "Historical notice"
ORDER = (ACTION, RESTRICTION, NOTICE)
MARK = {ACTION: "\U0001F6A8", RESTRICTION: "\U0001F512", NOTICE: "ℹ️"}
LABEL = 70                              # characters of a line's name
FIRST_MAX = 240                         # a first sentence up to this long is kept whole, whatever room was asked for
# marks written by the modules that make the lines (pinned by tests on both sides)
ETF_JOB = "Its nightly job ended in failure for this reason"         # digest: the ETF check and its failed job, one item
CARRIER_BAD = "texts NOT delivered by the carrier"                   # delivery.BAD_HEAD
CARRIER_CLOSED = "Texts sent after that were delivered"              # delivery.CLOSED: later texts arrived
CARRIER_OLD = "carrier failure first reported"                       # delivery.OLD_HEAD: an earlier failure, carried
FELL_BACK = "short texts that fell back"                             # text_guard.fallback_line

_SPACE = re.compile(r"\s+")
_ETF = re.compile(r"^ETF price check failing since (?:at least )?(\S+) \(\d+\+? night\(s\)\): (.+?)\.(?: |$)")
_DUE = re.compile(r"due the night of (\d\d-\d\d)")
_DRIFT = re.compile(r"^DRIFT (?P<book>.+?): (?P<n>\d+) (?P<unit>[^,]+), .*?\bwin (?P<win>\d+)%; tested [^,;]*, "
                    r"win (?P<tested>\d+)%")
_TRIP = re.compile(r"\[tripped at (?:trade|alert) (\d+) of \d+(; not tripped since)?\]")
_GUARD = re.compile(r"^(.+?): drift guard holds new trades at (\d+)% of size")
_CUT_TO = re.compile(r"size for new trades(?: of (.+?))? cut to (\d+)% \(was (\d+)%\)")
_CARRIER = re.compile(r"^" + CARRIER_BAD + r": (\d+) of \d+ sent since [^.]*\. Which: ")
_ITEM = re.compile(r'(\w{3} \d\d:\d\d) "[^"]*"( \(carrier error \d+\))?')     # one text on delivery's list
_MORE = re.compile(r" and (\d+) more")
_CARRIED = re.compile(r"^" + CARRIER_OLD + r" (\S+ \S+) \((.+?)\): (resolved|not yet shown resolved)")
# model_books.open_problems: a model book holding calls no applied live decision backs (pinned by a test on its side)
_HELD = re.compile(r"^(?P<book>\S+) holds (?P<held>.+?) after the (?P<day>\d\d-\d\d) close: (?P<why>.+?)\. Unintended "
                   r"exposure \$(?P<long>[\d,]+) long, \$(?P<short>[\d,]+) short \(paper\); (?P<next>.+); its return is "
                   r"not a model call$")
HELD_ALL = "model books hold positions that no applied decision backs"       # ``together``'s item for several books
_HELD_SAID = re.compile(r"^.+? holds? .+ after the \d\d-\d\d close.*: .+\. Unintended exposure \$[\d,]+ long, \$[\d,]+ short "
                        r"\(paper\)(?: in total)?\. (?:The 09:20 ET recovery job closes|Nothing closes them)")
BOOKS = {"alert fade (no-news)": "Shorts on alerts", "long book (paper)": "Longs on alerts"}


def _ws(text: str) -> str:
    return _SPACE.sub(" ", str(text)).strip()


def label(text: str) -> str:
    """The name of a line: its words before the first colon (or its first LABEL characters)."""
    head = text.split(":", 1)[0] if ":" in text[:LABEL + 20] else text
    head = head.strip()
    return head if len(head) <= LABEL else head[:LABEL - 1].rstrip() + "…"


def classify(text: str) -> str:
    """ACTION, RESTRICTION or NOTICE for one "needs you" line. Unknown = ACTION."""
    t = _ws(text)
    if _GUARD.match(t) or _CUT_TO.search(t) or t.startswith("PAUSED"):
        return RESTRICTION
    if _DRIFT.match(t):
        return NOTICE if "not tripped since" in t else ACTION
    if t.startswith(CARRIER_OLD) or t.startswith(FELL_BACK):
        return NOTICE
    if t.startswith(CARRIER_BAD) and CARRIER_CLOSED in t:
        return NOTICE
    return ACTION


def by_class(lines: list[str]) -> dict[str, list[str]]:
    """The lines under their class, classes in ORDER, each class's lines in the order given. Nothing is dropped."""
    out: dict[str, list[str]] = {k: [] for k in ORDER}
    for ln in lines:
        out[classify(ln)].append(ln)
    return out


def _held_next(nxt: str) -> str:
    """What happens to a model book's unbacked holdings, as one whole sentence (from the line's own words)."""
    return ("The 09:20 ET recovery job closes what is not renewed at the next session's open (a paper assumption); "
            "the overnight move is carried in full." if "recovery job closes" in nxt else
            "Nothing closes them before the book's next closing run: next-open recovery is switched off.")


def together(lines: list[str], name=str) -> list[str]:
    """``lines`` with the model books that hold unbacked positions for ONE reason (same session, same cause, same
    next step) said as one item, at the place of the first: the books by ``name``, the dollars added up, what happens
    next. A single such book keeps its own item, worded here with its display name. Every other line is untouched,
    in its order. For the text only: the full report lists each book's line with its positions."""
    groups: dict[tuple, list[tuple[int, re.Match]]] = {}
    for i, ln in enumerate(lines):
        m = _HELD.match(_ws(ln))
        if m:
            groups.setdefault((m["day"], m["why"], m["next"]), []).append((i, m))
    out, drop = list(lines), set()
    for (day, why, nxt), hits in groups.items():
        if len(hits) < 2:
            i, m = hits[0]
            out[i] = (f"{name(m['book'])} holds {m['held']} after the {day} close: {why}. Unintended exposure "
                      f"${m['long']} long, ${m['short']} short (paper). {_held_next(nxt)}")
            continue
        long_usd = sum(int(m["long"].replace(",", "")) for _, m in hits)
        short_usd = sum(int(m["short"].replace(",", "")) for _, m in hits)
        out[hits[0][0]] = (f"{len(hits)} {HELD_ALL} after the {day} close ({', '.join(name(m['book']) for _, m in hits)}): "
                           f"{why}. Unintended exposure ${long_usd:,.0f} long, ${short_usd:,.0f} short (paper) in total. "
                           f"{_held_next(nxt)}")
        drop |= {i for i, _ in hits[1:]}
    return [ln for i, ln in enumerate(out) if i not in drop]


def replay(unit: str) -> bool:
    """Is a drift line's population the every-alert forward replay (as against trades a live book took)?"""
    return "replay" in unit


def plain(text: str) -> str | None:
    """A standing line in whole plain sentences: what it is, its consequence, what is asked and by when. None = not a
    shape this module knows (``short`` then uses the line's own leading sentences)."""
    t = _ws(text)
    if _HELD_SAID.match(t):                             # ``together`` wrote it in whole sentences already
        return t
    m = _HELD.match(t)
    if m:
        return (f"{m['book']} holds {m['held']} after the {m['day']} close: {m['why']}. Unintended exposure "
                f"${m['long']} long, ${m['short']} short (paper). {_held_next(m['next'])}")
    m = _ETF.match(t)
    if m:
        out = f"ETF price check has failed since {m.group(1)}: {m.group(2)[:90]}."
        if "sleeves keep their weights" in t:
            out += " Consequence: no new ETF signal is written and the ETF books keep their weights."
        if ETF_JOB in t:
            out += " The nightly ETF job fails for the same reason; it is this one issue."
        due = _DUE.search(t)
        return out + (f" Deadline: it has to be settled before {due.group(1)}, when next month's weights are due."
                      if due else "")
    m = _DRIFT.match(t)
    if m:
        trip = _TRIP.search(t)
        if replay(m["unit"]):
            out = (f"Drift alarm on the every-alert forward replay of the short rule: {m['win']}% of {m['n']} replayed "
                   f"alerts won, against {m['tested']}% in its test. This counts every alert, not the trades we took.")
            what = "alert"
        else:
            out = (f"Drift alarm, {m['book'][:60]}: {m['win']}% of {m['n']} live paper trades won, against "
                   f"{m['tested']}% in its test.")
            what = "trade"
        if trip:
            out += (f" It tripped at {what} {trip.group(1)} and has not tripped since." if trip.group(2) else
                    f" It tripped at {what} {trip.group(1)}, the latest one.")
        return out
    m = _GUARD.match(t)
    if m:
        return (f"{BOOKS.get(m.group(1), m.group(1)[:60])}: new trades stay at {m.group(2)}% of full size (drift guard). "
                "Full size returns only on your word.")
    m = _CUT_TO.search(t)
    if m:
        whose = m.group(1) or t.split(":", 1)[0]
        verb = "stay" if m.group(2) == m.group(3) else "are now"
        return (f"Size response to the drift alarm: new {whose[:60]} trades {verb} at {m.group(2)}% of full size. It "
                "never restores itself; full size returns only on your word.")
    m = _CARRIER.match(t)
    if m:
        n = int(m.group(1))
        items = [a + (b or "") for a, b in _ITEM.findall(t)]           # the times and carrier errors, not the bodies
        more = _MORE.search(t)
        which = "; ".join(items) + (f" and {more.group(1)} more" if more and items else "")
        out = f"{n} text{'s' if n != 1 else ''} did not reach your phone" + (f": {which}." if which else ".")
        out += (" Texts sent after that were delivered." if CARRIER_CLOSED in t else
                " No later text is confirmed delivered yet.")
        if "NO delivery receipt" in t:                                  # a second finding on the same line: kept
            out += " Other texts have no delivery receipt yet."
        return out + " The full report is on the site."
    m = _CARRIED.match(t)
    if m:
        return (f"The carrier failure first reported {m.group(1)} is resolved: later texts were delivered."
                if m.group(3) == "resolved" else
                f"The carrier failure first reported {m.group(1)} is not yet shown resolved: no later text is confirmed "
                "delivered.")
    return None


def sentences(text: str, cap: int) -> str:
    """The leading whole sentences of ``text`` that fit in ``cap`` characters. Never a cut inside a sentence: a first
    sentence longer than ``cap`` is kept whole while it is at most FIRST_MAX characters; only beyond that is the line
    named and the report page (which holds it in full) pointed to."""
    t = _ws(text)
    if len(t) <= cap:
        return t if t.endswith((".", "!", "?")) else t + "."
    parts = re.split(r"(?<=\.) ", t)
    out = ""
    for s in parts:
        if len(out) + len(s) + (1 if out else 0) > cap:
            break
        out = f"{out} {s}".strip()
    if out:
        return out
    first = parts[0]
    if len(first) <= FIRST_MAX:
        return first if first.endswith((".", "!", "?")) else first + "."
    return f"{label(t)}: the detail is in the full report."


def short(text: str, cap: int = 170) -> str:
    """One line for the text: ``plain`` when the shape is known, else its leading whole sentences."""
    return plain(text) or sentences(text, cap)


def short_name(text: str) -> str:
    """The few words that name a standing line where it is listed as unchanged."""
    t = _ws(text)
    if _ETF.match(t):
        return "ETF price check"
    m = _DRIFT.match(t)
    if m:
        return ("drift alarm on the every-alert forward replay" if replay(m["unit"]) else
                f"drift alarm, {m['book'][:50]}")
    if _GUARD.match(t) or _CUT_TO.search(t):
        return "size hold after the drift alarm"
    if t.startswith((CARRIER_BAD, CARRIER_OLD)):
        return "an earlier undelivered text"
    if _HELD.match(t) or _HELD_SAID.match(t):
        return "model books holding without a decision"
    return label(t)
