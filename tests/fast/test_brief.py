"""The short trade texts (owner 2026-12-08: "I should understand each message in approximately ten seconds").

What the texts must still say (risk, uncertainty, what kind of record a figure is) and what they must never say (a
fill, a capped loss, a past average as a forecast, an invented reason) is pinned here, with their real lengths."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from sgt.fast import brief, fade_texts, tape_check
from sgt.ops.sms_style import UNITS_MAX, bold, parts, units

ET = ZoneInfo("America/New_York")
OUT = datetime(2026, 12, 8, 10, 38, tzinfo=ET)
LINK = "https://example.invalid/" + "t" * 40 + "/"
NEVER = ("filled", "fill at", "capped", "guarantee", "win rate", "past ", "avg", "tested", "bought back", "we covered",
         "we sold", "will ", "expected")


def every_text() -> dict[str, str]:
    late = {"at": datetime(2026, 12, 7, 10, 1, tzinfo=ET), "found_at": datetime(2026, 12, 7, 10, 17, tzinfo=ET),
            "last": 1.08, "last_at": datetime(2026, 12, 7, 10, 13, 53, tzinfo=ET).isoformat(), "open_through": False}
    return {
        "short entry": "[SGT] " + brief.short_entry("TWG", "volume_increasing", 3.13, 1190.0, OUT, chg_day=0.62,
                                                    link=LINK) + "\nNothing to do. To exit early, reply NO 37.",
        "short entry, warnings": "[SGT] " + brief.short_entry(
            "CIGL", "resumed", 4.96, 1190.0, OUT, link=LINK, warnings=brief.short_warnings(
                {"ib_avail": 0}, {"news": None, "filings": {"dilution_30d": True, "dilution_form": "S-1",
                                                           "dilution_days": 12}}, 400.0)),
        "long entry": brief.long_entry("JZ", "base break", 1.11, 379.0, 1.07, 1.19, OUT, test_size=True, link=LINK,
                                       basis="the break candle's close", warnings=brief.long_warnings(
                                           {"venue_ask": 1.13, "venue_ask_vs_booked": 0.018, "venue_covers_order": False})),
        "winner": brief.exit_text("short", "TWG", usd=123.0, pct=0.1034, cost=0.01, entry=3.13, exit_px=2.775,
                                  why="60 min", stop=3.756, age_s=179.6, observed=True, link=LINK,
                                  day=brief.day_words("shorts", 1, 123.0)),
        "loser at the stop": brief.exit_text("short", "JLHL", usd=-273.0, pct=-0.229, cost=0.013, entry=2.0,
                                             exit_px=2.432, why="stop", stop=2.4, age_s=3.0, observed=True, link=LINK,
                                             day=brief.day_words("shorts", 2, -255.0, 1, -40.0)),
        "old print": brief.exit_text("short", "CIGL", usd=-48.0, pct=-0.04, cost=0.012, entry=4.96, exit_px=5.10,
                                     why="60 min", stop=5.952, age_s=3571.5, observed=True, link=LINK, carried=True),
        "delayed reconstructed stop": brief.exit_text("short", "ICCM", usd=-259.0, pct=-0.218, cost=0.018, entry=1.205,
                                                      exit_px=1.446, why=brief.LATE_STOP, stop=1.446, late=late,
                                                      link=LINK, day=brief.day_words("shorts", 1, -259.0)),
        "revised result": brief.correction("long", "ADXN", usd=-17.0, pct=-0.038, was_pct=0.052, cost=0.008,
                                           at=datetime(2026, 11, 12, 10, 4, tzinfo=ET), stop=5.14, exit_px=5.14,
                                           link=LINK),
        "long target": brief.exit_text("long", "ABCD", usd=24.0, pct=0.059, cost=0.008, entry=10.55, exit_px=11.25,
                                       why="target", stop=10.2, target=11.25, source="our live feed's candles",
                                       day=brief.day_words("longs", 1, 24.0), link=LINK),
    }


@pytest.mark.parametrize("name,text", list(every_text().items()), ids=list(every_text()))
def test_every_text_is_one_short_message_with_its_link_and_none_of_the_words_it_must_not_say(name, text):
    # one message part, with room: the old entry card was 1,537 to 1,638 characters and went out in two parts
    assert units(text) <= 700 < UNITS_MAX and parts(text) == [text], name
    assert len(text.split("\n")) <= 10, name                             # four warnings at once is the longest
    assert text.startswith("[SGT] ") and f"Details: {LINK}" in text, name
    low = text.lower()
    for word in NEVER:
        if word == "filled" and "filled inside" in low:
            continue
        assert word not in low, (name, word)
    # a warning always has a line of its own, or leads the whole text (a stale exit price)
    assert text.count("⚠️") == text.count("\n⚠️") + text.startswith("[SGT] ⚠️")


def test_an_entry_says_the_rule_is_generic_and_that_a_stop_is_not_a_limit():
    t = every_text()["short entry"]
    assert t.split("\n") == [
        f"[SGT] 🔻 {bold('Short TWG')}, about $1,190 (paper)",
        "Reference price $3.13.",
        "Why: the alert channel flagged rising volume. The stock is up 62% today. This is our standard rule for these "
        "alerts; there is no reason specific to this stock.",
        "Plan: stop near $3.756 (20% against us), otherwise out by 10:38 ET. A stop is a trigger, not a limit: the loss "
        "can be larger.",
        f"Details: {LINK}",
        "Nothing to do. To exit early, reply NO 37."]
    lg = every_text()["long entry"]
    assert "Reference price $1.11: the break candle's close; not a fill." in lg
    assert 'Why: the stock formed our "base break" setup after its alert. This is a standard rule; there is no reason specific to this stock.' in lg
    assert "⚠️ The one exchange we can see was offering $1.13, 1.8% above the reference price." in lg
    assert "⚠️ That exchange showed fewer shares on offer than this order." in lg


def test_material_warnings_stay_in_the_entry_text_and_none_is_invented():
    assert brief.short_warnings({"ib_avail": 5000, "alp_shortable": 1}, {"news": {"news_own": False}}, 12.0) == []
    assert brief.short_warnings({"ib_avail": 5000, "alp_shortable": 1}, {}, None) == []     # no context asked: no claim
    w = brief.short_warnings({"ib_avail": 0}, {"news": None, "filings": {"dilution_30d": True, "dilution_form": "S-1",
                                                                        "dilution_days": 12}}, 400.0)
    assert w == ["The reference price is a print 7 min old.",
                 "IBKR lists no shares to borrow: a real short may not be possible.",
                 "The news check failed: we do not know whether the company has news today.",
                 "A share registration (S-1) was filed 12 days ago; not read."]
    assert brief.short_warnings({}, {"context_failed": True})[:2] == [
        "Borrow not checked: IBKR's share list was not read.",
        "The news check failed: we do not know whether the company has news today."]
    assert brief.short_warnings({"ib_avail": 900, "alp_shortable": 0, "alp_etb": 0}, {}) == []   # on every stock: not a warning
    assert brief.short_warnings({"ib_avail": 900}, {"news": {"news_own": True}}) == ["The company has news of its own today."]
    # a long: a reference that was not recorded, or cannot be read, is itself the warning
    assert brief.long_warnings(None) == ["The entry reference was not recorded: we do not know how old the reference price was."]
    assert brief.long_warnings({"venue_ask_vs_booked": "x", "venue_ask": 1}) == ["The entry reference could not be read in full."]
    assert brief.long_warnings({"last_px": 10.61, "last_vs_booked": 0.0057}) == []        # inside the wording line
    assert brief.long_warnings({"last_px": 10.40, "last_vs_booked": -0.0142}) == [
        "Our feed's last trade was $10.40, 1.4% below the reference price."]


def test_an_exit_says_what_happened_how_the_price_is_known_and_never_a_fill():
    t = every_text()
    assert t["loser at the stop"].split("\n")[:3] == [
        f"[SGT] 🛑 {bold('JLHL short')} closed with an estimated {bold('$273 loss')} (22.9% after costs).",
        "The price rose through our stop ($2.40).",
        "The exit estimate is $2.432, 1.6 points worse than the stop. A stop is a trigger, not a limit; an actual broker "
        "fill could differ."]
    assert "Today's shorts so far: 2 closed, -$255; 1 still open (-$40 at its last print)." in t["loser at the stop"]
    assert t["winner"].split("\n")[:3] == [
        f"[SGT] 🟢 {bold('TWG short')} closed with an estimated {bold('$123 gain')} (10.3% after costs).",
        "It reached its 60-minute time limit. The price went from $3.13 to $2.775.",
        "The exit estimate uses a market print at $2.775 (3 min old); an actual broker fill could differ."]
    assert "⚠️" not in t["winner"]                                          # 3 minutes: said, not a warning
    # an hour-old price at the exit (CIGL 2026-12-08) leads the text as a stale price; no price move is claimed
    assert t["old print"].startswith(f"[SGT] ⚠️ {bold('CIGL short')} closed on a STALE price. Estimated ")
    assert "was 60 min old at the exit, so the price at the exit is not known" in t["old print"]
    # no price read at the exit and no time on record for the one carried: said, with its own warning line
    c = brief.exit_text("short", "X", usd=-5.0, pct=-0.01, cost=0.01, entry=1.0, exit_px=1.0, why="60 min", observed=False,
                        carried=True)
    assert "No new price was read at the exit, so the estimate uses the last price our feed had seen, $1.00;" in c
    assert "⚠️ The time of that price is not on record, so its age is unknown." in c
    assert "before costs" in brief.exit_text("long", "X", usd=1.0, pct=0.01, cost=0.0, entry=1.0, exit_px=1.01, why="time")
    assert "Exit reason on record: something new." in brief.exit_text(
        "short", "X", usd=1.0, pct=0.01, cost=0.01, entry=1.0, exit_px=0.98, why="something new")


def test_a_result_booked_afterwards_is_a_reconstructed_result_and_never_a_close():
    t = every_text()["delayed reconstructed stop"]
    assert t.split("\n")[:3] == [
        f"[SGT] 🛑 {bold('ICCM short')}: reconstructed result, an estimated {bold('$259 loss')} (21.8% after costs).",
        "The official tape crossed our stop ($1.446) at 10:01 ET. Our live feed did not show it; it was booked 16 min "
        "later.",
        "The price used is the rule's (the stop level, $1.446), not an observed fill. Our live feed last showed $1.08 at "
        "10:13 ET."]
    assert "closed" not in t.split("Today's")[0] and "cover" not in t
    # nothing on record about our own feed: nothing is said about it, and nothing is guessed
    bare = brief.exit_text("short", "X", usd=-1.0, pct=-0.2, cost=0.0, entry=1.0, exit_px=1.3, why=brief.LATE_STOP,
                           stop=1.2, late={"open_through": True})
    assert "that minute's open, beyond the stop, $1.30" in bare and "last showed" not in bare and " at " not in bare.split("\n")[1]
    c = every_text()["revised result"]
    assert c.startswith(f"[SGT] ✏️ {bold('Correction: ADXN long')} is now an estimated {bold('$17 loss')} "
                        "(3.8% after costs), not the +5.2% texted earlier.")
    assert "A late correction, not stop protection." in c


def test_the_words_this_module_shares_with_the_books_are_the_books_own():
    assert brief.LATE_STOP == tape_check.LATE == fade_texts.LATE_STOP
    assert brief.age(None) == "" and brief.age(-5) == "" and brief.age("x") == ""
    assert (brief.age(45), brief.age(179.6), brief.age(3571.5)) == ("45 s old", "3 min old", "60 min old")
    assert brief.px(None) == "n/a" and brief.px(0.4567) == "$0.4567" and brief.px(3.756) == "$3.756" and brief.px(3.13) == "$3.13" and brief.px(12.345) == "$12.35"
    assert brief.day_words("shorts", 0, 0.0) == "Today's shorts so far: 0 closed, +$0."
    now = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
    assert brief._last_seen({"last": 1.08, "last_at": "not a time"}) == " Our live feed last showed $1.08."
    assert brief._last_seen({"last": 1.08, "last_at": (now - timedelta(minutes=1)).replace(tzinfo=None).isoformat()}) \
        == " Our live feed last showed $1.08."


def test_an_exit_priced_from_an_old_print_leads_with_the_stale_flag_and_claims_no_price_move():
    # owner 2026-12-08 (CIGL: a 60-minute exit priced from a print 3,571 s old): the flag leads the text
    t = brief.exit_text("short", "CIGL", usd=-54.0, pct=-0.046, cost=0.018, entry=4.96, exit_px=5.10, why="60 min",
                        stop=5.952, age_s=3571.5, observed=True, day="Today's shorts so far: 2 closed, +$60.", link=LINK)
    lines = t.split("\n")
    assert lines[0] == (f"[SGT] ⚠️ {bold('CIGL short')} closed on a STALE price. Estimated {bold('$54 loss')} "
                        "(4.6% after costs): not reliable.")
    assert lines[1] == "It reached its 60-minute time limit."
    assert lines[2] == ("Our feed's last print ($5.10) was 60 min old at the exit, so the price at the exit is not known. "
                        "Paper reference $4.96. Tonight's settled result replaces this estimate.")
    assert "went from" not in t and "filled" not in t.lower() and units(t) <= UNITS_MAX and len(parts(t)) == 1
    # a print three minutes old is an estimate with its age, not the stale wording
    t = brief.exit_text("short", "TWG", usd=114.0, pct=0.096, cost=0.018, entry=3.13, exit_px=2.775, why="60 min",
                        stop=3.756, age_s=180.0, observed=True, link=LINK)
    assert "STALE" not in t and "(3 min old)" in t and t.startswith(f"[SGT] 🟢 {bold('TWG short')} closed with an estimated")
    # the compact stand-in: recorded figures as handed over, nothing computed, one short part
    b = brief.basic("Short TWG (paper)", [("reference price", 3.13), ("out by", None), ("about", "$1,191")], LINK)
    assert b.split("\n") == ["[SGT] ⚠️ Short TWG (paper)", "reference price 3.13; about $1,191.",
                              "The usual text could not be built (fault logged); these are the recorded figures.",
                              f"Details: {LINK}"]
    assert brief.basic("x", [], tag=False).split("\n")[:2] == ["⚠️ x", "No figures could be read."]
