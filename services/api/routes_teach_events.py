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
import time
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from prometheus_client import Gauge
from sse_starlette import EventSourceResponse, ServerSentEvent

from services.runtime import teach_events

from .auth import Principal, current_principal, tenant_of
from .sse_bus import sse_bus
from .sse_drain import SSE_HEARTBEAT_SECONDS

logger = logging.getLogger("agentos.api.routes_teach_events")

router = APIRouter(tags=["teach"])

#: Header a client sets to say which door it is (Portal via the BFF, or Cowork).
DOOR_HEADER = "X-AgentOS-Door"
#: Safety re-read of Postgres when no wake-up arrived (covers a lost publish).
SAFETY_POLL_SECONDS = 5.0
#: After a wake-up whose row is not visible yet (publisher not committed), re-read
#: this often, for at most ``CHASE_WINDOW_SECONDS``.
CHASE_POLL_SECONDS = 0.25
CHASE_WINDOW_SECONDS = 3.0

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


def _last_event_id(request: Request) -> int:
    raw = (request.headers.get("Last-Event-ID") or "").strip()
    try:
        return max(int(raw), 0) if raw else 0
    except ValueError:
        return 0  # unreadable resume point ⇒ replay the retained window (never skip)


def _frame(event: dict[str, Any]) -> ServerSentEvent:
    body = {k: event[k] for k in ("seq", "kind", "at", "door", "payload")}
    return ServerSentEvent(data=json.dumps(body, ensure_ascii=False, default=str),
                           event=event["kind"], id=str(event["seq"]))


async def stream_session_events(
    request: Any, *, session_id: str, tenant_id: str, last_seq: int, dsn: str,
) -> AsyncIterator[ServerSentEvent]:
    """Replay-then-tail generator (module-level so tests drive it without a server)."""
    async with sse_bus.subscribe(teach_events.topic(session_id)) as queue:
        want = last_seq
        next_poll = 0.0  # read Postgres immediately (the replay)
        chase_until = 0.0
        while True:
            if await request.is_disconnected():
                return
            now = time.monotonic()
            if now >= next_poll:
                rows = await asyncio.to_thread(
                    teach_events.list_since, dsn, session_id=session_id,
                    tenant_id=tenant_id, after_seq=last_seq)
                for row in rows:
                    last_seq = row["seq"]
                    yield _frame(row)
                if len(rows) == teach_events.REPLAY_PAGE:
                    continue  # more retained rows than one page — keep replaying
                if want > last_seq and now < chase_until:
                    next_poll = now + CHASE_POLL_SECONDS  # publisher not committed yet
                else:
                    want = last_seq
                    next_poll = now + SAFETY_POLL_SECONDS
            timeout = max(min(next_poll - time.monotonic(), 1.0), 0.0)
            try:
                _eid, envelope = await asyncio.wait_for(queue.get(), timeout=timeout)
            except asyncio.TimeoutError:
                continue
            seq = (envelope.get("data") or {}).get("seq")
            if isinstance(seq, int) and seq > want:
                want = seq
                chase_until = time.monotonic() + CHASE_WINDOW_SECONDS
                next_poll = 0.0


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
        last_seq=_last_event_id(request), dsn=_db_url())
    return EventSourceResponse(
        _counted(stream, door_of(request) or "unknown"),
        ping=SSE_HEARTBEAT_SECONDS, ping_message_factory=lambda: ServerSentEvent(comment="ping"),
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


__all__ = ["DOOR_HEADER", "bind_teach_door", "door_of", "router", "stream_session_events"]
