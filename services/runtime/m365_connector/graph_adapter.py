"""Microsoft Graph adapter (spec R-3..R-8). STDLIB ONLY — all I/O goes through the two
injected seams (:class:`~.connector.Transport`, :class:`~.connector.TokenProvider`).

What it owns:
  * shaping each call (path, query, JSON body) from typed value objects;
  * mapping an HTTP status to a bounded :class:`~.connector.M365Error` ``reason``
    (401 auth · 403 consent · 404 not_found · 429 throttled · 5xx transient · other
    4xx payload) — the 403 message names the permission to ask the tenant admin for;
  * deciding which calls may be retried: only reads and idempotent writes. ``sendMail``
    has no idempotency key, so a retry after a lost response could mail someone twice —
    it is sent with ``retry=False``. Creating an event is retried only when the caller
    supplied a ``transaction_id`` (Graph uses it to de-duplicate).
  * dry-run: ``send_message`` / ``create_event`` default to ``dry_run=True`` and then
    never reach the transport (not even for a token).

Logging policy: nothing here logs. Messages, subjects, addresses and tokens never appear
in an exception message; a Graph error contributes only its short ``code``.
"""
from __future__ import annotations

import json as _json
import re
from datetime import datetime
from typing import Any, Mapping, Sequence

from .connector import (
    M365Connector,
    M365Error,
    TokenProvider,
    Transport,
    TransportResult,
)
from .graph_mail_dispatch import DISPATCH_SCOPES, GraphMailDispatchMixin
from .graph_paths import (
    GRAPH_BASE,
    calendar_view_request,
    events_path,
    get_schedule_request,
    message_path,
    messages_path,
    profile_path,
    send_mail_path,
)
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
    SendResult,
    require_aware,
    to_graph_datetime,
    to_graph_utc_text,
    validate_schedule_addresses,
)

#: Largest page we ask for (our cap, below Graph's own 1000).
MAX_TOP = 100
DEFAULT_MAX_RESPONSE_BYTES = 4 * 1024 * 1024

#: Delegated permissions that satisfy each call, least privileged first (Microsoft Learn
#: v1.0 pages for list messages / sendMail / create event / getSchedule / calendarView,
#: read 2026-11-11). Used ONLY to word the 403 message and as the scope hint passed to the
#: token provider. ``get_message`` returns the body, so it asks for ``Mail.Read`` (the
#: docs list ``Mail.ReadBasic`` as a read-without-body permission — body access not
#: verified for it).
_SCOPES: dict[str, tuple[str, ...]] = {
    "whoami": ("User.Read",),
    "list_messages": ("Mail.ReadBasic", "Mail.Read"),
    "get_message": ("Mail.Read",),
    "send_message": ("Mail.Send",),
    "list_events": ("Calendars.ReadBasic", "Calendars.Read"),
    "get_schedule": ("Calendars.ReadBasic", "Calendars.Read"),
    "create_event": ("Calendars.ReadWrite",),
    **DISPATCH_SCOPES,
}
_UTC_PREFER = {"Prefer": 'outlook.timezone="UTC"'}
_TEXT_BODY_PREFER = {"Prefer": 'outlook.body-content-type="text"'}
_SAFE_CODE = re.compile(r"[^A-Za-z0-9_.-]")


def _graph_error_code(body: bytes) -> str:
    """The short ``error.code`` of a Graph error body ('' if absent). The free-text
    ``message`` is deliberately ignored: it can echo mailbox names."""
    try:
        data = _json.loads(body.decode("utf-8"))
        code = (data.get("error") or {}).get("code") or ""
    except (UnicodeDecodeError, ValueError, AttributeError):
        return ""
    return _SAFE_CODE.sub("", str(code))[:64]


def _clamp_top(top: int) -> int:
    return max(1, min(int(top), MAX_TOP))


def _recipients(addresses: Sequence[str]) -> list[dict[str, Any]]:
    return [{"emailAddress": {"address": a}} for a in addresses]


