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
    assert live_feed.SWITCH_AUTHORIZED is False              # flipped only by the switch's own change
    with pytest.raises(live_feed.LiveFeedError, match="switch is not authorized"):
        live_feed.read({live_feed.ENV: "sip"})
    with pytest.raises(live_feed.LiveFeedError, match="is not a feed"):
        live_feed.read({live_feed.ENV: "delayed_sip"})


def test_once_authorized_the_setting_selects_the_consolidated_feed(monkeypatch):
    monkeypatch.setattr(live_feed, "SWITCH_AUTHORIZED", True)
    monkeypatch.setenv(live_feed.ENV, "sip")
    assert live_feed.feed() == "sip" and live_feed.ident() == "sip-v1"
    assert live_feed.label("quote") == "consolidated standing quote (all exchanges, paid feed)"


def test_a_refused_configuration_stops_the_listener_and_a_label_never_raises(monkeypatch):
    monkeypatch.setenv(live_feed.ENV, "sip")                 # asked for, not authorized
    with pytest.raises(live_feed.LiveFeedError):
        live_feed.feed()
    assert live_feed.label("venue") == "IEX (one exchange)"  # nothing can read another feed: the label says so
    assert "live_feed.feed()" in inspect.getsource(fl.run)   # the listener reads the setting at start, before any client


def test_the_records_wording_on_the_free_feed_is_unchanged():
    assert long_quote.SOURCE == "IEX standing quote (one exchange, free feed)"
    assert long_quote.VENUE == "IEX (one exchange)"
    assert live_feed.label("last_trade") == "free feed (IEX), latest trade: its last round-lot print"


def test_no_live_reader_names_a_feed_literal():
    """The gate test of section 7. Each live reader requests ``live_feed.feed()``; none carries "iex" or "sip" as a
    request value. (The after-the-fact readers name the official tape themselves and are not in this list.)"""
    for fn in LIVE_READERS:
        src = inspect.getsource(fn)
        assert "live_feed.feed()" in src, fn.__name__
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
    monkeypatch.setattr(live_feed, "SWITCH_AUTHORIZED", True)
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
