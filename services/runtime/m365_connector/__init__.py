"""Microsoft 365 (Outlook mail + calendar) connector — spec ``m365-connector``.

A small, embeddable plugin:

  * ``M365Connector``        — the interface (mail + calendar of one principal).
  * ``MockM365Connector``    — deterministic sandbox adapter, the DEFAULT (flag OFF).
  * ``GraphM365Connector``   — Microsoft Graph adapter; I/O through two injected seams:
        ``Transport``        (agentos binding: ``http_transport.HttpGatewayTransport``)
        ``TokenProvider``    (v1: ``StaticTokenProvider``)
  * ``get_m365_connector``   — the factory choosing mock vs Graph by ``m365_live``.

Everything except ``http_transport.py`` and the body of ``factory.get_m365_connector``
is standard-library only, so the directory can be copied into another project and used
with its own ``Transport``/``TokenProvider``::

    conn = GraphM365Connector(transport=MyTransport(), tokens=StaticTokenProvider(tok))
    events = await conn.list_events(CalendarWindow(start, end))

Writes (``send_message``, ``create_event``) default to ``dry_run=True``.
"""
from __future__ import annotations

from .connector import (
    REASONS,
    RETRYABLE_REASONS,
    M365Connector,
    M365Error,
    TokenProvider,
    Transport,
    TransportResult,
)
from .factory import get_m365_connector
from .graph_adapter import GraphM365Connector
from .mock_adapter import SANDBOX_ADDRESS, MockM365Connector
from .models import (
    CalendarEvent,
    CalendarWindow,
    EventResult,
    M365InputError,
    MailMessage,
    NewEvent,
    OutgoingMail,
    Profile,
    ScheduleEntry,
    ScheduleItem,
    SendResult,
    mask_email,
)
from .token_provider import StaticTokenProvider

__all__ = [
    "REASONS", "RETRYABLE_REASONS", "SANDBOX_ADDRESS",
    "CalendarEvent", "CalendarWindow", "EventResult", "GraphM365Connector",
    "M365Connector", "M365Error", "M365InputError", "MailMessage", "MockM365Connector",
    "NewEvent", "OutgoingMail", "Profile", "ScheduleEntry", "ScheduleItem", "SendResult",
    "StaticTokenProvider", "TokenProvider", "Transport", "TransportResult",
    "get_m365_connector", "mask_email",
]
