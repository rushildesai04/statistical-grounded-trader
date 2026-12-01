"""One text reaches the phone whole (2026-12-01): four FADE IN texts were refused by Twilio because the body was cut
by characters while Twilio counts UTF-16 units (a styled letter or an emoji is two)."""
from __future__ import annotations

from urllib.parse import parse_qs

import httpx
import pytest

from sgt.fast import fade
from sgt.ops import digest, sms
from sgt.ops.sms_style import UNITS_MAX, bold, italic, units

TWILIO_MAX = 1600


@pytest.fixture()
def wire(monkeypatch):
    """An Sms whose posts are collected; ``refuse`` = 0-based indexes of the posts to answer with 400."""
    monkeypatch.setattr(sms, "get_secret", lambda name, **_: {"twilio_account_sid": "ACx", "twilio_auth_token": "t",
                                                               "twilio_from_number": "+15550000001",
                                                               "owner_phone": "+15550000002"}[name])
    bodies, refuse = [], set()

    def handler(request: httpx.Request) -> httpx.Response:
        body = parse_qs(request.content.decode())["Body"][0]
        k = len(bodies)
        bodies.append(body)
        # what Twilio does: a body over its limit is refused whole (error 21617)
        return httpx.Response(400 if k in refuse or units(body) > TWILIO_MAX else 201, json={})
    s = sms.Sms(client=httpx.Client(transport=httpx.MockTransport(handler), base_url="https://x"))
    return s, bodies, refuse


def entry_text() -> str:
    """A FADE IN text as long as the ones that failed: every optional line present."""
    ctx = {"news": {"news_any": 0, "news_own": 0, "news_earn": 0}, "beta": 1.82,
           "filings": {"dilution_30d": 1, "dilution_form": "S-1/A", "dilution_days": 5.7, "eightk_today": 1},
           "social": {"st_n60": 22, "st_bull": 9, "st_bear": 1, "st_span_min": 41.0, "st_watch": 4263},
           "x": {"x_n60": 13, "x_cat24": 16, "x_cat_posts": [{"text": "company just got a notice of allowance " * 4}]},
           "reddit": {"rd_rank": 41, "rd_mentions": 37, "rd_mentions_prev": 4},
           "chg_day": 0.38, "chg_open": 0.31, "off_high": -0.04, "vwap": 1.93, "rvol": 9.4}
    return "[SGT] " + fade.ask_text("BIAF", "gaining_momentum", 2.04, 1250, ctx, "IBKR: 150,000 shares to borrow, fee 90.9%/yr",
                                    live=(31, -0.012), forward={"n": 120, "win": 0.5, "mean": 0.0011})


def test_a_long_styled_entry_text_is_over_twilios_limit_in_units_though_not_in_characters():
    t = entry_text()
    assert len(t[:1500]) <= 1500 and units(t[:1500]) > TWILIO_MAX        # the old cut: still refused


def test_it_is_sent_whole_in_parts_that_twilio_accepts(wire):
    s, bodies, _ = wire
    t = entry_text()
    s.send(t)
    assert len(bodies) == 2 and all(units(b) <= TWILIO_MAX for b in bodies)
    assert [b.split(" ", 1)[0] for b in bodies] == ["(1/2)", "(2/2)"]
    assert "\n".join(b.split(" ", 1)[1] for b in bodies) == t            # nothing dropped, split at a line break


def test_a_text_that_fits_is_one_message_unchanged(wire):
    s, bodies, _ = wire
    s.send("[SGT] " + bold("FADE OUT") + " lost $20 " + italic("(estimate)"))
    assert bodies == ["[SGT] " + bold("FADE OUT") + " lost $20 " + italic("(estimate)")]


def test_a_digest_part_is_not_split_a_second_time(wire):
    s, bodies, _ = wire
    made = digest.parts("\n".join("x" * 148 for _ in range(20)))        # ten lines fill a part to 1,489 units
    assert len(made) > 1 and max(units(p) for p in made) > UNITS_MAX     # the (i/n) mark puts a part over the split size
    for p in made:
        s.send(p)
    assert bodies == made


def test_a_runaway_text_is_bounded_and_says_it_was_cut(wire):
    s, bodies, _ = wire
    s.send("\n".join("line %d " % i + "x" * 90 for i in range(400)))
    assert len(bodies) == sms.MAX_PARTS and bodies[-1].endswith(sms.CUT_NOTE)
    assert all(units(b) <= TWILIO_MAX for b in bodies)


def test_a_refusal_carries_its_status_and_the_parts_already_out(wire):
    s, bodies, refuse = wire
    refuse.add(1)
    with pytest.raises(sms.SmsError) as e:
        s.send(entry_text())
    assert e.value.status == 400 and e.value.sent == 1 and isinstance(e.value, RuntimeError)
    assert str(e.value) == "twilio send HTTP 400"
