"""Shared SSE drain helper — used by app.py and routes that need
EventSourceResponse without importing app (avoids circular imports).

Exports:
    SSE_HEARTBEAT_SECONDS  — ping interval shared by all SSE endpoints.
    drain_subscription     — async generator that reads from an sse_bus topic
                             and yields ServerSentEvent objects, honouring
                             Last-Event-ID replay and optional tenant filtering.
"""
from __future__ import annotations

import asyncio
import json

from sse_starlette import EventSourceResponse, ServerSentEvent  # noqa: F401 — re-exported
from starlette.requests import Request

from .sse_bus import sse_bus

SSE_HEARTBEAT_SECONDS: int = 25


async def drain_subscription(
    request: Request,
    topic: str,
    *,
    last_event_id: int | None = None,
    tenant: str | None = None,
):
    """Drain a topic's subscriber queue to an SSE response stream.

    Parameters
    ----------
    request:
        The Starlette ``Request`` object.  ``request.is_disconnected()`` is
        polled once per second so the generator exits promptly on client
        disconnect without blocking the event loop.
    topic:
        SSE bus topic name (e.g. ``"teams:abc123"`` or ``"runs:global"``).
    last_event_id:
        When the client reconnects and sends a ``Last-Event-ID`` header, pass
        the parsed integer here.  The bus will replay buffered events with
        ``event_id > last_event_id`` before entering the live tail.
    tenant:
        Hard multi-tenant filter.  When set (the non-admin subscriber's chain),
        any envelope tagged with a *different* tenant is dropped before delivery.
        Admins pass ``tenant=None`` to receive everything.  Untagged envelopes
        (``tenant`` key absent — legacy / system events) are always delivered.

    Yields
    ------
    ServerSentEvent
        One SSE frame per envelope, carrying ``event``, ``data`` (full envelope
        as JSON), and ``id`` (monotonic event id for replay).
    """
    async with sse_bus.subscribe(topic, last_event_id=last_event_id) as queue:
        while True:
            if await request.is_disconnected():
                return
            try:
                event_id, envelope = await asyncio.wait_for(queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            if tenant is not None:
                env_tenant = envelope.get("tenant")
                if env_tenant and env_tenant != tenant:
                    continue  # other tenant's event — hard-drop (no leak)
            yield ServerSentEvent(
                data=json.dumps(envelope, default=str),
                event=envelope.get("event"),
                id=str(event_id),
            )
