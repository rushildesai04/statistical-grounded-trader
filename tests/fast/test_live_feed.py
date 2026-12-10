"""The one live-feed setting (``sgt.fast.live_feed``, 2026-12-10).

Proposal of 2026-11-27, section 7: "The live feed is one value read at start ... A test in the gate fails if any
live read names a feed literal instead of the setting." Owner 2026-12-10: "Buying an entitlement alone does not fix
readers still requesting IEX." The switch itself stays a separate authorization: until then only ``iex`` starts and a
request for the consolidated feed is an error, never a quiet read of the other feed."""
from __future__ import annotations

import inspect
import re
import sys
from pathlib import Path

import pytest

from sgt.fast import feed_trial, live_feed, long_quote

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_live as fl  # noqa: E402
import preflight  # noqa: E402

LIVE_READERS = (fl.iex_last, fl.iex_book, fl.iex_quote, fl.iex_context, fl.live_bars, fl.scan_bars,
                preflight.spy_trade_time)


@pytest.fixture(autouse=True)
def fresh():
    live_feed.feed.cache_clear()
    yield
    live_feed.feed.cache_clear()


def test_the_default_is_the_free_feed_and_its_identifier_matches_the_trial_captures():
    assert live_feed.read({}) == "iex" and live_feed.read({live_feed.ENV: " IEX "}) == "iex"
    assert live_feed.feed() == "iex" and live_feed.ident() == "iex-v0"
    assert live_feed.IDS == feed_trial.FEEDS                 # one naming of the feeds across capture and live path


def test_the_consolidated_feed_is_refused_until_the_switch_is_authorized_and_nothing_else_is_read():
    assert live_feed.SWITCH_AUTHORIZED == frozenset()        # a role is added only by that role's own switch change
    for role in live_feed.ROLES:
        if role in live_feed.PINNED:
            continue
        with pytest.raises(live_feed.LiveFeedError, match="switch is not authorized"):
            live_feed.read({live_feed.ENV: "sip"}, role)
    with pytest.raises(live_feed.LiveFeedError, match="is not a feed"):
        live_feed.read({live_feed.ENV: "delayed_sip"})


def test_once_authorized_the_setting_selects_the_consolidated_feed(monkeypatch):
    monkeypatch.setattr(live_feed, "SWITCH_AUTHORIZED", frozenset(live_feed.ROLES))
    monkeypatch.setenv(live_feed.ENV, "sip")
    assert live_feed.feed() == "sip" and live_feed.ident() == "sip-v1"
    assert live_feed.label("quote") == "consolidated standing quote (all exchanges, paid feed)"


def test_the_long_books_three_inputs_are_identified_apart_and_one_cannot_carry_another(monkeypatch):
    """Owner's decision F3 (2026-12-10): "Keep setup detection, entry quotes, and stop monitoring separately
    identified. A future change to one must not silently change all three."."""
    # authorizing and setting ONE role moves that role and no other
    monkeypatch.setattr(live_feed, "SWITCH_AUTHORIZED", frozenset({live_feed.LONG_ENTRY_QUOTE}))
    monkeypatch.setenv(live_feed.ENV + "_LONG_ENTRY_QUOTE", "sip")
    assert live_feed.check() == {"short": "iex", "long_setup": "iex", "long_entry_quote": "sip", "long_stop": "iex",
                                 "context": "iex"}
    st = live_feed.stamp(role="long")
    assert st["roles"] == {"setup": "iex-v0", "entry_quote": "sip-v1", "stop": "iex-v0"} and st["role"] == "long"
    assert live_feed.stamp(role=live_feed.LONG_STOP)["id"] == "iex-v0"
    assert live_feed.label("quote").startswith("consolidated") and live_feed.label("last_trade").startswith("free feed")
    assert "long entry quote sip-v1" in live_feed.describe() and "long setup iex-v0 (pinned)" in live_feed.describe()
    # the general setting asks every unpinned role: one that is not authorized refuses the whole configuration
    live_feed.feed.cache_clear()
    monkeypatch.setenv(live_feed.ENV, "sip")
    with pytest.raises(live_feed.LiveFeedError, match="for short"):
        live_feed.check()
    assert live_feed.feeds() == frozenset() and live_feed.describe().startswith("REFUSED")


