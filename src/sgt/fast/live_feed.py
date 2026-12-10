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

ROLES (2026-12-10, owner's decision F3: "retain the existing long setup input through its registered review. Keep
setup detection, entry quotes, and stop monitoring separately identified. A future change to one must not silently
change all three."). A reader names the ROLE it reads for, and each role has its own feed, its own authorization
and its own identifier on every record:
- ``short``: the short book's prints (its entry print and its stop and exit checks);
- ``long_setup``: the candles the long book finds its setups in. PINNED to the free feed until the registered long
  review ends: the general setting does not move it, and asking for another feed for it by name is refused;
- ``long_entry_quote``: the standing quote a long is priced from;
- ``long_stop``: the print the long's between-candle stop check reads;
- ``context``: the text's snapshot, the scanner's candles, the pre-open check and the feed probe.
``SGT_LIVE_FEED`` is the default for every role that is not pinned; ``SGT_LIVE_FEED_<ROLE>`` names one role alone.
A role may read the consolidated feed only when it is in ``SWITCH_AUTHORIZED``, so a switch is authorized role by
role, in the change that re-decides that role's rules, and one role's switch cannot carry another's with it.
"""

from __future__ import annotations

import os
from functools import lru_cache

FREE, FULL = "iex", "sip"
IDS = {FREE: "iex-v0", FULL: "sip-v1"}            # the identifiers of ``feed_trial.FEEDS`` (a test pins them together)
ENV = "SGT_LIVE_FEED"
SHORT, LONG_SETUP, LONG_ENTRY_QUOTE, LONG_STOP, CONTEXT = "short", "long_setup", "long_entry_quote", "long_stop", "context"
ROLES = (SHORT, LONG_SETUP, LONG_ENTRY_QUOTE, LONG_STOP, CONTEXT)
LONG_ROLES = {"setup": LONG_SETUP, "entry_quote": LONG_ENTRY_QUOTE, "stop": LONG_STOP}
# The switch is the owner's separate authorization (proposal section 6), given ROLE BY ROLE. A role is added here in
# the switch's own change, together with the rules that document re-decides for it; never by configuration alone.
SWITCH_AUTHORIZED: frozenset[str] = frozenset()
# Owner's decision F3 (2026-12-10): the long book's setup candles stay on the feed its setups were tested on until
# its registered review ends. Removing the pin is that later decision's change.
PINNED = {LONG_SETUP: FREE}
# What a record says about where its number came from. One wording per feed: a row never claims another feed's.
LABELS = {
    FREE: {"quote": "IEX standing quote (one exchange, free feed)", "venue": "IEX (one exchange)",
           "last_trade": "free feed (IEX), latest trade: its last round-lot print"},
    FULL: {"quote": "consolidated standing quote (all exchanges, paid feed)", "venue": "consolidated (all exchanges)",
           "last_trade": "consolidated feed, latest trade"},
}
LABEL_ROLE = {"quote": LONG_ENTRY_QUOTE, "venue": LONG_ENTRY_QUOTE, "last_trade": SHORT}


class LiveFeedError(ValueError):
    """The configured live feed cannot be used: not a feed, or the consolidated feed before its authorization. A
    ``ValueError``: a reader that meets it treats it as a request that could not be made, never as a price."""


def _env_of(role: str) -> str:
    return f"{ENV}_{role.upper()}"


def read(env=None, role: str = CONTEXT) -> str:
    """The feed configured for ``role``, validated. Raises ``LiveFeedError`` for anything that must not start."""
    if role not in ROLES:
        raise LiveFeedError(f"{role!r} is not a live-feed role: use one of {ROLES}")
    env = os.environ if env is None else env
    own = str(env.get(_env_of(role)) or "").strip().lower()
    raw = own or str(env.get(ENV) or FREE).strip().lower()
    name = _env_of(role) if own else ENV
    if raw not in IDS:
        raise LiveFeedError(f"{name}={raw[:20]!r} is not a feed: use {FREE} or {FULL}")
    pin = PINNED.get(role)
    if pin is not None and raw != pin:
        if own:
            raise LiveFeedError(f"{name}={raw} asks to move a pinned input: {role} stays on {pin} until its registered "
                                "review ends (owner's decision F3, 2026-12-10); nothing is read from another feed "
                                f"instead; unset {name}")
        raw = pin                                  # the general setting never moves a pinned role (said at start)
    if raw != FREE and role not in SWITCH_AUTHORIZED:
        raise LiveFeedError(f"{name}={raw} asks for the consolidated feed for {role}, and that switch is not authorized "
                            "(docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 6): nothing is "
                            f"read from another feed instead; unset {name} to run on {FREE}")
    return raw


@lru_cache(maxsize=None)
def feed(role: str = CONTEXT) -> str:
    """The feed a live reader requests for ``role``: one value per role, read once per process."""
    return read(role=role)


def check() -> dict[str, str]:
    """Every role's feed, validated together (the listener's start and the pre-open check). Raises
    ``LiveFeedError`` if ANY role's configuration must not start: a part-configured listener does not read."""
    return {role: feed(role) for role in ROLES}


