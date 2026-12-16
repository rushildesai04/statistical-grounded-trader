"""A text that reaches the owner once (owner 2026-12-15: "Persist notification state to prevent duplicate messages
after restarts. Track delivery through the existing receipt mechanism and use bounded retries.")."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from sgt.ops import tracked_text as tt
from sgt.ops.sms import SmsError
from sgt.ops.store import OpsStore

T0 = datetime(2026, 12, 17, 2, 31, 0, tzinfo=timezone.utc)
TEXT = ("SGT short review: the first 25 qualifying trades averaged -6.3% after the model's costs. That is under the "
        "registered -5% pause line. Details: {report}")
SECRET = "https://site.example/" + "s" * 40 + "/"


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


class Carrier:
    """A stand-in for the gateway and its message list. ``fail``: what the next sends raise (popped one by one)."""

    def __init__(self, db=None):
        self.db, self.sent, self.rows, self.reads, self.fail, self.during = db, [], [], 0, [], []

    def send(self, text):
        if self.db is not None:                      # what the store says while the request is on its way
            self.during.append(tt.load(self.db, "k")["phase"])
        if self.fail:
            raise self.fail.pop(0)
        self.sent.append(text)

    def statuses(self, since):
        self.reads += 1
        return self.rows

    def listed(self, minutes, status, body=None, code=None):
        self.rows = [r for r in (self.rows or []) if r["date_sent"] != format_datetime(at(minutes))] if self.rows else []
        self.rows.insert(0, {"date_sent": format_datetime(at(minutes)), "status": status, "error_code": code,
                             "body": body or tt.fill(TEXT), "direction": "outbound-api", "sid": "SMsecret"})


@pytest.fixture()
def db(tmp_path, monkeypatch):
    from sgt.ops import chartserver

    monkeypatch.setattr(chartserver, "link", lambda base=None: SECRET)
    return OpsStore(tmp_path / "ops.db")


def phase(db):
    return tt.load(db, "k")["phase"]


def test_a_key_is_queued_once_and_sent_once_whatever_the_number_of_runs(db):
    c = Carrier(db)
    assert tt.queue(db, "k", TEXT, T0) is True and tt.queue(db, "k", "another text", at(1)) is False
    assert tt.open_keys(db) == ["k"] and tt.load(db, "k")["text"] == TEXT
    assert tt.step(db, c, at(1)) == [("k", "sent")]
    assert c.during == ["sending"]                    # the attempt was on record before the request left
    for m in (1.5, 2, 2.5, 3, 4, 5, 60, 600):
        tt.step(db, c, at(m))
    assert len(c.sent) == 1 and c.sent[0].endswith(f"Details: {SECRET}report")
    assert tt.queue(db, "k", TEXT, at(700)) is False and len(c.sent) == 1          # also after it is closed or old


def test_the_secret_link_is_put_in_at_the_send_and_is_never_stored_or_audited(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    tt.step(db, c, at(1))
    c.listed(1, "delivered")
    tt.step(db, c, at(4))
    with db.read() as k:
        kept = json.dumps([tuple(r) for r in k.execute("SELECT key, value FROM flags")]) + \
            json.dumps([tuple(r) for r in k.execute("SELECT event, detail FROM audit")])
    assert SECRET not in kept and "s" * 40 not in kept and "SMsecret" not in kept and "{report}" in kept
    assert SECRET in c.sent[0]


def test_a_delivery_receipt_closes_it_and_an_idle_minute_reads_nothing_from_the_carrier(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    tt.step(db, c, at(1))
    assert c.reads == 0 and tt.step(db, c, at(2)) == [] and c.reads == 0           # the first read is due at +2 min
    c.listed(1, "sent")
    assert tt.step(db, c, at(3.1)) == [("k", "sent")] and tt.load(db, "k")["status"] == "sent"
    c.listed(1, "delivered")
    assert tt.step(db, c, at(5.2)) == [("k", "delivered")] and tt.open_keys(db) == []
    reads = c.reads
    for m in range(6, 30):
        assert tt.step(db, c, at(m)) == []
    assert c.reads == reads and len(c.sent) == 1 and "delivered (carrier receipt; 1 attempt)" == tt.said(tt.load(db, "k"))


def test_a_job_that_died_after_the_request_finds_its_text_in_the_carriers_list_and_does_not_send_again(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    assert tt._claim(db, "k", "queued", at(1))["attempts"] == 1       # ... and the job is killed here, after the request
    c.listed(1, "sent")                                              # the carrier has it
    assert tt.step(db, c, at(3.5)) == [("k", "sent")] and c.sent == []
    c.listed(1, "delivered")
    assert tt.step(db, c, at(6)) == [("k", "delivered")] and c.sent == []


def test_a_job_that_died_before_the_request_sends_again_only_once_the_carriers_list_shows_nothing(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    tt._claim(db, "k", "queued", at(1))                              # killed before the request: nothing is out
    c.rows = []
    for m in (3.5, 6, 9):                                            # the list is readable and does not hold it: wait
        assert tt.step(db, c, at(m)) == [] and c.sent == [] and phase(db) == "sending"
    c.rows = None                                                    # an unreadable list is never "it was not sent"
    assert tt.step(db, c, at(11.5)) == [] and c.sent == []
    c.rows = []
    assert tt.step(db, c, at(14)) == [("k", "retry")]
    assert tt.step(db, c, at(15)) == [] and c.sent == []             # the gap between attempts holds
    assert tt.step(db, c, at(19.1)) == [("k", "sent")] and len(c.sent) == 1 and tt.load(db, "k")["attempts"] == 2


def test_two_jobs_cannot_both_take_the_same_attempt(db):
    tt.queue(db, "k", TEXT, T0)
    assert tt._claim(db, "k", "queued", at(1)) is not None and tt._claim(db, "k", "queued", at(1)) is None


def test_a_refused_request_is_tried_three_times_five_minutes_apart_and_then_closed_as_failed(db):
    c = Carrier()
    c.fail = [SmsError(400), SmsError(429), SmsError(400), SmsError(400)]
    tt.queue(db, "k", TEXT, T0)
    assert tt.step(db, c, at(1)) == [("k", "retry")]
    assert tt.step(db, c, at(3)) == [] and len(c.fail) == 3          # not before the gap
    assert tt.step(db, c, at(6.1)) == [("k", "retry")]
    assert tt.step(db, c, at(11.2)) == [("k", "failed")] and tt.open_keys(db) == []
    for m in (12, 20, 60, 2000):
        assert tt.step(db, c, at(m)) == []
    assert len(c.fail) == 1 and c.sent == [] and tt.load(db, "k")["attempts"] == tt.MAX_TRIES == 3
    assert tt.said(tt.load(db, "k")) == "NOT delivered after 3 attempts: refused by the gateway (HTTP 400)"


def test_an_undelivered_verdict_is_sent_again_and_the_new_attempt_is_judged_by_its_own_row(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    tt.step(db, c, at(1))
    c.listed(1, "undelivered", code=30007)
    assert tt.step(db, c, at(3.1)) == [("k", "retry")] and tt.load(db, "k")["error_code"] == 30007
    assert tt.step(db, c, at(8.2)) == [("k", "sent")] and len(c.sent) == 2
    assert tt.step(db, c, at(10.3)) == [] and phase(db) == "sent"     # the old undelivered row is not this attempt's
    c.listed(8.2, "delivered")
    assert tt.step(db, c, at(12.4)) == [("k", "delivered")] and len(c.sent) == 2
    assert tt.said(tt.load(db, "k")) == "delivered (carrier receipt; 2 attempts)"


def test_a_text_with_no_receipt_is_never_sent_again_and_is_closed_as_unknown_after_a_day(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    tt.step(db, c, at(1))
    c.listed(1, "sent")                                              # handed to the carrier; no receipt ever comes
    m = 2.0
    while m < 24 * 60 + 40:
        tt.step(db, c, at(m))
        m += 1.0
    st = tt.load(db, "k")
    assert st["phase"] == "no_receipt" and len(c.sent) == 1 and tt.open_keys(db) == []
    assert c.reads <= 15 + 48 + 2                                    # every 2 min for half an hour, then twice an hour
    assert "whether it arrived is not known" in tt.said(st) and "delivered" not in tt.said(st).split("no delivery")[0]


def test_a_network_error_at_the_send_is_resolved_by_the_carriers_list_never_by_a_blind_second_send(db):
    c = Carrier()
    c.fail = [httpx.ConnectError("boom")]
    tt.queue(db, "k", TEXT, T0)
    assert tt.step(db, c, at(1)) == [("k", "sending")] and c.sent == []
    c.listed(1, "delivered")                                         # it had gone out after all
    assert tt.step(db, c, at(3.1)) == [("k", "delivered")] and c.sent == []
    assert tt.load(db, "k")["attempts"] == 1


def test_an_unreadable_carrier_list_is_never_read_as_delivered_and_never_triggers_a_send(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    tt.step(db, c, at(1))
    c.rows = None
    for m in (3.1, 5.2, 40, 75):
        assert tt.step(db, c, at(m)) == []
    assert phase(db) == "sent" and len(c.sent) == 1 and tt.said(tt.load(db, "k")).startswith("sent, receipt awaited")
    c.rows = ["junk", {"direction": "outbound-api", "status": "delivered"}, {"direction": "inbound", "body": tt.fill(TEXT),
                                                                         "date_sent": format_datetime(at(1)), "status": "delivered"}]
    assert tt.step(db, c, at(110)) == [] and phase(db) == "sent"     # malformed rows and the owner's own texts are not ours


def test_two_open_texts_that_begin_alike_are_each_judged_by_their_own_row(db):
    c = Carrier()
    a = "SGT short review, corrected (an earlier trade was priced later): the first 25 averaged -1.4%. Details: {report}"
    b = "SGT short review, corrected (an earlier trade was priced later): the first 25 averaged -6.0%. Details: {report}"
    tt.queue(db, "a", a, T0)
    tt.queue(db, "b", b, T0)
    assert tt.step(db, c, at(1)) == [("a", "sent"), ("b", "sent")]
    c.listed(1, "undelivered", body=tt.fill(b), code=30007)          # only the second one failed
    assert tt.step(db, c, at(3.1)) == [("b", "retry")] and tt.load(db, "a")["phase"] == "sent"
    c.rows.insert(0, {**c.rows[0], "status": "delivered", "body": "Sent from a trial account - " + tt.fill(a)})
    assert tt.step(db, c, at(5.2)) == [("a", "delivered")]           # a prefix the gateway adds does not hide it


def test_only_one_message_and_a_bounded_number_of_open_texts(db, monkeypatch):
    with pytest.raises(ValueError):
        tt.queue(db, "long", "x" * 1600, T0)
    with pytest.raises(ValueError):
        tt.queue(db, "empty", "  ", T0)
    monkeypatch.setattr(tt, "KEYS_MAX", 2)
    assert tt.queue(db, "a", "one", T0) and tt.queue(db, "b", "two", T0)
    with pytest.raises(ValueError):
        tt.queue(db, "c", "three", T0)
    assert tt.load(db, "c") is None and tt.load(db, "long") is None


def test_one_text_that_cannot_be_advanced_never_stops_the_others_and_a_damaged_state_is_not_sent(db):
    c = Carrier()
    tt.queue(db, "bad", "first", T0)
    tt.queue(db, "k", TEXT, T0)
    db.set_flag(tt.FLAG + "bad", "{not json")
    assert tt.step(db, c, at(1)) == [("k", "sent")] and len(c.sent) == 1 and tt.open_keys(db) == ["k"]
    assert tt.said(None) == "not queued"
