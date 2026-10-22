"""``GET /teach/{session_id}/events`` — live events of one teach session (SSE).

Spec teach-recorded-workflow-e2e R-1 / D-13; contract ``stream_teach_session_events``.
READ-ONLY: every write still goes through its REST route and the store behind it,
which appends one ``teach_session_events`` row in the write's transaction
(``services/runtime/teach_events.py``). This stream:

1. subscribes to the session's ``sse_bus`` wake-up topic (local + Redis fan-out —
   the same bus as ``/runs/{run_id}/events``, no second bus);
2. replays rows with ``seq > Last-Event-ID`` from Postgres;
3. on every wake-up (and on a slow safety poll) reads Postgres again — so the
   frames always come from the durable rows, in ``seq`` order, never from the bus
   payload; a lost or early wake-up costs latency, never an event.

Owner only: another person's (or another tenant's) session is ``404`` before the
stream opens, so an id does not leak. Frames: ``id: <seq>`` · ``event: <kind>`` ·
``data: TeachSessionEvent`` + ``: ping`` heartbeats (same cadence as the run stream).

Also hosts :func:`bind_teach_door` — the request dependency that records which door
(``X-AgentOS-Door: portal|cowork``) a write came from, for the events it produces.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from prometheus_client import Gauge
from sse_starlette import EventSourceResponse, ServerSentEvent

from services.runtime import teach_events

from .auth import Principal, current_principal, tenant_of
from .sse_drain import (  # poll cadence re-exported: tests tune it on this module
    CHASE_POLL_SECONDS, CHASE_WINDOW_SECONDS, SAFETY_POLL_SECONDS, SSE_HEARTBEAT_SECONDS,
    drain_durable, resume_point,
)

logger = logging.getLogger("agentos.api.routes_teach_events")

router = APIRouter(tags=["teach"])

#: Header a client sets to say which door it is (Portal via the BFF, or Cowork).
DOOR_HEADER = "X-AgentOS-Door"

TEACH_EVENTS_SUBSCRIBERS = Gauge(
    "agentos_teach_events_subscribers",
    "Open GET /teach/{id}/events streams, by door (portal | cowork | unknown)",
    ["door"],
)


def door_of(request: Request) -> str | None:
    """The client door claimed by the request, or ``None`` (absent / unknown value)."""
    raw = (request.headers.get(DOOR_HEADER) or "").strip().lower()
    return raw if raw in teach_events.CLIENT_DOORS else None


async def bind_teach_door(request: Request) -> None:
    """Router dependency: stamp this request's door on the events its writes append.
    ``async`` on purpose — it runs in the request task, so the contextvar it sets is
    seen by the endpoint and by the threads it hands work to."""
    teach_events.set_door(door_of(request))


def _db_url() -> str:
    from .config import get_db_url

    return get_db_url()


def _owned_session(session_id: str, p: Principal) -> dict[str, Any]:
    """The session iff ``p`` owns it (tenant + owner), else ``404`` (never 403)."""
    from ._teams_helpers import _get_store

    sess = _get_store().get(session_id)
    tenant = tenant_of(p)
    owner = (sess or {}).get("owner")
    if sess is None or sess.get("tenant_id") != tenant or (owner and owner != p.username):
        raise HTTPException(404, "session not found")
    return sess


def _frame(event: dict[str, Any]) -> ServerSentEvent:
    body = {k: event[k] for k in ("seq", "kind", "at", "door", "payload")}
    return ServerSentEvent(data=json.dumps(body, ensure_ascii=False, default=str),
                           event=event["kind"], id=str(event["seq"]))


async def stream_session_events(
    request: Any, *, session_id: str, tenant_id: str, last_seq: int, dsn: str,
) -> AsyncIterator[ServerSentEvent]:
    """Replay-then-tail generator (module-level so tests drive it without a server) —
    the shared durable drain (``sse_drain.drain_durable``, also behind the run stream)."""
    def read_since(after_seq: int) -> list[dict[str, Any]]:
        return teach_events.list_since(dsn, session_id=session_id, tenant_id=tenant_id,
                                       after_seq=after_seq)

    async for frame in drain_durable(
            request, topic=teach_events.topic(session_id), read_since=read_since,
            to_frame=_frame, last_seq=last_seq, page=teach_events.REPLAY_PAGE,
            wake_seq=lambda envelope: (envelope.get("data") or {}).get("seq"),
            safety_poll=SAFETY_POLL_SECONDS, chase_poll=CHASE_POLL_SECONDS,
            chase_window=CHASE_WINDOW_SECONDS):
        yield frame


async def _counted(stream: AsyncIterator[ServerSentEvent], door: str):
    gauge = TEACH_EVENTS_SUBSCRIBERS.labels(door=door)
    gauge.inc()
    try:
        async for frame in stream:
            yield frame
    finally:
        gauge.dec()


@router.get("/teach/{session_id}/events")
async def stream_teach_session_events(
    session_id: str, request: Request, p: Principal = Depends(current_principal),
) -> EventSourceResponse:
    """Live events of one teach session — owner only (``404`` otherwise)."""
    sess = await asyncio.to_thread(_owned_session, session_id, p)
    stream = stream_session_events(
        request, session_id=session_id, tenant_id=sess["tenant_id"],
        last_seq=resume_point(request), dsn=_db_url())
    return EventSourceResponse(
        _counted(stream, door_of(request) or "unknown"),
        ping=SSE_HEARTBEAT_SECONDS, ping_message_factory=lambda: ServerSentEvent(comment="ping"),
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


__all__ = ["DOOR_HEADER", "bind_teach_door", "door_of", "router", "stream_session_events"]