def test_the_long_setup_input_is_pinned_through_its_review(monkeypatch):
    assert live_feed.PINNED == {live_feed.LONG_SETUP: "iex"}
    monkeypatch.setattr(live_feed, "SWITCH_AUTHORIZED", frozenset(live_feed.ROLES))
    monkeypatch.setenv(live_feed.ENV, "sip")                 # the general setting, every role authorized
    assert live_feed.feed(live_feed.LONG_SETUP) == "iex"     # ... does not move the pinned input
    assert live_feed.feed(live_feed.LONG_STOP) == "sip" and live_feed.stamp(role="long")["roles"]["setup"] == "iex-v0"
    live_feed.feed.cache_clear()
    monkeypatch.setenv(live_feed.ENV + "_LONG_SETUP", "sip")  # asking for it by name is refused, not obeyed
    with pytest.raises(live_feed.LiveFeedError, match="pinned"):
        live_feed.feed(live_feed.LONG_SETUP)
    with pytest.raises(live_feed.LiveFeedError, match="not a live-feed role"):
        live_feed.read({}, "exit")


def test_a_refused_configuration_stops_the_listener_and_a_label_never_raises(monkeypatch):
    monkeypatch.setenv(live_feed.ENV, "sip")                 # asked for, not authorized
    with pytest.raises(live_feed.LiveFeedError):
        live_feed.feed()
    assert live_feed.label("venue") == "IEX (one exchange)"  # nothing can read another feed: the label says so
    assert "live_feed.check()" in inspect.getsource(fl.run)  # the listener validates every role at start, before any client


def test_the_records_wording_on_the_free_feed_is_unchanged():
    assert long_quote.SOURCE == "IEX standing quote (one exchange, free feed)"
    assert long_quote.VENUE == "IEX (one exchange)"
    assert live_feed.label("last_trade") == "free feed (IEX), latest trade: its last round-lot print"


def test_no_live_reader_names_a_feed_literal():
    """The gate test of section 7. Each live reader requests ``live_feed.feed(<its role>)``; none carries "iex" or
    "sip" as a request value, and none asks without naming a role. (The after-the-fact readers name the official
    tape themselves and are not in this list.)"""
    for fn in LIVE_READERS:
        src = inspect.getsource(fn)
        assert re.search(r"live_feed\.feed\((role|live_feed\.[A-Z_]+)\)", src), fn.__name__
        assert "live_feed.feed()" not in src, fn.__name__
        assert not re.search(r"""["']feed["']\s*:\s*["'](iex|sip)["']|feed\s*=\s*["'](iex|sip)["']""", src), fn.__name__


class Client:
    def __init__(self):
        self.asked = []

    def get(self, path, params=None, **kw):
        self.asked.append((path, dict(params or {})))

        class R:
            status_code = 500

            @staticmethod
            def json():
                return {}
        return R()


@pytest.mark.parametrize("feed", ["iex", "sip"])
def test_every_live_reader_requests_the_configured_feed_and_only_that_one(monkeypatch, feed):
    monkeypatch.setattr(live_feed, "SWITCH_AUTHORIZED", frozenset(live_feed.ROLES))
    monkeypatch.setattr(live_feed, "PINNED", {})             # this test is about the readers, not the pin
    monkeypatch.setenv(live_feed.ENV, feed)
    from datetime import datetime, timedelta, timezone

    c, now = Client(), datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
    fl.iex_last(c)("ABCD")
    fl.iex_book(c)("ABCD")
    q = fl.iex_quote(c)
    q("ABCD")
    q.traded_between("ABCD", now - timedelta(minutes=1), now)
    fl.iex_context(c)("ABCD")
    fl.live_bars(c, "ABCD", now)
    fl.scan_bars(c, ["ABCD"], now - timedelta(hours=1))
    assert len(c.asked) == 7 and {p["feed"] for _, p in c.asked} == {feed}   # a failed request asks nothing else
    # the long book's setup candles are asked for under their own role (pinned: the general setting does not move it)
    monkeypatch.undo()
    live_feed.feed.cache_clear()
    monkeypatch.setattr(live_feed, "SWITCH_AUTHORIZED", frozenset(live_feed.ROLES))
    monkeypatch.setenv(live_feed.ENV, feed)
    c2 = Client()
    fl.live_bars(c2, "ABCD", now, live_feed.LONG_SETUP)
    assert c2.asked[0][1]["feed"] == "iex"