def feeds() -> frozenset[str]:
    """Every feed some role reads now (empty while the configuration is refused)."""
    try:
        return frozenset(check().values())
    except LiveFeedError:
        return frozenset()


def describe() -> str:
    """One line for the start-up log and the nightly report: each role and its feed identifier."""
    try:
        got = check()
    except LiveFeedError as exc:
        return f"REFUSED ({str(exc)[:120]})"
    return ", ".join(f"{role.replace('_', ' ')} {IDS[f]}" + (" (pinned)" if role in PINNED else "") for role, f in got.items())


def ident(role: str = CONTEXT) -> str:
    """The identifier of ``role``'s feed for logs and records (``iex-v0`` / ``sip-v1``)."""
    return IDS[feed(role)]


def label(kind: str) -> str:
    """The wording a record uses for ``kind`` ("quote", "venue", "last_trade") on the feed its role can read. While
    the configuration is refused nothing can read the consolidated feed, so the wording is the free feed's: a label
    must never raise in a job that only prints a report."""
    try:
        return LABELS[feed(LABEL_ROLE[kind])][kind]
    except LiveFeedError:
        return LABELS[FREE][kind]


PROVENANCE = "feed-provenance-v2 2026-12-10"


def requested(role: str = CONTEXT) -> str:
    """What the configuration asks for ``role``, as written (for records): the feed, or the refused value."""
    own = str(os.environ.get(_env_of(role)) or "").strip().lower()
    raw = (own or str(os.environ.get(ENV) or FREE).strip().lower())[:20]
    try:
        return feed(role)
    except LiveFeedError:
        return f"{raw} (refused)"


def _id(role: str) -> str | None:
    try:
        return IDS[feed(role)]
    except LiveFeedError:
        return None


def stamp(at=None, role: str | None = None, **actual) -> dict:
    """The feed provenance of one record (owner 2026-12-10: "requested feed, actual source, version, and
    timestamps"): the role the number was read for, what was requested for it, the identifier of the feed that can
    be read (None while the configuration is refused: nothing is read then), this record's version, when it was
    written, and whatever the vendor's answer itself said about its source (``actual``: the exchange code of a print
    or of each side of a quote, the print's own time). The vendor's answer does not name its feed, so the requested
    feed is never restated as "actual". A record of a whole LONG row (``role`` "long") carries the three long
    inputs apart (``roles``: setup, entry_quote, stop), so a later change to one shows as that one. Rows written
    before version 1 carry no stamp: unknown, and never backfilled; version 1 stamps (2026-12-10, one feed for every
    reader) are kept as written."""
    if role == "long":
        ids = {k: _id(r) for k, r in LONG_ROLES.items()}
        out = {"rule": PROVENANCE, "role": "long", "roles": ids,
               "requested": {k: requested(r) for k, r in LONG_ROLES.items()}}
    else:
        role = role or CONTEXT
        out = {"rule": PROVENANCE, "role": role, "requested": requested(role), "id": _id(role)}
    if at is not None:
        out["at"] = at if isinstance(at, str) else at.isoformat()
    out.update({k: v for k, v in actual.items() if v is not None})
    return out
