"""M365 connector INTERFACE, error taxonomy and the two embedding Protocols.

Spec ``m365-connector`` R-1, R-4, R-5, R-11. STDLIB ONLY (see ``models.py``).

The package is embeddable because the core depends on exactly two small seams:

  * :class:`Transport`     — "make this HTTPS request". Inside agentos it is backed by
                             ``tools.http_gateway.fetch`` (``http_transport.py``);
                             anywhere else any object with a ``request`` coroutine works.
  * :class:`TokenProvider` — "give me an access token". v1 ships a static one; a
                             vault-backed provider is a follow-up spec.

Two adapters implement :class:`M365Connector`: ``MockM365Connector`` (default, no
network) and ``GraphM365Connector`` (Microsoft Graph).
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from .models import (
    CalendarEvent,
    CalendarWindow,
    DispatchResult,
    DraftRequest,
    EventResult,
    MailMessage,
    NewEvent,
    OutgoingMail,
    Profile,
    ReplyMessage,
    ScheduleEntry,
    SendResult,
)

#: Bounded failure categories (metric label + caller branching).
REASONS = (
    "config",     # bad wiring: missing token provider, host not allowed, /me under app-only
    "auth",       # 401 — token missing/expired/invalid
    "consent",    # 403 — missing permission, or the tenant requires admin approval
    "not_found",  # 404
    "throttled",  # 429 — retryable
    "transient",  # 5xx / network / timeout — retryable
    "payload",    # other 4xx, unexpected status, unparsable body
    "oversize",   # response over the byte cap
)
#: Only these may be retried automatically — and only for operations that are safe to
#: repeat (see ``Transport.request(retry=...)``).
RETRYABLE_REASONS = frozenset({"throttled", "transient"})


class M365Error(Exception):
    """A connector failure with a bounded ``reason`` (one of :data:`REASONS`).

    ``scopes_hint`` lists the delegated permissions that would satisfy the call (for
    ``consent`` errors) so the message can say what to ask the tenant admin for.
    ``code`` is the Graph error code when the body had one. The message NEVER contains
    a token or any mail content.
    """

    def __init__(
        self, message: str, *, reason: str = "payload", status: int | None = None,
        scopes_hint: Sequence[str] = (), code: str = "",
    ) -> None:
        if reason not in REASONS:
            raise ValueError(f"unknown M365Error reason {reason!r}")
        self.reason = reason
        self.status = status
        self.scopes_hint = tuple(scopes_hint)
        self.code = code
        super().__init__(message)

    @property
    def retryable(self) -> bool:
        return self.reason in RETRYABLE_REASONS


@dataclass(frozen=True)
class TransportResult:
    """What a :class:`Transport` hands back. ``headers`` may be empty (the agentos
    gateway does not expose response headers, so ``Retry-After`` is not honoured)."""

    status_code: int
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)


@runtime_checkable
class Transport(Protocol):
    """Make one HTTPS request.

    ``retry`` tells the transport whether it may repeat the request after a transient
    failure. The adapter passes ``False`` for operations that are NOT safe to repeat
    (sending mail has no idempotency key — a retry after a lost response could send
    twice). An implementation raises :class:`M365Error` for transport-level faults
    (``config`` / ``oversize`` / ``transient``) and returns the final
    :class:`TransportResult` for any HTTP status, including 4xx/5xx.
    """

    async def request(
        self, method: str, url: str, *, headers: Mapping[str, str],
        params: Mapping[str, Any] | None = None, json: Any = None,
        cap: int, retry: bool,
    ) -> TransportResult: ...


@runtime_checkable
class TokenProvider(Protocol):
    """Supplies the bearer token. ``mode`` is ``"delegated"`` (a signed-in user; ``/me``
    resolves) or ``"app_only"`` (an application identity; ``/me`` does NOT resolve and
    the mailbox must be named)."""

    mode: str

    async def get_token(self, scopes: Sequence[str]) -> str: ...


class M365Connector(abc.ABC):
    """Async interface: mailbox + calendar of ONE principal (``mailbox=None`` = the
    signed-in user)."""

    #: Stable adapter label for metrics ("mock" | "graph").
    adapter_name: str = "base"

    @abc.abstractmethod
    async def whoami(self, *, mailbox: str | None = None) -> Profile:
        """Profile of the token's user (or of ``mailbox``)."""

    @abc.abstractmethod
    async def list_messages(
        self, *, top: int = 10, unread_only: bool = False,
        since: datetime | None = None, mailbox: str | None = None,
    ) -> list[MailMessage]:
        """Newest messages, ONE page (``top`` is capped). Bodies are not included —
        use :meth:`get_message`."""

    @abc.abstractmethod
    async def get_message(self, message_id: str, *, mailbox: str | None = None) -> MailMessage:
        """One message including its (text) body."""

    @abc.abstractmethod
    async def send_message(self, mail: OutgoingMail, *, dry_run: bool = True) -> SendResult:
        """Send ``mail``. ``dry_run=True`` (the default) validates and returns a preview
        WITHOUT touching the network; a real send needs ``dry_run=False`` explicitly."""

    @abc.abstractmethod
    async def list_events(
        self, window: CalendarWindow, *, top: int = 25, mailbox: str | None = None,
    ) -> list[CalendarEvent]:
        """Events (recurrences expanded) inside ``window``, ONE page."""

    @abc.abstractmethod
    async def get_schedule(
        self, emails: Sequence[str], window: CalendarWindow, *, mailbox: str | None = None,
    ) -> list[ScheduleEntry]:
        """Free/busy of ``emails`` inside ``window``."""

    @abc.abstractmethod
    async def create_event(self, event: NewEvent, *, dry_run: bool = True) -> EventResult:
        """Create ``event``. With attendees the server e-mails invitations — so, like
        :meth:`send_message`, the default is a dry run."""

    # ── mail dispatch (spec mail-worker R-16) ──────────────────────────────

    @abc.abstractmethod
    async def create_draft(self, request: DraftRequest, *, mailbox: str | None = None) -> str:
        """Save ``request`` as a draft tagged with its ``dispatch_id``; return its id."""

    @abc.abstractmethod
    async def send_draft(self, message_id: str, *, mailbox: str | None = None) -> None:
        """Send an existing draft. Never retried: a send is not idempotent."""

    @abc.abstractmethod
    async def find_dispatch(
        self, dispatch_id: str, *, mailbox: str | None = None,
    ) -> DispatchResult:
        """``sent`` (found in Sent Items) · ``pending`` (draft only) · ``not_found``."""

    @abc.abstractmethod
    async def list_conversation(
        self, conversation_id: str, since: datetime, until: datetime, *,
        cursor: str | None = None, mailbox: str | None = None,
    ) -> tuple[list[ReplyMessage], str | None]:
        """Messages of one conversation received in ``[since, until)``, one page;
        the second item is the opaque cursor of the next page (``None`` = last)."""

    async def aclose(self) -> None:
        """Release held resources. No-op by default."""
        return None

    async def __aenter__(self) -> "M365Connector":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()
