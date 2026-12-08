"""Bold / italic for SMS, which has no markup (owner request 2026-11-04).

Letters and digits map to Unicode Mathematical Sans-Serif Bold / Italic; everything else passes through.
Any styled character (or emoji) switches the whole SMS to UCS-2: 67 characters per segment instead of 153.
Never style a reply code: a copied styled digit is not an ASCII digit and would not parse.
"""
from __future__ import annotations


def _table(upper: int, lower: int, digit: int | None) -> dict[int, str]:
    t = {ord("A") + i: chr(upper + i) for i in range(26)} | {ord("a") + i: chr(lower + i) for i in range(26)}
    if digit is not None:
        t |= {ord("0") + i: chr(digit + i) for i in range(10)}
    return t


_BOLD = _table(0x1D5D4, 0x1D5EE, 0x1D7EC)
_ITALIC = _table(0x1D608, 0x1D622, None)            # no italic digits in Unicode; they stay plain


def bold(s: str) -> str:
    return s.translate(_BOLD)


def italic(s: str) -> str:
    return s.translate(_ITALIC)


_PLAIN = {ord(v): chr(k) for t in (_BOLD, _ITALIC) for k, v in t.items()}


def plain(s: str) -> str:
    """``s`` with every styled letter and digit back as ASCII (2026-12-08: a text kept for the site's report page is
    stored unstyled, so it is searchable and half the size)."""
    return s.translate(_PLAIN)


# One SMS body: Twilio refuses a body over 1,600 characters and counts a styled letter or an emoji as two (UTF-16
# units). 1,490 leaves room for the (i/n) mark. In production since 2026-11-09 for the digest's parts.
UNITS_MAX = 1490


def units(text: str) -> int:
    """SMS length as carriers count it in UCS-2: UTF-16 code units (emoji and styled letters are 2)."""
    return len(text.encode("utf-16-le")) // 2


def parts(text: str, limit: int = UNITS_MAX) -> list[str]:
    """Split at line breaks into parts of at most ``limit`` UTF-16 units, marked (i/n). Nothing is dropped; an
    over-long line is hard-wrapped. A text that fits comes back as itself. (Written for the digest 2026-11-09, where
    NEEDS YOU is in part 1; moved here 2026-12-01 so that ``Sms.send`` splits every text the same way.)"""
    chunks: list[str] = []
    cur = ""
    for ln in text.split("\n"):
        while units(ln) > limit:
            if cur:
                chunks.append(cur)
                cur = ""
            cut = limit
            while units(ln[:cut]) > limit:               # styled letters / emoji are 2 units each
                cut -= 1
            chunks.append(ln[:cut])
            ln = ln[cut:]
        cand = f"{cur}\n{ln}" if cur else ln
        if units(cand) > limit and cur:
            chunks.append(cur)
            cur = ln
        else:
            cur = cand
    if cur:
        chunks.append(cur)
    if len(chunks) <= 1:
        return chunks
    return [f"({i}/{len(chunks)}) {c}" for i, c in enumerate(chunks, 1)]
