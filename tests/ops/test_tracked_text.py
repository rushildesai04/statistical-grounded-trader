"""A text that reaches the owner once (owner 2026-12-15: "Persist notification state to prevent duplicate messages
after restarts. Track delivery through the existing receipt mechanism and use bounded retries."; 2026-12-16: ""not
listed after 10 minutes" is not a confirmed failure. ... preserve an unknown state, continue reconciliation, and report
unresolved delivery without blindly resending. Retry only when evidence establishes that the earlier attempt cannot
still deliver.")."""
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


class Lost(httpx.ConnectError):
    """No answer came back from the gateway. ``created``: whether it made the message all the same."""

    def __init__(self, created: bool):
        super().__init__("boom")
        self.created = created


class Carrier:
    """A stand-in for the gateway: its answer to a send, its record of one message, its list of messages to the owner.
    ``fail``: what the next sends raise (popped one by one). ``now``: the carrier's clock (set by ``step``)."""

    def __init__(self, db=None):
        self.db, self.sent, self.msgs, self.fail, self.during, self.validity = db, [], {}, [], [], []
        self.fetched, self.lists, self.now = [], 0, T0
        self.readable, self.whole, self.gives_id, self.extra = True, True, True, []

    def _make(self, body):
        mid = f"SM{len(self.msgs) + 1:032x}"
        self.msgs[mid] = {"sid": mid, "status": "queued", "error_code": None, "body": body,
                          "direction": "outbound-api", "date_sent": format_datetime(self.now)}
        return mid

    def send_one(self, body, validity_s=None):
        if self.db is not None:                      # what the store says while the request is on its way
            self.during.append(tt.load(self.db, "k")["phase"])
        self.validity.append(validity_s)
        if self.fail:
            exc = self.fail.pop(0)
            if getattr(exc, "created", False):
                self._make(body)
            raise exc
        self.sent.append(body)
        mid = self._make(body)
        return {"id": mid if self.gives_id else None, "status": "queued"}

    def fetch(self, mid):
        self.fetched.append(mid)
        if not self.readable:
            return "unread", None
        return ("found", dict(self.msgs[mid])) if mid in self.msgs else ("absent", None)

    def listed(self, since):
        self.lists += 1
        if not self.readable:
            return None
        return self.extra + [dict(m) for m in reversed(list(self.msgs.values()))], self.whole

    def set(self, status, n=-1, code=None):
        m = list(self.msgs.values())[n]
        m.update(status=status, error_code=code)

    @property
    def reads(self):
        return len(self.fetched) + self.lists


def step(db, c, minutes):
    c.now = at(minutes)
    return tt.step(db, c, at(minutes))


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
    assert step(db, c, 1) == [("k", "sent")]
    assert c.during == ["sending"]                    # the attempt was on record before the request left
    assert c.validity == [900] == [tt.VALIDITY.total_seconds()]       # the carrier's own limit goes with every request
    for m in (1.5, 2, 2.5, 3, 4, 5, 60, 600):
        step(db, c, m)
    assert len(c.sent) == 1 and c.sent[0].endswith(f"Details: {SECRET}report")
    assert tt.queue(db, "k", TEXT, at(700)) is False and len(c.sent) == 1          # also after it is closed or old


