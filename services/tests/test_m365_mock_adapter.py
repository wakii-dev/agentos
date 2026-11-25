"""Deterministic MOCK M365 adapter (spec m365-connector R-1, R-2).

Covers determinism, sandboxed/dry-run write statuses (never 'accepted'), list/get message
behaviour (no body in lists), window containment of events and free/busy shape.
No network, no clock, no DB.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.m365_connector import (
    M365Connector,
    M365Error,
    MockM365Connector,
)
from services.runtime.m365_connector.models import (
    CalendarWindow,
    M365InputError,
    NewEvent,
    OutgoingMail,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
WINDOW = CalendarWindow(T0, T0 + timedelta(hours=8))


def _run(coro):
    return asyncio.run(coro)


def _mail():
    return OutgoingMail(to=("a@x.com", "b@x.com"), subject="s", body="b")


def _event(attendees=()):
    return NewEvent(subject="Sync", start=T0, end=T0 + timedelta(hours=1),
                    attendees=attendees)


def test_default_adapter_is_mock_connector():
    conn = MockM365Connector()
    assert isinstance(conn, M365Connector)
    assert conn.adapter_name == "mock"


def test_whoami_default_and_named_mailbox():
    conn = MockM365Connector()
    assert _run(conn.whoami()).address == "sandbox.user@example.com"
    assert _run(conn.whoami(mailbox="u@corp.com")).mail == "u@corp.com"


def test_reads_are_deterministic():
    a, b = MockM365Connector(), MockM365Connector()
    assert _run(a.list_messages()) == _run(b.list_messages())
    assert _run(a.list_events(WINDOW)) == _run(b.list_events(WINDOW))
    assert _run(a.get_schedule(["x@y.com"], WINDOW)) == _run(b.get_schedule(["x@y.com"], WINDOW))


# ── messages ────────────────────────────────────────────────────────────────
def test_list_messages_respects_top_and_has_empty_bodies():
    rows = _run(MockM365Connector().list_messages(top=3))
    assert len(rows) == 3
    assert all(m.body == "" and m.body_content_type == "" for m in rows)


def test_list_messages_unread_only():
    rows = _run(MockM365Connector().list_messages(top=10, unread_only=True))
    assert len(rows) == 3
    assert all(not m.is_read for m in rows)


def test_list_messages_since_filters_older():
    since = datetime(2026, 1, 5, 3, 0, tzinfo=UTC)  # keeps only the newest (08:00)
    rows = _run(MockM365Connector().list_messages(top=10, since=since))
    assert len(rows) == 1
    assert rows[0].received_at == "2026-01-05T08:00:00Z"


def test_get_message_returns_body_for_listed_id():
    conn = MockM365Connector()
    listed = _run(conn.list_messages(top=1))[0]
    full = _run(conn.get_message(listed.id))
    assert full.id == listed.id
    assert full.body != "" and full.body_content_type == "text"


def test_get_message_unknown_id_is_not_found():
    with pytest.raises(M365Error) as ei:
        _run(MockM365Connector().get_message("nope"))
    assert ei.value.reason == "not_found"


# ── writes ──────────────────────────────────────────────────────────────────
def test_send_message_default_is_dry_run():
    r = _run(MockM365Connector().send_message(_mail()))
    assert (r.status, r.dry_run, r.recipients) == ("dry_run", True, 2)


def test_send_message_real_is_sandboxed_never_accepted():
    r = _run(MockM365Connector().send_message(_mail(), dry_run=False))
    assert (r.status, r.dry_run) == ("sandboxed", False)


def test_create_event_default_dry_run_invitations_follow_attendees():
    conn = MockM365Connector()
    r = _run(conn.create_event(_event(("a@x.com",))))
    assert (r.status, r.dry_run, r.invitations, r.attendees) == ("dry_run", True, True, 1)
    assert _run(conn.create_event(_event())).invitations is False


def test_create_event_real_is_sandboxed_with_sbx_id():
    conn = MockM365Connector()
    r = _run(conn.create_event(_event(("a@x.com",)), dry_run=False))
    assert r.status == "sandboxed" and r.dry_run is False
    assert r.event_id.startswith("sbx_evt_") and r.invitations is True
    assert _run(conn.create_event(_event(), dry_run=False)).invitations is False
    assert r == _run(conn.create_event(_event(("a@x.com",)), dry_run=False))


# ── calendar ────────────────────────────────────────────────────────────────
def test_list_events_stay_inside_window():
    events = _run(MockM365Connector().list_events(WINDOW))
    assert len(events) == 3
    lo, hi = WINDOW.start.strftime("%Y-%m-%dT%H:%M:%S"), WINDOW.end.strftime("%Y-%m-%dT%H:%M:%S")
    assert all(lo <= e.start < e.end <= hi for e in events)


def test_list_events_short_window_yields_nothing():
    tiny = CalendarWindow(T0, T0 + timedelta(minutes=30))
    assert _run(MockM365Connector().list_events(tiny)) == []


def test_list_events_respects_top():
    assert len(_run(MockM365Connector().list_events(WINDOW, top=1))) == 1


def test_get_schedule_one_entry_per_deduped_address():
    entries = _run(MockM365Connector().get_schedule(["A@x.com", "a@x.com", "b@x.com"], WINDOW))
    assert [e.schedule_id for e in entries] == ["A@x.com", "b@x.com"]
    assert all(len(e.availability_view) == 16 for e in entries)


def test_get_schedule_rejects_empty_list():
    with pytest.raises(M365InputError):
        _run(MockM365Connector().get_schedule([], WINDOW))
