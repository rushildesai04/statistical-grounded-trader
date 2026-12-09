"""What the carrier did with our texts (owner 2026-12-08: "verify actual delivery"; real case: part 7 of 8 of the
2026-12-07 nightly report, Twilio status undelivered, error 30007, and nothing said so)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sgt.ops import day_brief, delivery

SINCE = datetime(2026, 12, 7, 20, 30, tzinfo=timezone(timedelta(hours=-5)))


def row(at, status, body, code=None, direction="outbound-api"):
    return {"date_sent": at, "status": status, "error_code": code, "body": body, "direction": direction,
            "to": "+15550000000", "from": "+15551111111", "sid": "SMx"}


ROWS = [row("Tue, 08 Dec 2026 01:50:05 +0000", "delivered", "(1/8) [SGT] report"),
        row("Tue, 08 Dec 2026 01:50:07 +0000", "undelivered", "(7/8) \U0001d5f3\U0001d5ee\U0001d5f1\U0001d5f2 exec: 51 trades https://x.example/secret/ more", 30007),
        row("Tue, 08 Dec 2026 01:10:00 +0000", "undelivered", "before the window", 30007),
        row("Tue, 08 Dec 2026 02:00:00 +0000", "received", "NO 37", direction="inbound"),
        row("not a date", "failed", "no time"), "junk", {"direction": "outbound-api"}]


def test_an_undelivered_text_is_named_with_its_time_and_carrier_error_and_nothing_private():
    line = delivery.line(lambda since: ROWS, SINCE)
    assert line == ("texts NOT delivered by the carrier: 1 of 2 sent since Mon 20:30 ET. Which: Mon 20:50 \"(7/8) fade exec: 51 trades  more…\" "
                    "(carrier error 30007). No later text is confirmed delivered yet. The trades and the latest full "
                    "report are on the site")
    # the text says it in whole sentences: how many, which (time and carrier error, never the body), what is known
    from sgt.ops import needs
    assert needs.classify(line) == needs.ACTION and needs.short(line) == (
        "1 text did not reach your phone: Mon 20:50 (carrier error 30007). No later text is confirmed delivered yet. "
        "The full report is on the site.")
    assert "555" not in line and "secret" not in line and "SMx" not in line
    assert day_brief.ALWAYS.search(line)                                   # texted in full every night while it stands
    assert day_brief.ALWAYS.search("texts NOT delivered today: 1 fade text (send failed)")


def test_all_delivered_is_no_line_and_a_list_that_cannot_be_read_is_never_read_as_delivered():
    assert delivery.line(lambda since: ROWS[:1], SINCE) is None
    assert delivery.line(lambda since: [], SINCE) is None
    assert delivery.line(lambda since: None, SINCE) == delivery.UNREADABLE

    def down(since):
        raise OSError("network")
    assert delivery.line(down, SINCE) == delivery.UNREADABLE and day_brief.ALWAYS.search(delivery.UNREADABLE)
    many = [row("Tue, 08 Dec 2026 01:50:07 +0000", "failed", f"text {i}", 30003) for i in range(7)]
    assert "7 of 7 sent" in delivery.line(lambda since: many, SINCE) and "and 3 more" in delivery.line(lambda since: many, SINCE)


def test_a_text_with_no_receipt_is_named_as_unknown_once_it_is_old_enough_and_never_as_undelivered():
    """Twilio status "sent" = handed to the carrier, no receipt yet. Old enough, it is said (delivery not known); a
    text still in flight is not. Neither wording claims the text failed."""
    rows = [row("Tue, 08 Dec 2026 01:50:05 +0000", "delivered", "(1/1) [SGT] report"),
            row("Tue, 08 Dec 2026 01:50:09 +0000", "sent", "[SGT] nightly https://x.example/secret/report"),
            row("Tue, 08 Dec 2026 04:59:00 +0000", "queued", "just sent")]
    now = datetime(2026, 12, 8, 5, 5, tzinfo=timezone.utc)
    line = delivery.line(lambda since: rows, SINCE, now)
    assert line == ("texts with NO delivery receipt from the carrier: 1 of 3 sent since Mon 20:30 ET; whether they "
                    "arrived is not known. Which: Mon 20:50 \"[SGT] nightly…\" (status sent)")
    assert "NOT delivered" not in line and "secret" not in line
    assert delivery.line(lambda since: rows, SINCE, datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)) is None   # in flight
    both = delivery.line(lambda since: ROWS + rows[1:2], SINCE, now)
    assert both.startswith("texts NOT delivered by the carrier") and ". texts with NO delivery receipt" in both
    assert delivery.unconfirmed(None, SINCE, now) == [] and delivery.unconfirmed("x", SINCE, now) == []


def test_a_status_list_that_was_cut_is_said_and_is_never_read_as_all_delivered():
    full = [row("Tue, 08 Dec 2026 01:50:05 +0000", "delivered", f"text {i}") for i in range(delivery.ROWS_MAX)]
    now = datetime(2026, 12, 8, 5, 5, tzinfo=timezone.utc)
    assert delivery.line(lambda since: full, SINCE, now) == (
        "the text status list was cut at 400 messages: older texts since Mon 20:30 ET were not checked")
    assert delivery.line(lambda since: full[:-1], SINCE, now) is None
