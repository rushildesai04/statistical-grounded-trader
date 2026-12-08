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
    assert line == ("texts NOT delivered by the carrier since Mon 20:30 ET: 1 of 2 sent: Mon 20:50 \"(7/8) fade exec: 51 trades  more…\" "
                    "(carrier error 30007). Their content is on the site's report page")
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
