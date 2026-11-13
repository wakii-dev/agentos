"""Shared SSE drain helper — used by app.py and routes that need
EventSourceResponse without importing app (avoids circular imports).

Exports:
    SSE_HEARTBEAT_SECONDS  — ping interval shared by all SSE endpoints.
    drain_subscription     — async generator that reads from an sse_bus topic
                             and yields ServerSentEvent objects, honouring
                             Last-Event-ID replay and optional tenant filtering.
    drain_durable          — replay-then-tail over a DURABLE Postgres log (rows
                             numbered by ``seq``); the bus only wakes the reader.
                             Shared by the teach-session and run streams.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, AsyncIterator, Callable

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


#: Safety re-read of the log when no wake-up arrived (covers a lost publish).
SAFETY_POLL_SECONDS = 5.0
#: After a wake-up whose row is not visible yet (publisher not committed), re-read
#: this often, for at most ``CHASE_WINDOW_SECONDS``.
CHASE_POLL_SECONDS = 0.25
CHASE_WINDOW_SECONDS = 3.0


def resume_point(request: Any) -> int:
    """``Last-Event-ID`` of a durable stream → the ``seq`` to replay after. Absent or
    unreadable ⇒ ``0``: replay the retained log (never skip an event)."""
    raw = (request.headers.get("Last-Event-ID") or "").strip()
    try:
        return max(int(raw), 0) if raw else 0
    except ValueError:
        return 0


async def drain_durable(
    request: Any,
    *,
    topic: str,
    read_since: Callable[[int], list[dict[str, Any]]],
    to_frame: Callable[[dict[str, Any]], ServerSentEvent],
    last_seq: int,
    page: int,
    wake_seq: Callable[[dict[str, Any]], int | None] = lambda _envelope: None,
    safety_poll: float = SAFETY_POLL_SECONDS,
    chase_poll: float = CHASE_POLL_SECONDS,
    chase_window: float = CHASE_WINDOW_SECONDS,
) -> AsyncIterator[ServerSentEvent]:
    """Replay rows with ``seq > last_seq`` from the durable log, then tail it.

    ``read_since(after_seq)`` (blocking, run in a thread) returns up to ``page`` rows
    ``{"seq": int, ...}`` in ascending ``seq``; ``to_frame`` renders one row (its SSE
    ``id`` MUST be the row's ``seq``). The ``topic`` wake-ups (local + Redis fan-out)
    only trigger a re-read — frames always come from the rows, in ``seq`` order, so a
    lost or early wake-up costs latency, never an event. ``wake_seq(envelope)`` names
    the seq a wake-up announces, when the publisher puts one in it; otherwise the
    reader expects "the next one" and chases it briefly."""
    async with sse_bus.subscribe(topic) as queue:
        want = last_seq
        next_poll = 0.0  # read the log immediately (the replay)
        chase_until = 0.0
        while True:
            if await request.is_disconnected():
                return
            now = time.monotonic()
            if now >= next_poll:
                rows = await asyncio.to_thread(read_since, last_seq)
                for row in rows:
                    last_seq = int(row["seq"])
                    yield to_frame(row)
                if len(rows) >= page:
                    continue  # more retained rows than one page — keep replaying
                if want > last_seq and now < chase_until:
                    next_poll = now + chase_poll  # publisher not committed yet
                else:
                    want = last_seq
                    next_poll = now + safety_poll
            timeout = max(min(next_poll - time.monotonic(), 1.0), 0.0)
            try:
                _eid, envelope = await asyncio.wait_for(queue.get(), timeout=timeout)
            except asyncio.TimeoutError:
                continue
            announced = wake_seq(envelope)
            target = announced if isinstance(announced, int) else last_seq + 1
            if target > want:
                want = target
                chase_until = time.monotonic() + chase_window
                next_poll = 0.0
