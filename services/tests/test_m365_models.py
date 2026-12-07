"""M365 connector value objects (spec m365-connector R-1, R-7, R-8).

Covers input validation (CalendarWindow, OutgoingMail, NewEvent, schedule addresses),
UTC conversion helpers, e-mail masking and the tolerant ``from_graph`` parsers.
Pure unit tests: no network, no clock, no DB.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.m365_connector.models import (
    CalendarEvent,
    CalendarWindow,
    M365InputError,
    MailMessage,
    NewEvent,
    OutgoingMail,
    Profile,
    ScheduleEntry,
    mask_email,
    to_graph_datetime,
    to_graph_utc_text,
    validate_schedule_addresses,
)

UTC = timezone.utc
T0 = datetime(2026, 11, 11, 9, 0, tzinfo=UTC)
T1 = T0 + timedelta(hours=1)
GMT7 = timezone(timedelta(hours=7))


def _mail(**kw):
    base = {"to": ("a@x.com",), "subject": "hi", "body": "b"}
    base.update(kw)
    return OutgoingMail(**base)


def _event(**kw):
    base = {"subject": "s", "start": T0, "end": T1}
    base.update(kw)
    return NewEvent(**base)


# ── CalendarWindow ──────────────────────────────────────────────────────────
def test_window_rejects_naive_start():
    with pytest.raises(M365InputError):
        CalendarWindow(datetime(2026, 1, 1), T1)


def test_window_rejects_naive_end():
    with pytest.raises(M365InputError):
        CalendarWindow(T0, datetime(2027, 1, 1))


@pytest.mark.parametrize("end", [T0, T0 - timedelta(minutes=1)])
def test_window_rejects_end_not_after_start(end):
    with pytest.raises(M365InputError):
        CalendarWindow(T0, end)


def test_window_rejects_over_366_days():
    with pytest.raises(M365InputError):
        CalendarWindow(T0, T0 + timedelta(days=366, seconds=1))


def test_window_accepts_exactly_366_days():
    w = CalendarWindow(T0, T0 + timedelta(days=366))
    assert w.end - w.start == timedelta(days=366)


# ── OutgoingMail ────────────────────────────────────────────────────────────
def test_mail_dedupes_case_insensitively_keeping_first_spelling_and_order():
    m = _mail(to=("Bob@X.com", "a@x.com", "bob@x.com"), cc=("A@x.com", "c@x.com"))
    assert m.to == ("Bob@X.com", "a@x.com")
    assert m.cc == ("A@x.com", "c@x.com")
    assert m.recipient_count == 4


def test_mail_recipient_count_sums_to_cc_bcc():
    m = _mail(to=("a@x.com",), cc=("b@x.com",), bcc=("c@x.com", "d@x.com"))
    assert m.recipient_count == 4


def test_mail_rejects_empty_to():
    with pytest.raises(M365InputError):
        _mail(to=())


@pytest.mark.parametrize("bad", ["bad", "a@b", "a b@x.com", "a@x.com,b@x.com", ""])
def test_mail_rejects_malformed_address(bad):
    with pytest.raises(M365InputError):
        _mail(to=(bad,))


@pytest.mark.parametrize("subject", ["", "   ", "line1\nline2", "a\rb"])
def test_mail_rejects_bad_subject(subject):
    with pytest.raises(M365InputError):
        _mail(subject=subject)


def test_mail_rejects_more_than_50_total_recipients():
    to = tuple(f"u{i}@x.com" for i in range(30))
    cc = tuple(f"c{i}@x.com" for i in range(20))
    assert _mail(to=to, cc=cc).recipient_count == 50
    with pytest.raises(M365InputError):
        _mail(to=to, cc=cc, bcc=("z@x.com",))


def test_mail_rejects_bad_content_type():
    with pytest.raises(M365InputError):
        _mail(content_type="markdown")


# ── NewEvent ────────────────────────────────────────────────────────────────
def test_event_requires_aware_datetimes():
    with pytest.raises(M365InputError):
        _event(start=datetime(2026, 11, 11, 9, 0))
    with pytest.raises(M365InputError):
        _event(end=datetime(2026, 11, 11, 10, 0))


def test_event_end_must_be_after_start():
    with pytest.raises(M365InputError):
        _event(end=T0)


def test_event_dedupes_attendees_and_strips_transaction_id():
    e = _event(attendees=("A@x.com", "a@x.com", "b@x.com"), transaction_id="  tx-1 ")
    assert e.attendees == ("A@x.com", "b@x.com")
    assert e.transaction_id == "tx-1"


def test_event_rejects_invalid_attendee():
    with pytest.raises(M365InputError):
        _event(attendees=("nope",))


def test_event_rejects_more_than_50_attendees():
    ok = tuple(f"u{i}@x.com" for i in range(50))
    assert len(_event(attendees=ok).attendees) == 50
    with pytest.raises(M365InputError):
        _event(attendees=ok + ("extra@x.com",))


# ── validate_schedule_addresses ─────────────────────────────────────────────
def test_schedule_addresses_empty_rejected():
    with pytest.raises(M365InputError):
        validate_schedule_addresses([])


def test_schedule_addresses_more_than_20_rejected():
    ok = [f"u{i}@x.com" for i in range(20)]
    assert len(validate_schedule_addresses(ok)) == 20
    with pytest.raises(M365InputError):
        validate_schedule_addresses(ok + ["u99@x.com"])


def test_schedule_addresses_deduped():
    assert validate_schedule_addresses(["A@x.com", "a@x.com", "b@x.com"]) == (
        "A@x.com", "b@x.com")


# ── UTC conversion ──────────────────────────────────────────────────────────
def test_to_graph_utc_text_converts_offset_to_utc():
    dt = datetime(2026, 11, 11, 16, 0, tzinfo=GMT7)
    assert to_graph_utc_text(dt) == "2026-11-11T09:00:00Z"


def test_to_graph_datetime_converts_offset_to_utc():
    dt = datetime(2026, 11, 11, 16, 0, tzinfo=GMT7)
    assert to_graph_datetime(dt) == {"dateTime": "2026-11-11T09:00:00", "timeZone": "UTC"}


# ── mask_email ──────────────────────────────────────────────────────────────
def test_mask_email_hides_local_part():
    assert mask_email("alice@corp.com") == "a***@corp.com"


@pytest.mark.parametrize("value", ["nope", "", None])
def test_mask_email_without_domain(value):
    assert mask_email(value) == "***"


# ── from_graph parsers ──────────────────────────────────────────────────────
def test_profile_from_graph_and_address_prefers_mail():
    p = Profile.from_graph({"id": "1", "displayName": "A", "mail": "m@x.com",
                            "userPrincipalName": "upn@x.com"})
    assert (p.id, p.display_name, p.address) == ("1", "A", "m@x.com")


def test_profile_address_falls_back_to_upn_and_tolerates_missing_keys():
    p = Profile.from_graph({"userPrincipalName": "upn@x.com", "mail": None})
    assert p.address == "upn@x.com"
    assert Profile.from_graph({}).address == ""


def test_message_from_graph_full():
    m = MailMessage.from_graph({
        "id": "m1", "subject": "S", "from": {"emailAddress": {"address": "s@x.com"}},
        "receivedDateTime": "2026-01-01T00:00:00Z", "isRead": True, "hasAttachments": True,
        "body": {"content": "hello", "contentType": "text"}})
    assert (m.id, m.subject, m.sender, m.is_read, m.has_attachments) == (
        "m1", "S", "s@x.com", True, True)
    assert (m.received_at, m.body, m.body_content_type) == (
        "2026-01-01T00:00:00Z", "hello", "text")


def test_message_from_graph_tolerates_missing_and_null_keys():
    m = MailMessage.from_graph({"id": "m2", "from": None, "body": None})
    assert (m.sender, m.body, m.is_read, m.subject) == ("", "", False, "")


def test_event_from_graph_counts_attendees():
    e = CalendarEvent.from_graph({
        "id": "e1", "subject": "Meet",
        "start": {"dateTime": "2026-01-01T09:00:00", "timeZone": "UTC"},
        "end": {"dateTime": "2026-01-01T10:00:00"}, "isAllDay": False,
        "organizer": {"emailAddress": {"address": "o@x.com"}},
        "location": {"displayName": "Room"}, "attendees": [{}, {}, {}]})
    assert (e.id, e.start, e.end, e.time_zone) == (
        "e1", "2026-01-01T09:00:00", "2026-01-01T10:00:00", "UTC")
    assert (e.organizer, e.location, e.attendees) == ("o@x.com", "Room", 3)


def test_event_from_graph_tolerates_missing_keys():
    e = CalendarEvent.from_graph({})
    assert (e.id, e.attendees, e.start, e.organizer) == ("", 0, "", "")


def test_schedule_entry_from_graph_drops_subjects():
    s = ScheduleEntry.from_graph({
        "scheduleId": "a@x.com", "availabilityView": "0220",
        "scheduleItems": [{"status": "busy", "subject": "secret",
                           "location": "Room",
                           "start": {"dateTime": "2026-01-01T09:00:00"},
                           "end": {"dateTime": "2026-01-01T10:00:00"}}]})
    assert s.schedule_id == "a@x.com" and s.availability_view == "0220"
    assert len(s.items) == 1
    item = s.items[0]
    assert (item.status, item.start, item.end) == (
        "busy", "2026-01-01T09:00:00", "2026-01-01T10:00:00")
    assert not hasattr(item, "subject")
    assert "secret" not in repr(s)


def test_schedule_entry_from_graph_tolerates_missing_keys():
    s = ScheduleEntry.from_graph({})
    assert (s.schedule_id, s.availability_view, s.items) == ("", "", ())