class GraphM365Connector(GraphMailDispatchMixin, M365Connector):
    """Talks to ``graph.microsoft.com/v1.0`` through the injected transport."""

    adapter_name = "graph"

    def __init__(
        self, *, transport: Transport, tokens: TokenProvider,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES, base_url: str = GRAPH_BASE,
    ) -> None:
        if not callable(getattr(transport, "request", None)):
            raise M365Error("transport must provide an async 'request' method",
                            reason="config")
        if not (callable(getattr(tokens, "get_token", None)) and hasattr(tokens, "mode")):
            raise M365Error("tokens must provide 'mode' and an async 'get_token'",
                            reason="config")
        self._transport = transport
        self._tokens = tokens
        self._cap = int(max_response_bytes)
        self._base = base_url.rstrip("/")

    # ── plumbing ────────────────────────────────────────────────────────────

    @property
    def _mode(self) -> str:
        return self._tokens.mode

    async def _call(
        self, op: str, method: str, path: str, *, params: Mapping[str, Any] | None = None,
        json: Any = None, expect: tuple[int, ...] = (200,), retry: bool = True,
        headers: Mapping[str, str] | None = None,
    ) -> TransportResult:
        with measure_call(self.adapter_name, op):
            token = await self._tokens.get_token(_SCOPES[op])
            hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json",
                    **(headers or {})}
            if json is not None:
                hdrs["Content-Type"] = "application/json"
            result = await self._transport.request(
                method, f"{self._base}{path}", headers=hdrs, params=params, json=json,
                cap=self._cap, retry=retry)
            self._check_status(result, op, expect)
            return result

    @staticmethod
    def _check_status(result: TransportResult, op: str, expect: tuple[int, ...]) -> None:
        status = result.status_code
        if status in expect:
            return
        code = _graph_error_code(result.body)
        suffix = f" [{code}]" if code else ""
        if status == 401:
            raise M365Error(f"{op}: not authenticated (401){suffix} — sign in again",
                            reason="auth", status=status, code=code)
        if status == 403:
            hint = _SCOPES.get(op, ())
            raise M365Error(
                f"{op}: forbidden (403){suffix} — the account lacks a permission or the "
                f"tenant requires administrator approval; needed (any of): "
                f"{', '.join(hint) or 'n/a'}",
                reason="consent", status=status, scopes_hint=hint, code=code)
        if status == 404:
            raise M365Error(f"{op}: not found (404){suffix}", reason="not_found",
                            status=status, code=code)
        if status == 429:
            raise M365Error(f"{op}: throttled (429){suffix}", reason="throttled",
                            status=status, code=code)
        if status >= 500:
            raise M365Error(f"{op}: service error ({status}){suffix}", reason="transient",
                            status=status, code=code)
        if 300 <= status < 400:
            raise M365Error(f"{op}: unexpected redirect ({status})", reason="config",
                            status=status)
        raise M365Error(f"{op}: unexpected status {status}{suffix}", reason="payload",
                        status=status, code=code)

    @staticmethod
    def _json(result: TransportResult, op: str) -> dict[str, Any]:
        try:
            data = _json.loads(result.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise M365Error(f"{op}: response is not valid JSON", reason="payload",
                            status=result.status_code) from exc
        if not isinstance(data, dict):
            raise M365Error(f"{op}: response is not a JSON object", reason="payload",
                            status=result.status_code)
        return data

    @classmethod
    def _items(cls, result: TransportResult, op: str) -> list[Mapping[str, Any]]:
        value = cls._json(result, op).get("value")
        if not isinstance(value, list):
            raise M365Error(f"{op}: response has no 'value' array", reason="payload",
                            status=result.status_code)
        return [v for v in value if isinstance(v, dict)]

    # ── mail ────────────────────────────────────────────────────────────────

    async def whoami(self, *, mailbox: str | None = None) -> Profile:
        result = await self._call(
            "whoami", "GET", profile_path(mailbox, self._mode),
            params={"$select": "id,displayName,mail,userPrincipalName"})
        return Profile.from_graph(self._json(result, "whoami"))

    async def list_messages(
        self, *, top: int = 10, unread_only: bool = False,
        since: datetime | None = None, mailbox: str | None = None,
    ) -> list[MailMessage]:
        params: dict[str, Any] = {
            "$top": _clamp_top(top),
            "$select": "id,subject,from,receivedDateTime,isRead,hasAttachments",
        }
        filters: list[str] = []
        if since is not None:
            filters.append(f"receivedDateTime ge {to_graph_utc_text(require_aware(since, 'since'))}")
        if unread_only:
            filters.append("isRead eq false")
        if filters:
            params["$filter"] = " and ".join(filters)
        if since is not None:
            # Graph rejects $orderby on a property that is not the FIRST $filter property
            # ('InefficientFilter'); with `since` first, ordering by it is allowed.
            params["$orderby"] = "receivedDateTime desc"
        result = await self._call(
            "list_messages", "GET", messages_path(mailbox, self._mode), params=params)
        return [MailMessage.from_graph(o) for o in self._items(result, "list_messages")]

    async def get_message(self, message_id: str, *, mailbox: str | None = None) -> MailMessage:
        result = await self._call(
            "get_message", "GET", message_path(mailbox, self._mode, message_id),
            params={"$select": "id,subject,from,receivedDateTime,isRead,hasAttachments,body"},
            headers=_TEXT_BODY_PREFER)
        return MailMessage.from_graph(self._json(result, "get_message"))

    async def send_message(self, mail: OutgoingMail, *, dry_run: bool = True) -> SendResult:
        if dry_run:
            return SendResult(status="dry_run", dry_run=True, recipients=mail.recipient_count)
        message: dict[str, Any] = {
            "subject": mail.subject,
            "body": {"contentType": "HTML" if mail.content_type == "html" else "Text",
                     "content": mail.body},
            "toRecipients": _recipients(mail.to),
        }
        if mail.cc:
            message["ccRecipients"] = _recipients(mail.cc)
        if mail.bcc:
            message["bccRecipients"] = _recipients(mail.bcc)
        await self._call(
            "send_message", "POST", send_mail_path(None, self._mode),
            json={"message": message, "saveToSentItems": mail.save_to_sent_items},
            expect=(202,), retry=False)
        # 202 = queued by Graph, NOT proof of delivery.
        return SendResult(status="accepted", dry_run=False, recipients=mail.recipient_count)

    # ── calendar ────────────────────────────────────────────────────────────

    async def list_events(
        self, window: CalendarWindow, *, top: int = 25, mailbox: str | None = None,
    ) -> list[CalendarEvent]:
        path, params = calendar_view_request(mailbox, self._mode, window)
        params.update({
            "$top": _clamp_top(top),
            "$select": "id,subject,start,end,isAllDay,organizer,location,attendees",
            "$orderby": "start/dateTime",
        })
        result = await self._call("list_events", "GET", path, params=params,
                                  headers=_UTC_PREFER)
        return [CalendarEvent.from_graph(o) for o in self._items(result, "list_events")]

    async def get_schedule(
        self, emails: Sequence[str], window: CalendarWindow, *, mailbox: str | None = None,
    ) -> list[ScheduleEntry]:
        addrs = validate_schedule_addresses(emails)
        path, body = get_schedule_request(mailbox, self._mode, addrs, window)
        # POST, but a pure READ: safe to retry.
        result = await self._call("get_schedule", "POST", path, json=body,
                                  headers=_UTC_PREFER)
        return [ScheduleEntry.from_graph(o) for o in self._items(result, "get_schedule")]

    async def create_event(self, event: NewEvent, *, dry_run: bool = True) -> EventResult:
        attendees = len(event.attendees)
        if dry_run:
            return EventResult(status="dry_run", dry_run=True, attendees=attendees,
                               invitations=attendees > 0)
        payload: dict[str, Any] = {
            "subject": event.subject,
            "start": to_graph_datetime(event.start),
            "end": to_graph_datetime(event.end),
        }
        if event.body:
            payload["body"] = {"contentType": "Text", "content": event.body}
        if event.location:
            payload["location"] = {"displayName": event.location}
        if attendees:
            payload["attendees"] = [
                {"emailAddress": {"address": a}, "type": "required"} for a in event.attendees]
        if event.transaction_id:
            payload["transactionId"] = event.transaction_id
        result = await self._call(
            "create_event", "POST", events_path(None, self._mode), json=payload,
            expect=(201,), retry=bool(event.transaction_id))
        created = self._json(result, "create_event")
        return EventResult(status="created", dry_run=False, event_id=str(created.get("id") or ""),
                           attendees=attendees, invitations=attendees > 0)
