"""SSE streams — /runs/{run_id}/events, /approvals/stream, /runs/stream.

Extracted from app.py (P7a, mechanical behavior-preserving move). The
StreamingResponse/event-bus behaviour is preserved verbatim: the pure-ASGI
``_TraceMiddleware`` (in app.py) passes these EventSourceResponse streams straight
through, so heartbeats + disconnect handling are unchanged.

Run-stream frames (spec teach-recorded-workflow-e2e D-13 / R-16): the stream is
kind-agnostic (any envelope on ``runs:{run_id}`` is relayed). Every such envelope is
a row of the run's DURABLE log (``services.runtime.run_stream_events``, review UI-1):
``id`` = the row's ``seq`` (monotonic per run, the same on every API replica and
after a restart); ``Last-Event-ID: N`` replays rows ``seq > N``; no header (or ``0``)
replays the whole retained log, so a page opened after a frame still sees it. The
three frames
both doors render the same way — ``map_item``, ``awaiting_login``, ``run_result`` —
are published through :func:`publish_run_frame` (``run_frames.py``), which checks each payload against
its contract shape (``RunMapItemEvent`` / ``RunAwaitingLoginEvent`` /
``RunResultEvent``) and refuses a malformed one loudly instead of shipping a frame
the Portal reducer or Cowork would silently misread.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sse_starlette import EventSourceResponse, ServerSentEvent
from starlette.requests import Request as _SSE_Request

from .auth import Principal, current_principal, tenant_of
from .run_frames import (  # noqa: F401 — re-exported (S1-F callers import them from here)
    RUN_FRAME_KEYS, RunFrameInvalid, _check_run_frame, publish_run_frame,
)
from .sse_bus import TOPIC_APPROVALS_GLOBAL, TOPIC_RUNS_GLOBAL, topic_run_events
from services.runtime import run_stream_events

from .sse_drain import SSE_HEARTBEAT_SECONDS as _SSE_HEARTBEAT_SECONDS, drain_subscription as _drain_subscription
from .sse_drain import drain_durable as _drain_durable, resume_point as _resume_point

router = APIRouter(tags=["sse"])

def _authorize(p: Principal, permission_key: str):
    """SSE inline gate → the ONE dual-read evaluator (role-parameterization P1;
    replaces the matrix-only ``_sse_roles`` resolver so SSE decisions carry the
    same shadow telemetry as every ``require_permission`` dep)."""
    from .authz_evaluator import authorize
    return authorize(p, permission_key)


def _subscriber_tenant(p: Principal) -> str | None:
    """Tenant filter for a GLOBAL-firehose subscriber. Admins → ``None`` (see
    all). A non-admin's tenant comes ONLY from the verified identity (fail-closed
    via ``tenant_of``: a human token with no chain is rejected 403)."""
    if p.is_admin:
        return None
    return tenant_of(p)


@router.get("/runs/{run_id}/events")
async def sse_run_events(run_id: str, request: _SSE_Request, p: Principal = Depends(current_principal)) -> EventSourceResponse:
    decision = _authorize(p, "sse.run")
    if not decision.allow:
        raise HTTPException(403, f"requires one of roles: {list(decision.allowed_roles)}")
    # Hard tenant gate: a tenant-A user must not subscribe to tenant-B's run
    # events. Reuses the run-scoped gate (admin bypass, legacy chain-less run
    # allowed, 404 unknown run, 403 cross-tenant). Lazy import avoids the
    # app↔routes_runs_views import cycle at module load.
    from .routes_runs_views import _assert_run_tenant
    from .routes_runs import _get_store
    _assert_run_tenant(_get_store(), run_id, p)
    return EventSourceResponse(
        stream_run_events(request, run_id=run_id, last_seq=_resume_point(request), dsn=_db_url()),
        ping=_SSE_HEARTBEAT_SECONDS, ping_message_factory=lambda: ServerSentEvent(comment="ping"),
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


def _db_url() -> str:
    from .config import get_db_url
    return get_db_url()


def _run_frame(row: dict) -> ServerSentEvent:
    envelope = row["envelope"]
    return ServerSentEvent(data=json.dumps(envelope, default=str),
                           event=envelope.get("event"), id=str(row["seq"]))


async def stream_run_events(request, *, run_id: str, last_seq: int, dsn: str):
    """Replay-then-tail over the run's durable log (shared ``drain_durable``)."""
    def read_since(after_seq: int) -> list[dict]:
        return run_stream_events.list_since(dsn, run_id=run_id, after_seq=after_seq)

    async for frame in _drain_durable(request, topic=topic_run_events(run_id),
                                      read_since=read_since, to_frame=_run_frame,
                                      last_seq=last_seq, page=run_stream_events.REPLAY_PAGE):
        yield frame


@router.get("/approvals/stream")
async def sse_approvals_stream(request: _SSE_Request, p: Principal = Depends(current_principal)) -> EventSourceResponse:
    decision = _authorize(p, "sse.approvals")
    if not decision.allow:
        raise HTTPException(403, f"requires one of roles: {list(decision.allowed_roles)}")
    # Tenant-filter the firehose: a non-admin sees ONLY their tenant's approval
    # events (+ untagged legacy/system). Without this every tenant's approvals
    # leaked to any role-holder.
    return EventSourceResponse(_drain_subscription(request, TOPIC_APPROVALS_GLOBAL,
            tenant=_subscriber_tenant(p)),
        ping=_SSE_HEARTBEAT_SECONDS, ping_message_factory=lambda: ServerSentEvent(comment="ping"),
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


@router.get("/runs/stream")
async def sse_runs_stream(request: _SSE_Request, p: Principal = Depends(current_principal)) -> EventSourceResponse:
    decision = _authorize(p, "sse.run")
    if not decision.allow:
        raise HTTPException(403, f"requires one of roles: {list(decision.allowed_roles)}")
    # Tenant-filter the firehose: a non-admin sees ONLY their tenant's run events
    # (+ untagged legacy/system). Without this every tenant's runs leaked.
    return EventSourceResponse(_drain_subscription(request, TOPIC_RUNS_GLOBAL,
            tenant=_subscriber_tenant(p)),
        ping=_SSE_HEARTBEAT_SECONDS, ping_message_factory=lambda: ServerSentEvent(comment="ping"),
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})
