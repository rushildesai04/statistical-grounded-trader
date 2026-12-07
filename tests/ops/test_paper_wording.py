"""One vocabulary for a paper trade's prices, in every text and on the site (owner 2026-12-07).

"Paper short reference" / "paper buy reference" for an entry; "estimated cover" / "estimated sale" for an exit the
live feed gave; "reconstructed exit by rule, not an observed fill" for an exit booked afterwards from the official
tape. "Filled" and "broker-confirmed" are kept for records a broker supplies. Wording only: these tests also pin that
no price, result or state moved with it."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from sgt.fast import fade_texts as ft, tape_check as tc

TEMPLATES = Path(__file__).resolve().parents[2] / "src" / "sgt" / "ops" / "templates"
EXECUTION_WORDS = ("bought back", "→ sold", "Shorted $", "Bought $", "we covered", "we sold", "filled")


def test_a_live_exit_is_an_estimated_cover_with_its_source_and_age_when_they_are_on_record():
    """JLHL 2026-12-07: booked 10.00 = our feed's last trade, 5.757 s old when the monitor decided."""
    src = {"exit_src": "free feed (IEX), latest trade: its last round-lot print", "exit_src_px": 10.0,
           "exit_src_age_s": 5.757, "exit_src_note": "observed"}
    text = ft.out_text({"symbol": "JLHL"}, 8.2, 10.0, "stop", -272.53, -531.34, 2, cost=0.0095198, src=src)
    assert "Paper short reference $8.20 → estimated cover $10.00 (last trade, 6 s old) · 🛑 stop triggered" in text
    assert "    Estimated cover $10.00: 2.0 points beyond the stop · about 1.0 points of costs" in text
    assert not any(w in text for w in EXECUTION_WORDS)
    # the result is the same arithmetic as before: the wording moved nothing
    assert (8.2 - 10.0) / 8.2 - 0.0095198 == pytest.approx(-0.22903199512195133)


def test_an_age_is_never_shown_when_the_price_is_not_an_observed_print():
    base = ft.out_text({"symbol": "X"}, 10.0, 9.0, "60 min", 50.0, 50.0, 1)
    assert "estimated cover $9.00 · ⏰ 60 minutes up" in base and "old)" not in base
    for src in ({"exit_src_age_s": 400.0, "exit_src_note": "carried: no print at this look"}, {"exit_src_age_s": None,
                "exit_src_note": "observed"}, {"exit_src_age_s": "soon", "exit_src_note": "observed"}, {}, None):
        assert "old)" not in ft.out_text({"symbol": "X"}, 10.0, 9.0, "60 min", 50.0, 50.0, 1, src=src)


def test_a_stop_booked_afterwards_is_a_reconstructed_exit_in_the_text_and_in_its_stop_line():
    r = {"symbol": "ICCM", "est_last": 1.08, "est_last_print_at": "2026-12-07T15:13:53.469989+00:00"}
    text = ft.out_text(r, 1.205, 1.446, ft.LATE_STOP, -258.81, -258.81, 1, cost=0.0175028)
    assert "Paper short reference $1.21 → reconstructed exit by rule at $1.45 (the stop level), not an observed fill" in text
    assert "    Reconstructed exit $1.45: at the stop level" in text and "Estimated cover" not in text
    assert "last print before that: $1.08 at 10:13:53 ET" in text
    assert not any(w in text for w in EXECUTION_WORDS)


def test_the_corrections_use_the_same_words_and_the_same_numbers():
    at = datetime(2026, 11, 17, 15, 54, tzinfo=timezone.utc)
    short = tc.correction_text({"symbol": "MPU", "est_exit": 1.70}, 1.54, 1.848, at, -0.21, -27.0, 0.01)
    assert "Paper short reference $1.54; reconstructed exit by rule at $1.848, not an observed fill" in short
    assert "(the estimated cover was $1.7, later)" in short and "Result: -21.0% (-$27)" in short
    assert not any(w in short for w in EXECUTION_WORDS)


def test_the_entry_card_calls_the_entry_price_a_paper_reference():
    entered = ft.ask_text("UP", "volume_spike", 10.0, 5000.0, {}, "", out_at=datetime(2026, 11, 2, 16, 0, tzinfo=timezone.utc))
    asked = ft.ask_text("UP", "volume_spike", 10.0, 5000.0, {}, "")
    assert "💬 Paper short reference $10.00: $5,000 of UP; we make money if it falls" in entered
    assert "💬 Short $5,000 of UP: we make money if it falls" in asked and "reference" not in asked   # not entered yet
    assert "Shorted" not in entered and "filled" not in entered


def test_the_site_templates_keep_filled_for_what_a_broker_would_supply():
    cards = (TEMPLATES / "trade_charts.html").read_text(encoding="utf-8")
    books = (TEMPLATES / "books.html").read_text(encoding="utf-8")
    for old in ("filled at the close", '"filled", e.fill_session', '"entry (official)"', '"exit (live)"', '", filled "'):
        assert old not in cards, old
    for new in ("paper short reference", "paper buy reference", "estimated cover", "estimated sale", "reconstructed exit",
                "booked at the close (paper)", "settled replay"):
        assert new in cards, new
    for old in ("not filled", "waiting for its fill", "the book filled"):
        assert old not in books, old
    assert "not booked yet" in books and "broker-confirmed: none (paper)" in books     # the one place the word belongs