def test_the_secret_link_is_never_stored_and_the_carriers_id_is_kept_in_the_state_only(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    step(db, c, 1)
    c.set("delivered")
    step(db, c, 4)
    with db.read() as k:
        flags = json.dumps([tuple(r) for r in k.execute("SELECT key, value FROM flags")])
        audit = json.dumps([tuple(r) for r in k.execute("SELECT event, detail FROM audit")])
    mid = next(iter(c.msgs))
    assert SECRET not in flags + audit and "s" * 40 not in flags + audit and "{report}" in flags
    assert mid in flags and mid not in audit and tt.load(db, "k")["message_id"] == mid
    assert SECRET in c.sent[0]


def test_a_delivery_receipt_is_read_by_the_carriers_id_and_an_idle_minute_reads_nothing(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    step(db, c, 1)
    assert c.reads == 0 and step(db, c, 2) == [] and c.reads == 0                  # the first read is due at +2 min
    c.set("sent")
    assert step(db, c, 3.1) == [("k", "sent")] and tt.load(db, "k")["status"] == "sent"
    c.set("delivered")
    assert step(db, c, 5.2) == [("k", "delivered")] and tt.open_keys(db) == []
    assert c.lists == 0 and set(c.fetched) == set(c.msgs)             # looked up by its id, never searched in a list
    reads = c.reads
    for m in range(6, 30):
        assert step(db, c, m) == []
    assert c.reads == reads and len(c.sent) == 1 and "delivered (carrier receipt; 1 attempt)" == tt.said(tt.load(db, "k"))


def test_a_job_that_died_after_the_request_finds_its_text_in_the_carriers_list_and_does_not_send_again(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    assert tt._claim(db, "k", "queued", at(1))["attempts"] == 1       # ... and the job is killed here, after the request
    c.now = at(1)
    mid = c._make(tt.fill(TEXT))                                     # the carrier has it
    c.set("sent")
    assert step(db, c, 3.5) == [("k", "sent")] and c.sent == [] and c.lists == 1
    assert tt.load(db, "k")["message_id"] == mid                     # found by its words; followed by its id from here
    c.set("delivered")
    assert step(db, c, 6) == [("k", "delivered")] and c.sent == [] and c.lists == 1 and c.fetched == [mid]


def test_an_attempt_with_no_answer_is_unknown_and_absence_from_the_list_alone_never_sends_it_again(db):
    """Owner 2026-12-16: "not listed after 10 minutes" is not a confirmed failure."""
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    tt._claim(db, "k", "queued", at(1))                              # killed around the request: nothing is known
    assert step(db, c, 3.5) == [("k", "unknown")] and c.sent == []
    for m in (6, 9, 11.5, 14, 20, 30, 44):                           # readable, whole, and it is not there: still unknown
        assert step(db, c, m) == [] and c.sent == [] and phase(db) == "unknown"
    assert "NOT KNOWN yet" in tt.said(tt.load(db, "k")) and tt.open_keys(db) == ["k"]
    c.readable = False                                               # past the limit, but the list cannot be read
    assert step(db, c, 76) == [] and phase(db) == "unknown"
    c.readable, c.whole = True, False                                # ... or is not the whole list: absence says nothing
    assert step(db, c, 106.5) == [] and phase(db) == "unknown" and tt.load(db, "k")["looked"] == "absent, list not whole"
    c.whole = True                                                   # the whole list, 45 min or more after the attempt
    assert step(db, c, 137) == [("k", "retry")] and "cannot deliver any more" in tt.load(db, "k")["note"]
    assert step(db, c, 138) == [] and c.sent == []                   # the gap between attempts holds
    assert step(db, c, 142.1) == [("k", "sent")] and len(c.sent) == 1 and tt.load(db, "k")["attempts"] == 2


def test_the_evidence_is_the_carriers_limit_plus_a_margin_not_a_guess(db):
    c = Carrier()
    c.fail = [Lost(created=False)]
    tt.queue(db, "k", TEXT, T0)
    assert step(db, c, 1) == [("k", "unknown")] and c.sent == []
    edge = 1 + (tt.VALIDITY + tt.ABSENT_MARGIN).total_seconds() / 60
    m = 3.0
    while m < edge:                                                  # every minute up to the limit plus the margin
        assert step(db, c, m) == [] and phase(db) == "unknown", m
        m += 1.0
    assert c.sent == [] and tt.load(db, "k")["attempts"] == 1
    for m in (edge + 30, edge + 31):                                 # the next read of the list after it
        step(db, c, m)
    assert phase(db) == "retry" and c.sent == []
    step(db, c, edge + 37)
    assert len(c.sent) == 1 and tt.load(db, "k")["attempts"] == 2


def test_an_unknown_attempt_that_cannot_be_reconciled_is_closed_unresolved_and_never_sent_again(db):
    c = Carrier()
    c.fail = [Lost(created=False)]
    c.whole = False                                                  # the list is never whole: absence proves nothing
    tt.queue(db, "k", TEXT, T0)
    step(db, c, 1)
    m = 2.0
    while m < 24 * 60 + 40:
        step(db, c, m)
        m += 1.0
    st = tt.load(db, "k")
    assert st["phase"] == "unresolved" and c.sent == [] and tt.open_keys(db) == [] and st["attempts"] == 1
    assert c.lists <= 15 + 48 + 2                                    # every 2 min for half an hour, then twice an hour
    assert tt.said(st) == ("delivery UNRESOLVED after 24 h (1 attempt): whether it was sent is not known; it was not "
                           "sent again")


def test_a_state_left_by_the_earlier_build_carries_no_limit_and_is_never_sent_again_on_absence(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    st = tt._claim(db, "k", "queued", at(1))
    st.pop("validity_s")                                             # the build before 2026-12-16 sent no ValidityPeriod
    db.set_flag(tt.FLAG + "k", json.dumps(st))
    for m in (3.5, 14, 60, 200, 900):
        step(db, c, m)
    assert phase(db) == "unknown" and c.sent == []
    step(db, c, 24 * 60 + 5)
    assert phase(db) == "unresolved" and c.sent == []


def test_two_jobs_cannot_both_take_the_same_attempt(db):
    tt.queue(db, "k", TEXT, T0)
    assert tt._claim(db, "k", "queued", at(1)) is not None and tt._claim(db, "k", "queued", at(1)) is None


def test_a_refused_request_is_tried_three_times_five_minutes_apart_and_then_closed_as_failed(db):
    c = Carrier()
    c.fail = [SmsError(400), SmsError(429), SmsError(400), SmsError(400)]
    tt.queue(db, "k", TEXT, T0)
    assert step(db, c, 1) == [("k", "retry")]
    assert step(db, c, 3) == [] and len(c.fail) == 3                 # not before the gap
    assert step(db, c, 6.1) == [("k", "retry")]
    assert step(db, c, 11.2) == [("k", "failed")] and tt.open_keys(db) == []
    for m in (12, 20, 60, 2000):
        assert step(db, c, m) == []
    assert len(c.fail) == 1 and c.sent == [] and tt.load(db, "k")["attempts"] == tt.MAX_TRIES == 3
    assert tt.said(tt.load(db, "k")) == ("NOT delivered after 3 attempts: refused by the gateway (HTTP 400): no message "
                                         "was created")


def test_a_gateway_error_answer_is_unknown_not_a_refusal(db):
    c = Carrier()
    c.fail = [SmsError(503)]
    tt.queue(db, "k", TEXT, T0)
    assert step(db, c, 1) == [("k", "unknown")]
    assert step(db, c, 6.1) == [] and step(db, c, 11.2) == [] and c.sent == [] and tt.load(db, "k")["attempts"] == 1


def test_an_undelivered_verdict_is_sent_again_and_the_new_attempt_is_judged_by_its_own_record(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    step(db, c, 1)
    c.set("undelivered", code=30007)
    assert step(db, c, 3.1) == [("k", "retry")] and tt.load(db, "k")["error_code"] == 30007
    assert step(db, c, 8.2) == [("k", "sent")] and len(c.sent) == 2
    assert step(db, c, 10.3) == [] and phase(db) == "sent"            # the old undelivered message is not this attempt's
    first, second = list(c.msgs)
    assert tt.load(db, "k")["message_id"] == second and c.msgs[first]["status"] == "undelivered"
    c.set("delivered")
    assert step(db, c, 12.4) == [("k", "delivered")] and len(c.sent) == 2
    assert tt.said(tt.load(db, "k")) == "delivered (carrier receipt; 2 attempts)"


def test_a_text_with_no_receipt_is_never_sent_again_and_is_closed_as_no_receipt_after_a_day(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    step(db, c, 1)
    c.set("sent")                                                    # handed to the carrier; no receipt ever comes
    m = 2.0
    while m < 24 * 60 + 40:
        step(db, c, m)
        m += 1.0
    st = tt.load(db, "k")
    assert st["phase"] == "no_receipt" and len(c.sent) == 1 and tt.open_keys(db) == []
    assert c.reads <= 15 + 48 + 2                                    # every 2 min for half an hour, then twice an hour
    assert "whether it arrived is not known" in tt.said(st) and "delivered" not in tt.said(st).split("no delivery")[0]


def test_a_send_with_no_answer_whose_message_exists_is_found_and_never_sent_a_second_time(db):
    c = Carrier()
    c.fail = [Lost(created=True)]
    tt.queue(db, "k", TEXT, T0)
    assert step(db, c, 1) == [("k", "unknown")] and c.sent == []
    c.set("delivered")                                               # it had gone out after all
    assert step(db, c, 3.1) == [("k", "delivered")] and c.sent == []
    assert tt.load(db, "k")["attempts"] == 1 and len(c.msgs) == 1


def test_an_unreadable_record_is_never_read_as_delivered_and_never_triggers_a_send(db):
    c = Carrier()
    tt.queue(db, "k", TEXT, T0)
    step(db, c, 1)
    c.readable = False
    for m in (3.1, 5.2, 40, 75):
        assert step(db, c, m) == []
    assert phase(db) == "sent" and len(c.sent) == 1 and tt.said(tt.load(db, "k")).startswith("sent, receipt awaited")
    c.readable = True
    mid = tt.load(db, "k")["message_id"]
    del c.msgs[mid]                                                  # the carrier answers "no such message" for its own id
    assert step(db, c, 110) == [] and phase(db) == "sent" and len(c.sent) == 1     # that is not a failure either


def test_an_accepted_message_without_an_id_is_followed_by_its_words_and_other_rows_are_not_ours(db):
    c = Carrier()
    c.gives_id = False
    tt.queue(db, "k", TEXT, T0)
    assert step(db, c, 1) == [("k", "sent")] and tt.load(db, "k")["message_id"] is None
    real = dict(next(iter(c.msgs.values())))
    c.msgs.clear()
    c.extra = ["junk", {"direction": "outbound-api", "status": "delivered"},
               {"direction": "inbound", "body": tt.fill(TEXT), "date_sent": format_datetime(at(1)), "status": "delivered"}]
    assert step(db, c, 3.1) == [] and phase(db) == "sent"            # malformed rows and the owner's own texts are not ours
    c.extra = [{**real, "status": "delivered"}]
    assert step(db, c, 5.2) == [("k", "delivered")] and len(c.sent) == 1 and c.fetched == []


def test_two_open_texts_that_begin_alike_are_each_judged_by_their_own_row(db):
    c = Carrier()
    c.gives_id = False                                               # both are found by their words
    a = "SGT short review, corrected (an earlier trade was priced later): the first 25 averaged -1.4%. Details: {report}"
    b = "SGT short review, corrected (an earlier trade was priced later): the first 25 averaged -6.0%. Details: {report}"
    tt.queue(db, "a", a, T0)
    tt.queue(db, "b", b, T0)
    c.now = at(1)
    assert tt.step(db, c, at(1)) == [("a", "sent"), ("b", "sent")]
    c.set("undelivered", n=1, code=30007)                            # only the second one failed
    assert step(db, c, 3.1) == [("b", "retry")] and tt.load(db, "a")["phase"] == "sent"
    first = list(c.msgs.values())[0]
    first.update(status="delivered", body="Sent from a trial account - " + tt.fill(a))
    assert step(db, c, 5.2) == [("a", "delivered")]                  # a prefix the gateway adds does not hide it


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
    assert step(db, c, 1) == [("k", "sent")] and len(c.sent) == 1 and tt.open_keys(db) == ["k"]
    assert tt.said(None) == "not queued"


def test_the_states_are_read_by_prefix_for_the_report(db, monkeypatch):
    tt.queue(db, "selftest_2026-12-16", "a test", T0)
    tt.queue(db, "k", TEXT, T0)
    db.set_flag(tt.FLAG + "broken", "{not json")
    assert [s["key"] for s in tt.states(db, "selftest_")] == ["selftest_2026-12-16"]
    assert [s["key"] for s in tt.states(db)] == ["selftest_2026-12-16", "k"]         # the highest keys first
    tt.queue(db, "selftest_2026-12-17", "a later test", T0)
    monkeypatch.setattr(tt, "STATES_MAX", 1)
    assert [s["key"] for s in tt.states(db, "selftest_")] == ["selftest_2026-12-17"]   # a dated key's newest is kept
    assert tt.states(db, "nothing") == []


def test_a_text_with_no_words_before_its_link_is_never_matched_to_somebody_elses_row(db):
    c = Carrier()
    c.now = at(1)
    c._make("any other text to the owner")
    assert tt._found(c.listed(at(0))[0], "{report} only a link", at(0)) is None
    assert tt._found(c.listed(at(0))[0], "any other text {report}", at(0)) is not None
