"""Deterministic MOCK M365 connector — the DEFAULT adapter (spec R-2).

Used whenever the ``m365_live`` flag is OFF (trial, CI, demos, any tenant that has not
opted in). No network, no token, no randomness, no clock: everything is derived from the
inputs by hashing, so the same call always yields the same result (safe for trial replay
and golden tests).

Anything that would leave the mailbox reports ``status="sandboxed"`` — never
``"accepted"``/``"created"`` — so an audit trail can never mistake a sandbox action for a
real one.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Sequence

from .connector import M365Connector, M365Error
from .metrics import measure_call
from .models import (
    CalendarEvent,
    CalendarWindow,
    EventResult,
    MailMessage,
    NewEvent,
    OutgoingMail,
    Profile,
    ScheduleEntry,
    ScheduleItem,
    SendResult,
    to_graph_utc_text,
    validate_schedule_addresses,
)

SANDBOX_ADDRESS = "sandbox.user@example.com"
#: Fixed instant the sample mailbox is anchored to (deterministic — no clock).
_BASE = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
_SAMPLE_SUBJECTS = (
    "Sandbox: bao cao doi soat tuan nay",
    "Sandbox: lich hop thu hai",
    "Sandbox: nhac han phe duyet",
    "Sandbox: tai lieu dinh kem",
    "Sandbox: thong bao he thong",
)


def _h(*parts: object) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()


def _sample_messages() -> list[MailMessage]:
    out = []
    for i, subject in enumerate(_SAMPLE_SUBJECTS):
        received = _BASE - timedelta(hours=i * 6)  # newest first
        out.append(MailMessage(
            id=f"sbx_msg_{_h('msg', i)[:12]}",
            subject=subject,
            sender="noreply@example.com",
            received_at=to_graph_utc_text(received),
            is_read=bool(i % 2),
            has_attachments=(i == 3),
            body=f"Noi dung mau so {i + 1} (sandbox).",
            body_content_type="text",
        ))
    return out


class MockM365Connector(M365Connector):
    """Sandbox mailbox + calendar returning deterministic data (flag OFF default)."""

    adapter_name = "mock"

    async def whoami(self, *, mailbox: str | None = None) -> Profile:
        with measure_call(self.adapter_name, "whoami"):
            address = mailbox or SANDBOX_ADDRESS
            return Profile(
                id=f"sbx_user_{_h('user', address)[:12]}", display_name="Sandbox User",
                mail=address, user_principal_name=address)

    async def list_messages(
        self, *, top: int = 10, unread_only: bool = False,
        since: datetime | None = None, mailbox: str | None = None,
    ) -> list[MailMessage]:
        with measure_call(self.adapter_name, "list_messages"):
            rows = _sample_messages()
            if unread_only:
                rows = [m for m in rows if not m.is_read]
            if since is not None:
                cutoff = to_graph_utc_text(since)
                rows = [m for m in rows if m.received_at >= cutoff]
            # List results carry no body (parity with the Graph adapter).
            return [MailMessage(
                id=m.id, subject=m.subject, sender=m.sender, received_at=m.received_at,
                is_read=m.is_read, has_attachments=m.has_attachments,
            ) for m in rows[: max(0, top)]]

    async def get_message(self, message_id: str, *, mailbox: str | None = None) -> MailMessage:
        with measure_call(self.adapter_name, "get_message"):
            for msg in _sample_messages():
                if msg.id == message_id:
                    return msg
            raise M365Error("message not found (sandbox)", reason="not_found", status=404)

    async def send_message(self, mail: OutgoingMail, *, dry_run: bool = True) -> SendResult:
        with measure_call(self.adapter_name, "send_message"):
            return SendResult(
                status="dry_run" if dry_run else "sandboxed",
                dry_run=dry_run, recipients=mail.recipient_count)

    async def list_events(
        self, window: CalendarWindow, *, top: int = 25, mailbox: str | None = None,
    ) -> list[CalendarEvent]:
        with measure_call(self.adapter_name, "list_events"):
            out: list[CalendarEvent] = []
            for i in range(3):
                start = window.start + timedelta(hours=i + 1)
                end = start + timedelta(minutes=30)
                if end > window.end:
                    break
                out.append(CalendarEvent(
                    id=f"sbx_evt_{_h('evt', to_graph_utc_text(window.start), i)[:12]}",
                    subject=f"Sandbox: cuoc hop {i + 1}",
                    start=to_graph_utc_text(start)[:-1], end=to_graph_utc_text(end)[:-1],
                    time_zone="UTC", organizer=SANDBOX_ADDRESS,
                    location="Phong hop sandbox", attendees=2))
            return out[: max(0, top)]

    async def get_schedule(
        self, emails: Sequence[str], window: CalendarWindow, *, mailbox: str | None = None,
    ) -> list[ScheduleEntry]:
        with measure_call(self.adapter_name, "get_schedule"):
            addrs = validate_schedule_addresses(emails)
            slots = max(1, min(48, int((window.end - window.start) / timedelta(minutes=30))))
            busy_start = window.start + timedelta(hours=1)
            busy_end = busy_start + timedelta(hours=1)
            # Slots 2 and 3 (hour 1..2 of the window) are busy for everybody.
            view = "".join("2" if i in (2, 3) else "0" for i in range(slots))
            items = ()
            if busy_end <= window.end:
                items = (ScheduleItem(
                    status="busy", start=to_graph_utc_text(busy_start)[:-1],
                    end=to_graph_utc_text(busy_end)[:-1]),)
            return [ScheduleEntry(schedule_id=a, availability_view=view, items=items)
                    for a in addrs]

    async def create_event(self, event: NewEvent, *, dry_run: bool = True) -> EventResult:
        with measure_call(self.adapter_name, "create_event"):
            n = len(event.attendees)
            if dry_run:
                return EventResult(status="dry_run", dry_run=True, attendees=n,
                                   invitations=n > 0)
            seed = _h("evt", event.subject, to_graph_utc_text(event.start),
                      event.transaction_id)
            return EventResult(status="sandboxed", dry_run=False,
                               event_id=f"sbx_evt_{seed[:12]}", attendees=n,
                               invitations=n > 0)
