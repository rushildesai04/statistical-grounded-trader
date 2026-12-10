"""The ONE setting that names the market-data feed the alert books' LIVE paper path reads (2026-12-10).

docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 7: "The live feed is one value read at start
(``iex`` or ``sip``), printed in the start-up log, written on every row, and stated in the nightly report." Owner
2026-12-10: "Make the paid-data activation path ready end to end ... Buying an entitlement alone does not fix
readers still requesting IEX."

Every live reader of the two alert books asks this module which feed to request (``scripts/fade_live.py``: the
short's last trade and trade list, the long's candles, its booking quote and its between-candle stop print, the
text's snapshot, the scanner's candles, the pre-open check). A test in the gate fails if one of them names a feed
literal again (tests/fast/test_live_feed.py).

What this is NOT: a switch. The consolidated feed is refused here until the switch is authorized
(``SWITCH_AUTHORIZED``): the proposal's section 6 makes a switch "a separate authorization after the trial", with
its own document naming every rule whose constant was set on the one-exchange feed. Until then the only value that
starts is ``iex``, and asking for ``sip`` is an error at the listener's start and in the pre-open check, never a
quiet read of the other feed:
- NO FALLBACK. A reader requests the configured feed or nothing. There is no code path that asks one feed and then
  the other.
- The after-the-fact readers (settle, replays, the execution model, ``offer_official``) name the official tape
  themselves and never read this setting: they are not the live path.

Set with the environment variable ``SGT_LIVE_FEED`` (absent = ``iex``). Rollback: unset it and restart inside a
deploy window with no alert trade open.
"""
from __future__ import annotations

import os
from functools import lru_cache

FREE, FULL = "iex", "sip"
IDS = {FREE: "iex-v0", FULL: "sip-v1"}            # the identifiers of ``feed_trial.FEEDS`` (a test pins them together)
ENV = "SGT_LIVE_FEED"
# The switch is the owner's separate authorization (proposal section 6). It is flipped in the switch's own change,
# together with the rules that document re-decides; never by configuration alone.
SWITCH_AUTHORIZED = False
# What a record says about where its number came from. One wording per feed: a row never claims another feed's.
LABELS = {
    FREE: {"quote": "IEX standing quote (one exchange, free feed)", "venue": "IEX (one exchange)",
           "last_trade": "free feed (IEX), latest trade: its last round-lot print"},
    FULL: {"quote": "consolidated standing quote (all exchanges, paid feed)", "venue": "consolidated (all exchanges)",
           "last_trade": "consolidated feed, latest trade"},
}


class LiveFeedError(ValueError):
    """The configured live feed cannot be used: not a feed, or the consolidated feed before its authorization. A
    ``ValueError``: a reader that meets it treats it as a request that could not be made, never as a price."""


def read(env=None) -> str:
    """The configured feed, validated. Raises ``LiveFeedError`` for anything that must not start."""
    raw = str((os.environ if env is None else env).get(ENV) or FREE).strip().lower()
    if raw not in IDS:
        raise LiveFeedError(f"{ENV}={raw[:20]!r} is not a feed: use {FREE} or {FULL}")
    if raw != FREE and not SWITCH_AUTHORIZED:
        raise LiveFeedError(f"{ENV}={raw} asks for the consolidated feed, and the switch is not authorized "
                            "(docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 6): nothing is "
                            f"read from another feed instead; unset {ENV} to run on {FREE}")
    return raw


@lru_cache(maxsize=1)
def feed() -> str:
    """The feed every live reader requests: one value, read once per process."""
    return read()


def ident() -> str:
    """The feed's identifier for logs and records (``iex-v0`` / ``sip-v1``)."""
    return IDS[feed()]


def label(kind: str) -> str:
    """The wording a record uses for ``kind`` ("quote", "venue", "last_trade") on the feed that can be read. While
    the configuration is refused nothing can read the consolidated feed, so the wording is the free feed's: a label
    must never raise in a job that only prints a report."""
    try:
        return LABELS[feed()][kind]
    except LiveFeedError:
        return LABELS[FREE][kind]


PROVENANCE = "feed-provenance-v1 2026-12-10"


def requested() -> str:
    """What the configuration asks for, as written (for records): the feed, or the refused value with that said."""
    raw = str(os.environ.get(ENV) or FREE).strip().lower()[:20]
    try:
        return feed()
    except LiveFeedError:
        return f"{raw} (refused)"


def stamp(at=None, **actual) -> dict:
    """The feed provenance of one record (owner 2026-12-10: "requested feed, actual source, version, and
    timestamps"): what was requested, the identifier of the feed that can be read (None while the configuration is
    refused: nothing is read then), this record's version, when it was written, and whatever the vendor's answer
    itself said about its source (``actual``: the exchange code of a print or of each side of a quote, the print's
    own time). The vendor's answer does not name its feed, so the requested feed is never restated as "actual".
    Rows written before this version carry no stamp: unknown, and never backfilled."""
    try:
        ident_ = IDS[feed()]
    except LiveFeedError:
        ident_ = None
    out = {"rule": PROVENANCE, "requested": requested(), "id": ident_}
    if at is not None:
        out["at"] = at if isinstance(at, str) else at.isoformat()
    out.update({k: v for k, v in actual.items() if v is not None})
    return out
