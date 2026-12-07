"""Value objects of the M365 (Outlook mail + calendar) connector.

Spec ``m365-connector`` R-1, R-7, R-8. STDLIB ONLY: this module (like every core module
of the package) must import nothing from ``services.*`` so the package can be embedded
elsewhere by copying the directory (R-11).

Design rules encoded here, structurally rather than by convention:
  * A calendar query CANNOT be built without a time window (:class:`CalendarWindow` is a
    required constructor argument everywhere a window is needed).
  * Anything that leaves the mailbox (:class:`OutgoingMail`, :class:`NewEvent`) is
    validated and size-capped at construction, BEFORE any network call is possible.
  * Result objects never claim more than is known: Graph ``sendMail`` answers
    ``202 Accepted`` (queued), so the status is ``"accepted"``, never ``"delivered"``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

#: Caps are OUR bounds on a single request (not Graph's limits) — they keep one call
#: small and a runaway caller loud.
MAX_RECIPIENTS = 50
MAX_ATTENDEES = 50
MAX_SUBJECT_CHARS = 255
MAX_BODY_CHARS = 500_000
MAX_WINDOW_DAYS = 366
MAX_SCHEDULE_ADDRESSES = 20

CONTENT_TYPES = ("text", "html")

#: Deliberately simple: one ``@``, no whitespace / list separators / angle brackets /
#: quotes. Graph does the authoritative validation; this only stops obviously malformed
#: or injection-shaped input from leaving the process.
_EMAIL_RE = re.compile(r"^[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[^@\s,;<>\"']+$")


class M365InputError(ValueError):
    """The caller supplied an invalid value (bad address, empty recipient list, naive
    datetime, oversize body...). Raised BEFORE any network call, never retryable."""


def normalize_email(value: Any, what: str = "address") -> str:
    """Return ``value`` stripped, or raise :class:`M365InputError` if it is not a
    plausible single e-mail address."""
    text = str(value or "").strip()
    if not _EMAIL_RE.match(text):
        raise M365InputError(f"{what} is not a valid e-mail address")
    return text


def mask_email(value: str) -> str:
    """``alice@corp.com`` -> ``a***@corp.com`` — for logs and CLI output, where the
    full address is personal data nobody needs to read."""
    local, _, domain = str(value or "").partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}"


def _addresses(values: Iterable[Any] | None, what: str) -> tuple[str, ...]:
    """Normalise + de-duplicate (case-insensitively, order preserved)."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in values or ():
        addr = normalize_email(raw, what)
        key = addr.lower()
        if key not in seen:
            seen.add(key)
            out.append(addr)
    return tuple(out)


