"""Microsoft Graph request-path shaping (spec R-3, R-8). STDLIB ONLY.

Pure functions: typed intent in, ``(path, params | body)`` out. No network, no token.
Idea borrowed from the KiroCrew Graph runtime base (re-implemented, nothing copied):

  * ``/me`` means "the signed-in user" and only exists under a DELEGATED token. Under an
    app-only token Graph rejects it, so we refuse it here (``config``) instead of
    discovering a vendor 400 at run time — the mailbox must be named (``/users/{id}``).
  * a ``calendarView`` / ``getSchedule`` request cannot be built without a
    :class:`~.models.CalendarWindow` — the window is a required parameter of the builder.
"""
from __future__ import annotations

import re
from typing import Any, Sequence
from urllib.parse import quote

from .connector import M365Error
from .models import CalendarWindow, to_graph_datetime, to_graph_utc_text

GRAPH_HOST = "graph.microsoft.com"
GRAPH_BASE = f"https://{GRAPH_HOST}/v1.0"

DELEGATED = "delegated"
APP_ONLY = "app_only"

#: A user id (GUID) or UPN/e-mail: letters, digits and ``@ . _ -`` only. No ``/``, no
#: ``?``, no ``..`` — the value becomes a URL path segment, so it must not be able to
#: inject extra structure.
_MAILBOX_RE = re.compile(r"^[A-Za-z0-9@._\-]{1,256}$")
_MAX_ID_CHARS = 1024


def principal_root(mailbox: str | None, mode: str) -> str:
    """``/me`` (delegated, no mailbox named) or ``/users/{mailbox}``."""
    if mode not in (DELEGATED, APP_ONLY):
        raise M365Error(f"unknown token mode {mode!r}", reason="config")
    if mailbox is None:
        if mode == APP_ONLY:
            raise M365Error(
                "'/me' is not available with an app-only token (no signed-in user); "
                "name the mailbox explicitly", reason="config")
        return "/me"
    mailbox = str(mailbox).strip()
    if not _MAILBOX_RE.match(mailbox) or ".." in mailbox:
        raise M365Error("mailbox is not a valid user id or address", reason="config")
    return f"/users/{mailbox}"


def profile_path(mailbox: str | None, mode: str) -> str:
    return principal_root(mailbox, mode)


def messages_path(mailbox: str | None, mode: str) -> str:
    return f"{principal_root(mailbox, mode)}/messages"


def message_path(mailbox: str | None, mode: str, message_id: str) -> str:
    mid = str(message_id or "")
    if not mid or len(mid) > _MAX_ID_CHARS:
        raise M365Error("message id is empty or too long", reason="config")
    # Graph ids are opaque and may contain '/', '+' or '=': encode EVERYTHING.
    return f"{messages_path(mailbox, mode)}/{quote(mid, safe='')}"


def send_mail_path(mailbox: str | None, mode: str) -> str:
    return f"{principal_root(mailbox, mode)}/sendMail"


def events_path(mailbox: str | None, mode: str) -> str:
    return f"{principal_root(mailbox, mode)}/events"


def calendar_view_request(
    mailbox: str | None, mode: str, window: CalendarWindow,
) -> tuple[str, dict[str, Any]]:
    """``(path, query params)`` of a calendarView read. ``window`` is REQUIRED."""
    params = {
        "startDateTime": to_graph_utc_text(window.start),
        "endDateTime": to_graph_utc_text(window.end),
    }
    return f"{principal_root(mailbox, mode)}/calendarView", params


def get_schedule_request(
    mailbox: str | None, mode: str, emails: Sequence[str], window: CalendarWindow,
    *, interval_minutes: int = 30,
) -> tuple[str, dict[str, Any]]:
    """``(path, JSON body)`` of a getSchedule read (Graph allows 5..1440 minutes per
    availability slot)."""
    if not 5 <= interval_minutes <= 1440:
        raise M365Error("availability interval must be 5..1440 minutes", reason="config")
    body = {
        "schedules": list(emails),
        "startTime": to_graph_datetime(window.start),
        "endTime": to_graph_datetime(window.end),
        "availabilityViewInterval": interval_minutes,
    }
    return f"{principal_root(mailbox, mode)}/calendar/getSchedule", body
