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
        body = parse_qs(request.content.decode(), keep_blank_values=True)["Body"][0]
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


def test_an_empty_text_is_still_posted_and_its_refusal_raised(wire):
    s, bodies, refuse = wire
    refuse.add(0)
    with pytest.raises(sms.SmsError):
        s.send("")
    assert bodies == [""]


def test_a_network_error_after_a_delivered_part_reports_the_part_so_it_is_not_sent_twice(monkeypatch, tmp_path):
    """Review 2026-12-01: a timeout on part 2 carried no ``sent``, so the guard's second try texted part 1 again."""
    from sgt.ops import text_guard
    from sgt.ops.store import OpsStore
    monkeypatch.setattr(sms, "get_secret", lambda name, **_: "ACx" if name == "twilio_account_sid" else "+15550000001")
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(parse_qs(request.content.decode())["Body"][0])
        if len(bodies) >= 2:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(201, json={})
    s = sms.Sms(client=httpx.Client(transport=httpx.MockTransport(handler), base_url="https://x"))
    with pytest.raises(sms.SmsError) as e:
        s.send(entry_text())
    assert e.value.sent == 1 and e.value.status == 0 and isinstance(e.value.__cause__, httpx.ReadTimeout)
    bodies.clear()
    db = OpsStore(tmp_path / "ops.db")
    assert text_guard.send_capped(db, s.send, "fade_text", 5, entry_text(), "short") == "failed"
    assert len(bodies) == 2 and bodies[0].startswith("(1/2) ")           # part 1 once; part 2 tried once; no second round
    bodies.clear()

    def down(request: httpx.Request) -> httpx.Response:
        bodies.append(1)
        raise httpx.ConnectError("down", request=request)
    s0 = sms.Sms(client=httpx.Client(transport=httpx.MockTransport(down), base_url="https://x"))
    with pytest.raises(httpx.ConnectError):                              # nothing out: the plain error, retried whole
        s0.send(entry_text())
    assert text_guard.send_capped(db, s0.send, "fade_text", 5, "short text", "short") == "failed" and len(bodies) == 3


# ------------------------------------------------------------------ one message, its id, its record (2026-12-16)
MID = "SM" + "ab12" * 8


def _carrier(monkeypatch, handler):
    monkeypatch.setattr(sms, "get_secret", lambda name, **_: {"twilio_account_sid": "ACx", "twilio_auth_token": "t",
                                                               "twilio_from_number": "+15550000001",
                                                               "owner_phone": "+15550000002"}[name])
    seen = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)
    return sms.Sms(client=httpx.Client(transport=httpx.MockTransport(wrapped), base_url="https://x")), seen


def test_one_message_goes_with_the_carriers_limit_and_its_id_comes_back(monkeypatch):
    s, seen = _carrier(monkeypatch, lambda r: httpx.Response(201, json={"sid": MID, "status": "queued", "body": "x"}))
    assert s.send_one("hello", 900) == {"id": MID, "status": "queued"}
    form = parse_qs(seen[0].content.decode())
    assert seen[0].method == "POST" and seen[0].url.path.endswith("/Messages.json")
    assert form == {"From": ["+15550000001"], "To": ["+15550000002"], "Body": ["hello"], "ValidityPeriod": ["900"]}
    s.send_one("hello")
    assert "ValidityPeriod" not in parse_qs(seen[1].content.decode())   # only when asked for


@pytest.mark.parametrize("answer", [{"sid": "SM123"}, {"sid": 7}, {"sid": MID.upper()}, {"sid": "XX" + MID[2:]}, {},
                                    ["not", "an", "object"], "plain words"])
def test_an_answer_without_a_well_formed_id_is_accepted_without_one(monkeypatch, answer):
    reply = httpx.Response(201, text=answer) if isinstance(answer, str) else httpx.Response(201, json=answer)
    s, _ = _carrier(monkeypatch, lambda r: reply)
    assert s.send_one("hello", 900)["id"] is None                    # external bytes: an id is never guessed or kept as given


def test_a_refusal_and_a_missing_answer_are_told_apart(monkeypatch):
    s, _ = _carrier(monkeypatch, lambda r: httpx.Response(400, json={"code": 21617}))
    with pytest.raises(sms.SmsError) as e:
        s.send_one("hello", 900)
    assert e.value.status == 400                                     # refused: no message was created

    def gone(request):
        raise httpx.ReadTimeout("no answer", request=request)
    s, _ = _carrier(monkeypatch, gone)
    with pytest.raises(httpx.HTTPError):                             # no answer: whether one was created is not known
        s.send_one("hello", 900)


def test_one_message_is_read_by_its_id(monkeypatch):
    def handler(r):
        if r.url.path.endswith(f"/Messages/{MID}.json"):
            return httpx.Response(200, json={"sid": MID, "status": "delivered", "error_code": None})
        return httpx.Response(404, json={"code": 20404})
    s, seen = _carrier(monkeypatch, handler)
    assert s.fetch(MID) == ("found", {"sid": MID, "status": "delivered", "error_code": None})
    assert seen[0].method == "GET"
    assert s.fetch("SM" + "0" * 32) == ("absent", None)
    n = len(seen)
    for bad in ("../Accounts", "SM123", "", None, MID + "/x", "SM" + "g" * 32):
        assert s.fetch(bad) == ("unread", None)                      # never put into a request path
    assert len(seen) == n
    s, _ = _carrier(monkeypatch, lambda r: httpx.Response(200, json={"sid": "SM" + "1" * 32, "status": "delivered"}))
    assert s.fetch(MID) == ("unread", None)                          # a record of another message is not this one's
    s, _ = _carrier(monkeypatch, lambda r: httpx.Response(500, text="oops"))
    assert s.fetch(MID) == ("unread", None)


def test_the_list_of_messages_to_the_owner_says_whether_it_is_whole(monkeypatch):
    from datetime import datetime, timezone

    since = datetime(2026, 12, 16, 13, 30, tzinfo=timezone.utc)
    page = {"messages": [{"sid": MID, "status": "sent"}], "next_page_uri": None}
    s, seen = _carrier(monkeypatch, lambda r: httpx.Response(200, json=page))
    assert s.listed(since) == ([{"sid": MID, "status": "sent"}], True)
    q = dict(seen[0].url.params)
    assert q == {"To": "+15550000002", "DateSent>": "2026-12-16", "PageSize": str(sms.LIST_PAGE)}
    s, _ = _carrier(monkeypatch, lambda r: httpx.Response(200, json={**page, "next_page_uri": "/2010-04-01/next"}))
    assert s.listed(since) == ([{"sid": MID, "status": "sent"}], False)           # the carrier names a further page
    full = {"messages": [{"sid": MID}] * sms.LIST_PAGE, "next_page_uri": None}
    s, _ = _carrier(monkeypatch, lambda r: httpx.Response(200, json=full))
    assert s.listed(since)[1] is False                               # a full page is never taken for the whole list
    for reply in (httpx.Response(500, text="x"), httpx.Response(200, text="not json"), httpx.Response(200, json=[1]),
                  httpx.Response(200, json={"messages": "none"})):
        s, _ = _carrier(monkeypatch, lambda r, reply=reply: reply)
        assert s.listed(since) is None                               # unreadable is never "empty"