def require_aware(value: Any, what: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise M365InputError(
            f"{what} must be a timezone-aware datetime (a naive value is ambiguous)")
    return value


def _utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def to_graph_utc_text(value: datetime) -> str:
    """``2026-11-11T09:00:00Z`` — the ISO-8601 form used in query strings."""
    return _utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_graph_datetime(value: datetime) -> dict[str, str]:
    """Graph ``dateTimeTimeZone`` in UTC: ``{"dateTime": "...", "timeZone": "UTC"}``."""
    return {"dateTime": _utc(value).strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"}


def _check_span(start: datetime, end: datetime) -> None:
    if end <= start:
        raise M365InputError("end must be after start")
    if end - start > timedelta(days=MAX_WINDOW_DAYS):
        raise M365InputError(f"time window is longer than {MAX_WINDOW_DAYS} days")


@dataclass(frozen=True)
class CalendarWindow:
    """The mandatory time range of every calendar read (``calendarView``,
    ``getSchedule``). Graph expands recurring events across a range, so a range is
    not optional; making it a required value object means a caller cannot forget it."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        require_aware(self.start, "window start")
        require_aware(self.end, "window end")
        _check_span(self.start, self.end)


@dataclass(frozen=True)
class Profile:
    """Who the token belongs to (``GET /me``)."""

    id: str
    display_name: str = ""
    mail: str = ""
    user_principal_name: str = ""

    @staticmethod
    def from_graph(obj: Mapping[str, Any]) -> "Profile":
        return Profile(
            id=str(obj.get("id") or ""),
            display_name=str(obj.get("displayName") or ""),
            mail=str(obj.get("mail") or ""),
            user_principal_name=str(obj.get("userPrincipalName") or ""),
        )

    @property
    def address(self) -> str:
        """The best address to reach this user (``mail``, else the UPN)."""
        return self.mail or self.user_principal_name


@dataclass(frozen=True)
class MailMessage:
    id: str
    subject: str = ""
    sender: str = ""
    received_at: str = ""
    is_read: bool = False
    has_attachments: bool = False
    body: str = ""
    body_content_type: str = ""

    @staticmethod
    def from_graph(obj: Mapping[str, Any]) -> "MailMessage":
        sender = ((obj.get("from") or {}).get("emailAddress") or {}).get("address", "")
        body = obj.get("body") or {}
        return MailMessage(
            id=str(obj.get("id") or ""),
            subject=str(obj.get("subject") or ""),
            sender=str(sender or ""),
            received_at=str(obj.get("receivedDateTime") or ""),
            is_read=bool(obj.get("isRead")),
            has_attachments=bool(obj.get("hasAttachments")),
            body=str(body.get("content") or ""),
            body_content_type=str(body.get("contentType") or ""),
        )


@dataclass(frozen=True)
class OutgoingMail:
    """One message to send. Validated at construction (R-7)."""

    to: tuple[str, ...]
    subject: str
    body: str
    cc: tuple[str, ...] = ()
    bcc: tuple[str, ...] = ()
    content_type: str = "text"
    save_to_sent_items: bool = True

    def __post_init__(self) -> None:
        to = _addresses(self.to, "to")
        cc = _addresses(self.cc, "cc")
        bcc = _addresses(self.bcc, "bcc")
        if not to:
            raise M365InputError("at least one 'to' recipient is required")
        if len(to) + len(cc) + len(bcc) > MAX_RECIPIENTS:
            raise M365InputError(f"more than {MAX_RECIPIENTS} recipients")
        subject = str(self.subject or "")
        if not subject.strip():
            raise M365InputError("subject is required")
        if len(subject) > MAX_SUBJECT_CHARS or "\n" in subject or "\r" in subject:
            raise M365InputError(
                f"subject must be a single line of at most {MAX_SUBJECT_CHARS} characters")
        body = str(self.body or "")
        if len(body) > MAX_BODY_CHARS:
            raise M365InputError(f"body is longer than {MAX_BODY_CHARS} characters")
        if self.content_type not in CONTENT_TYPES:
            raise M365InputError(f"content_type must be one of {CONTENT_TYPES}")
        object.__setattr__(self, "to", to)
        object.__setattr__(self, "cc", cc)
        object.__setattr__(self, "bcc", bcc)
        object.__setattr__(self, "subject", subject)
        object.__setattr__(self, "body", body)

    @property
    def recipient_count(self) -> int:
        return len(self.to) + len(self.cc) + len(self.bcc)


@dataclass(frozen=True)
class SendResult:
    """Outcome of :meth:`M365Connector.send_message`.

    ``status``: ``"dry_run"`` (nothing sent), ``"accepted"`` (Graph queued it — NOT a
    delivery guarantee) or ``"sandboxed"`` (mock adapter; never reached a real mailbox).
    """

    status: str
    dry_run: bool
    recipients: int

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "dry_run": self.dry_run, "recipients": self.recipients}


@dataclass(frozen=True)
class CalendarEvent:
    id: str
    subject: str = ""
    start: str = ""
    end: str = ""
    time_zone: str = ""
    is_all_day: bool = False
    organizer: str = ""
    location: str = ""
    attendees: int = 0

    @staticmethod
    def from_graph(obj: Mapping[str, Any]) -> "CalendarEvent":
        start = obj.get("start") or {}
        end = obj.get("end") or {}
        organizer = ((obj.get("organizer") or {}).get("emailAddress") or {}).get("address", "")
        return CalendarEvent(
            id=str(obj.get("id") or ""),
            subject=str(obj.get("subject") or ""),
            start=str(start.get("dateTime") or ""),
            end=str(end.get("dateTime") or ""),
            time_zone=str(start.get("timeZone") or ""),
            is_all_day=bool(obj.get("isAllDay")),
            organizer=str(organizer or ""),
            location=str((obj.get("location") or {}).get("displayName") or ""),
            attendees=len(obj.get("attendees") or []),
        )


@dataclass(frozen=True)
class NewEvent:
    """A calendar event to create. NOTE: when ``attendees`` is non-empty the server sends
    invitations to them and that cannot be switched off — treat creating such an event
    as sending e-mail to other people."""

    subject: str
    start: datetime
    end: datetime
    attendees: tuple[str, ...] = ()
    body: str = ""
    location: str = ""
    transaction_id: str = ""

    def __post_init__(self) -> None:
        subject = str(self.subject or "")
        if not subject.strip():
            raise M365InputError("subject is required")
        if len(subject) > MAX_SUBJECT_CHARS or "\n" in subject or "\r" in subject:
            raise M365InputError(
                f"subject must be a single line of at most {MAX_SUBJECT_CHARS} characters")
        require_aware(self.start, "event start")
        require_aware(self.end, "event end")
        _check_span(self.start, self.end)
        attendees = _addresses(self.attendees, "attendee")
        if len(attendees) > MAX_ATTENDEES:
            raise M365InputError(f"more than {MAX_ATTENDEES} attendees")
        body = str(self.body or "")
        if len(body) > MAX_BODY_CHARS:
            raise M365InputError(f"body is longer than {MAX_BODY_CHARS} characters")
        object.__setattr__(self, "subject", subject)
        object.__setattr__(self, "attendees", attendees)
        object.__setattr__(self, "body", body)
        object.__setattr__(self, "location", str(self.location or ""))
        object.__setattr__(self, "transaction_id", str(self.transaction_id or "").strip())


@dataclass(frozen=True)
class EventResult:
    """Outcome of :meth:`M365Connector.create_event`.

    ``invitations`` is True when attendees exist, i.e. other people get (or, for a dry
    run, WOULD get) an invitation e-mail.
    """

    status: str  # "dry_run" | "created" | "sandboxed"
    dry_run: bool
    event_id: str = ""
    attendees: int = 0
    invitations: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status, "dry_run": self.dry_run, "event_id": self.event_id,
            "attendees": self.attendees, "invitations": self.invitations,
        }


@dataclass(frozen=True)
class ScheduleItem:
    status: str
    start: str = ""
    end: str = ""


@dataclass(frozen=True)
class ScheduleEntry:
    """Free/busy of one address. Subjects/locations are NOT kept on purpose (data
    minimisation): the caller asked "when", not "what"."""

    schedule_id: str
    availability_view: str = ""
    items: tuple[ScheduleItem, ...] = field(default_factory=tuple)

    @staticmethod
    def from_graph(obj: Mapping[str, Any]) -> "ScheduleEntry":
        items = []
        for raw in obj.get("scheduleItems") or ():
            items.append(ScheduleItem(
                status=str(raw.get("status") or ""),
                start=str((raw.get("start") or {}).get("dateTime") or ""),
                end=str((raw.get("end") or {}).get("dateTime") or ""),
            ))
        return ScheduleEntry(
            schedule_id=str(obj.get("scheduleId") or ""),
            availability_view=str(obj.get("availabilityView") or ""),
            items=tuple(items),
        )


def validate_schedule_addresses(values: Sequence[Any]) -> tuple[str, ...]:
    """Addresses for ``get_schedule``: non-empty, de-duplicated, capped."""
    addrs = _addresses(values, "schedule address")
    if not addrs:
        raise M365InputError("at least one address is required")
    if len(addrs) > MAX_SCHEDULE_ADDRESSES:
        raise M365InputError(f"more than {MAX_SCHEDULE_ADDRESSES} addresses")
    return addrs


# ── mail dispatch (spec mail-worker R-15, R-16, T-2) ────────────────────────

#: Graph accepts inline ``fileAttachment`` items only while the whole request stays
#: under ~4 MB; base64 inflates by 4/3, so raw bytes are capped at 3 MiB in total.
MAX_INLINE_ATTACHMENT_BYTES = 3 * 1024 * 1024
MAX_ATTACHMENTS = 10
MAX_DISPATCH_ID_CHARS = 200
DISPATCH_STATUSES = ("sent", "failed", "pending", "not_found")


@dataclass(frozen=True)
class DraftAttachment:
    name: str
    content_type: str
    content: bytes = field(repr=False)

    def __post_init__(self) -> None:
        name = str(self.name or "").strip()
        if not name or len(name) > 255 or any(c in name for c in "/\\\r\n"):
            raise M365InputError("attachment name must be a plain file name")
        if not str(self.content_type or "").strip():
            raise M365InputError("attachment content_type is required")
        if not isinstance(self.content, (bytes, bytearray)):
            raise M365InputError("attachment content must be bytes")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "content", bytes(self.content))


@dataclass(frozen=True)
class DraftRequest:
    """A tracked message: saved as a draft tagged with ``dispatch_id``, then sent."""

    dispatch_id: str
    to: tuple[str, ...]
    subject: str
    body: str
    cc: tuple[str, ...] = ()
    content_type: str = "html"
    attachments: tuple[DraftAttachment, ...] = ()

    def __post_init__(self) -> None:
        did = str(self.dispatch_id or "").strip()
        if not did or len(did) > MAX_DISPATCH_ID_CHARS:
            raise M365InputError(
                f"dispatch_id must be 1..{MAX_DISPATCH_ID_CHARS} characters")
        # Reuse OutgoingMail's recipient / subject / body / content_type rules.
        base = OutgoingMail(to=self.to, subject=self.subject, body=self.body, cc=self.cc,
                            content_type=self.content_type)
        atts = tuple(a if isinstance(a, DraftAttachment) else DraftAttachment(*a)
                     for a in self.attachments or ())
        if len(atts) > MAX_ATTACHMENTS:
            raise M365InputError(f"more than {MAX_ATTACHMENTS} attachments")
        if sum(len(a.content) for a in atts) > MAX_INLINE_ATTACHMENT_BYTES:
            raise M365InputError(
                f"attachments exceed {MAX_INLINE_ATTACHMENT_BYTES} bytes in total")
        object.__setattr__(self, "dispatch_id", did)
        object.__setattr__(self, "to", base.to)
        object.__setattr__(self, "cc", base.cc)
        object.__setattr__(self, "subject", base.subject)
        object.__setattr__(self, "body", base.body)
        object.__setattr__(self, "attachments", atts)


@dataclass(frozen=True)
class DispatchResult:
    """State of one dispatch, derived from the mailbox (no ledger of our own)."""

    status: str
    message_id: str = ""
    conversation_id: str = ""
    internet_message_id: str = ""
    sent_at: str = ""

    def __post_init__(self) -> None:
        if self.status not in DISPATCH_STATUSES:
            raise M365InputError(f"status must be one of {DISPATCH_STATUSES}")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"status": self.status}
        for key in ("message_id", "conversation_id", "internet_message_id", "sent_at"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        return out


_AUTO_PRECEDENCE = frozenset({"bulk", "auto_reply", "junk", "list"})


def _header_map(headers: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for h in headers or ():
        if isinstance(h, Mapping) and h.get("name"):
            out.setdefault(str(h["name"]).lower(), str(h.get("value") or ""))
    return out


def _message_ids(value: str) -> tuple[str, ...]:
    return tuple(re.findall(r"<[^<>\s]+>", value or ""))


@dataclass(frozen=True)
class ReplyMessage:
    id: str
    sender: str = ""
    received_at: str = ""
    in_reply_to: str = ""
    references: tuple[str, ...] = ()
    automatic: bool = False
    internet_message_id: str = ""
    body: str = field(default="", repr=False)
    body_content_type: str = ""

    @staticmethod
    def from_graph(obj: Mapping[str, Any]) -> "ReplyMessage":
        sender = ((obj.get("from") or {}).get("emailAddress") or {}).get("address", "")
        hdrs = _header_map(obj.get("internetMessageHeaders"))
        auto_sub = hdrs.get("auto-submitted", "").strip().lower()
        automatic = (bool(auto_sub) and auto_sub != "no") or (
            hdrs.get("precedence", "").strip().lower() in _AUTO_PRECEDENCE) or (
            "x-autoreply" in hdrs)
        in_reply = _message_ids(hdrs.get("in-reply-to", ""))
        body = obj.get("uniqueBody") or obj.get("body") or {}
        return ReplyMessage(
            id=str(obj.get("id") or ""),
            sender=str(sender or ""),
            received_at=str(obj.get("receivedDateTime") or ""),
            in_reply_to=in_reply[0] if in_reply else "",
            references=_message_ids(hdrs.get("references", "")),
            automatic=automatic,
            internet_message_id=str(obj.get("internetMessageId") or ""),
            body=str(body.get("content") or ""),
            body_content_type=str(body.get("contentType") or "").lower(),
        )
