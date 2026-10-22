"""T-1.3b — Chat SSE endpoints for the AI-native teams/new wizard.

Spec: docs/specs/teams-new-ai-native-redesign.html — R-01 (streaming, AC-1.1/
AC-1.4), R-02 (durable transcript AC-2.1 + audit AC-2.3), R-08 (AC-8.1 tokens
ride THIS HTTP response, never sse_bus; AC-8.3 rate limit + cost cap).

Endpoints (pinned FE↔BE contract):

* ``POST /teach/{session_id}/chat`` ``{"message": str}`` →
  ``StreamingResponse text/event-stream`` with the event vocabulary
  ``delta / tool_call / draft_updated / done / error``. Tokens stream directly
  on this response; ``draft_updated`` is ADDITIONALLY fanned out over sse_bus
  (topic ``teams:{sid}``) so other open tabs reconcile (AC-8.1).
* ``POST /teach/{session_id}/chat/undo`` ``{"turn_id": str}`` → restores every
  draft field that turn changed, returns ``{ok, analysis, changed_fields, version}``.

Kept separate from ``routes_teams.py`` (921 LOC); included in ``app.py`` like ``routes_teams_directives``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ._teams_helpers import (
    check_tenant_limit,
    _emit_sse,
    _get_store,
    _get_tenant_id,
    _record_audit,
    _require_session,
)
from .auth import Principal, current_principal
from .config import llm_mock_enabled, settings
from .routes_teach_events import bind_teach_door  # D-13: door of the chat_turn events
from .teams_chat_store import get_teams_chat_store

logger = logging.getLogger("agentos.api.routes_teams_chat")

router = APIRouter(prefix="/teach", tags=["teach-chat"], dependencies=[Depends(bind_teach_door)])

# Contract: GET /teach/{id} returns the 50 most recent transcript rows; the
# same window is what the skill loop receives (it trims further to last-12).
CHAT_HISTORY_LIMIT = 50

# D-2.1: the deterministic mock stream emits chunks with no engine-side sleep —
# pacing is a ROUTE concern (30-50ms/chunk) so the keyless path still *looks*
# token-streamed (AC-1.4) without making the engine non-deterministic.
_MOCK_DELTA_PACING_S = 0.03

# done.data keys that are part of the SSE contract. run_chat_turn additionally
# carries internal keys (``analysis``, ``analysis_snapshot``) for persistence +
# undo plumbing — those are stripped before the frame goes on the wire.
_DONE_CONTRACT_FIELDS = (
    "reply", "analysis_changed", "suggested_replies", "clarifying_questions",
    "mock", "turn_id",
)

# End-of-iteration marker for driving the sync generator via asyncio.to_thread.
_STREAM_END = object()


class ChatBody(BaseModel):
    message: str = Field(..., max_length=4000)


class ChatUndoBody(BaseModel):
    turn_id: str


class TelemetryBody(BaseModel):
    """teams-unified-flow (R-13) funnel transition. ``input_type`` (text/upload/both
    — how the user seeded step 1), ``phase`` and ``event`` are validated against
    fixed enums in the route (fail-closed 422); ``elapsed_seconds`` is the
    FE-measured time since the user started this session (time-to-value) — optional,
    since the start clock lives client-side."""
    input_type: str
    phase: str
    event: str
    elapsed_seconds: float | None = Field(default=None, ge=0)


# ── Shared projection (chat endpoint history + GET /{id} chat_history) ───────


def chat_history_projection(
    session_id: str, tenant_id: str, limit: int = CHAT_HISTORY_LIMIT,
) -> list[dict[str, Any]]:
    """Last-``limit`` transcript rows in the pinned contract shape
    ``{role, content, ts, phase, turn_id}`` (ascending ts — render-ready).
    Used by BOTH the chat endpoint (model history input) and routes_teams
    ``get_draft`` (resume hydration, AC-2.1)."""
    rows = get_teams_chat_store().list_messages(session_id, tenant_id, limit=limit)
    return [
        {
            "role": r["role"], "content": r["content"], "ts": r["ts"],
            "phase": r["phase"], "turn_id": r["turn_id"],
        }
        for r in rows
    ]


# ── SSE plumbing ─────────────────────────────────────────────────────────────


def _sse_frame(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _persist_assistant_turn(
    session_id: str, tenant_id: str, p: Principal, phase: str, turn_id: str,
    done_data: dict[str, Any], tool_calls: list[dict[str, Any]],
) -> None:
    """Persist the assistant row (+ undo snapshot) and the AC-2.3 audit row for
    one completed turn. Runs in a worker thread (sync DB I/O).

    The transcript write is best-effort AT THIS POINT: the reply has already
    streamed to the user, so failing the whole response over a transcript-row
    write would discard a successful turn. The user row was written BEFORE
    streaming — a hard store outage already failed the request there.
    """
    snapshot = done_data.get("analysis_snapshot")
    try:
        get_teams_chat_store().append_message(
            session_id, tenant_id, "assistant",
            str(done_data.get("reply") or ""), phase, turn_id,
            tool_calls=tool_calls or None,
            analysis_snapshot=snapshot if isinstance(snapshot, dict) else None,
        )
    except Exception as exc:  # noqa: BLE001 — reply already delivered; log loud, don't retract it
        logger.error(
            "chat %s: assistant transcript row failed (turn delivered, row lost): %s",
            turn_id, exc,
        )
    # AC-2.3: the chat turn is an AI decision — same audit trail as the HTTP
    # mutation routes (the legacy /refine endpoint missed this; don't repeat it).
    # _record_audit never raises.
    _record_audit(
        tenant_id, session_id, p, "chat_turn", phase,
        after_state={
            "turn_id": turn_id,
            "reply_chars": len(str(done_data.get("reply") or "")),
            "analysis_changed": bool(done_data.get("analysis_changed")),
            "tool_calls": [t.get("name") for t in tool_calls],
            "mock": bool(done_data.get("mock")),
        },
    )


async def _chat_event_stream(
    events: Iterator[dict[str, Any]], request: Request, *,
    session_id: str, tenant_id: str, p: Principal, phase: str, turn_id: str,
    mock: bool,
) -> AsyncIterator[str]:
    """Bridge the SYNC ``run_chat_turn`` generator onto the async SSE response.

    Each ``next()`` runs via ``asyncio.to_thread`` (D-2.1 — the generator does
    blocking LLM/store I/O). Events map 1:1 onto the contract vocabulary;
    ``draft_updated`` is also fanned out over sse_bus for other tabs (AC-8.1 —
    the bus NEVER carries token deltas). A client disconnect stops the drive
    loop cleanly; the generator is always closed in ``finally``.
    """
    tool_calls: list[dict[str, Any]] = []
    # W2.5 ask_user: the FE treats the question as TURN-ENDING and aborts the
    # stream immediately — but the engine still yields its `done` (which carries
    # the transcript + audit persistence). Once an ask_user frame went out, keep
    # DRAINING the generator (without yielding to the gone client) so the
    # assistant row with the interview question always lands in the transcript.
    # The remaining work after ask_user is event construction only (the engine
    # broke out of the LLM loop), so the silent drain is cheap and bounded.
    ask_seen = False
    client_gone = False
    try:
        while True:
            if not client_gone and await request.is_disconnected():
                if not ask_seen:
                    return
                client_gone = True
            try:
                evt = await asyncio.to_thread(next, events, _STREAM_END)
            except Exception as exc:  # noqa: BLE001 — terminal: surface as event:error, never a torn stream
                # Per T-1.1 retry policy, mid-stream provider failures (after the
                # first token) PROPAGATE out of run_chat_turn — terminate the SSE
                # stream with the contract error event instead of a torn response.
                logger.error("chat %s: stream failed mid-turn: %s", turn_id, exc)
                if not client_gone:
                    yield _sse_frame("error", {
                        "error": "STREAM_FAILED",
                        "message_vi": "Cuộc trò chuyện bị gián đoạn — vui lòng thử lại.",
                    })
                return
            if evt is _STREAM_END:
                return
            name = str(evt.get("event") or "")
            data = evt.get("data") or {}
            if name == "delta":
                if not client_gone:
                    yield _sse_frame("delta", data)
                    if mock:
                        # AC-1.4: pace the deterministic mock chunks so the keyless
                        # path still streams visibly (engine emits without sleeping).
                        await asyncio.sleep(_MOCK_DELTA_PACING_S)
            elif name == "tool_call":
                tool_calls.append({
                    "name": data.get("name"), "summary_vi": data.get("summary_vi"),
                })
                if not client_gone:
                    yield _sse_frame("tool_call", data)
            elif name == "draft_updated":
                # Cross-tab fan-out: ONLY draft_updated rides the bus (AC-8.1).
                _emit_sse(session_id, "draft_updated", data)
                if not client_gone:
                    yield _sse_frame("draft_updated", data)
            elif name == "ask_user":
                # W2.5 contract frame {question, options?, turn_id} — turn-ending
                # for the FE; arm the post-abort drain (see ask_seen above).
                ask_seen = True
                if not client_gone:
                    yield _sse_frame("ask_user", data)
            elif name == "done":
                await asyncio.to_thread(
                    _persist_assistant_turn,
                    session_id, tenant_id, p, phase, turn_id, data, tool_calls,
                )
                if not client_gone:
                    # Strip the internal persistence keys — contract fields only.
                    yield _sse_frame("done", {k: data.get(k) for k in _DONE_CONTRACT_FIELDS})
                return
            elif name == "error":
                if not client_gone:
                    yield _sse_frame("error", data)
                return
            else:  # future-proof: forward unknown events verbatim
                if not client_gone:
                    yield _sse_frame(name or "message", data)
    finally:
        try:
            await asyncio.to_thread(events.close)
        except Exception as exc:  # noqa: BLE001 — cleanup must never mask the stream outcome
            logger.warning("chat %s: generator close failed: %s", turn_id, exc)


# ── POST /{session_id}/chat ──────────────────────────────────────────────────


@router.post("/{session_id}/chat")
async def chat(
    session_id: str, body: ChatBody, request: Request,
    p: Principal = Depends(current_principal),
) -> StreamingResponse:
    """One chat turn → SSE stream (delta/tool_call/draft_updated/done/error)."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)

    message = body.message.strip()
    if not message:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"message": "required"}})

    # AC-8.3: per-session AND per-user budgets (rolling hour). The keys are
    # tenant-scoped through the shared limiter (Redis-backed when REDIS_URL is
    # set; in-memory per-process fallback — acceptable at replicas=1, W7).
    session_limit = int(getattr(settings, "teams_chat_session_limit_per_hour", 30))
    user_limit = int(getattr(settings, "teams_chat_user_limit_per_hour", 120))
    if not check_tenant_limit(tenant_id, f"chat:{session_id}", session_limit, 3600):
        raise HTTPException(429, {"error": "RATE_LIMITED",
                                  "detail": f"chat limit exceeded ({session_limit}/session/hr)"})
    if not check_tenant_limit(tenant_id, f"chat_user:{p.username}", user_limit, 3600):
        raise HTTPException(429, {"error": "RATE_LIMITED",
                                  "detail": f"chat limit exceeded ({user_limit}/user/hr)"})

    phase = sess.get("phase") or "recruit"
    locale = (request.headers.get("accept-language", "") if request else "")[:2] or "vi"
    turn_id = f"trn_{uuid.uuid4().hex[:12]}"
    mock = llm_mock_enabled()

    # History snapshot BEFORE this turn's user row (the skill receives prior
    # turns; the new message rides in the per-turn envelope).
    history = chat_history_projection(session_id, tenant_id)

    # Persist the user row up-front (AC-2.1): the transcript survives even when
    # the model errors mid-stream. A store outage fails loud HERE (pre-stream).
    chat_store = get_teams_chat_store()
    chat_store.append_message(session_id, tenant_id, "user", message, phase, turn_id)

    analysis = sess.get("analysis")
    # teams-unified-flow (R-11): chat is a persistent assistant at every step — it
    # can interview-then-build OR answer/refine, driven by what the user asks, not by
    # a session mode. No entry_mode fork.
    from services.runtime.ai.chat_worker import run_chat_turn
    events = run_chat_turn(
        session_id, tenant_id, message,
        history=history,
        current_analysis=analysis if isinstance(analysis, dict) else None,
        phase=phase, locale=locale,
        actor=p.username, actor_email=p.email or "", turn_id=turn_id, mock=mock,
    )
    return StreamingResponse(
        _chat_event_stream(
            events, request,
            session_id=session_id, tenant_id=tenant_id, p=p,
            phase=phase, turn_id=turn_id, mock=mock,
        ),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


# ── POST /{session_id}/chat/undo ─────────────────────────────────────────────


@router.post("/{session_id}/chat/undo")
async def chat_undo(
    session_id: str, body: ChatUndoBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Per-turn undo (D-2.5, TD-0169): restore every draft field the turn changed."""
    from services.runtime.ai.chat_worker_undo import restore_undo_snapshot
    from .teams_draft_mutations import DraftMutationError, DraftNoChangeError
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    turn_id = body.turn_id.strip()
    if not turn_id:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"turn_id": "required"}})
    snapshot = get_teams_chat_store().get_snapshot(session_id, tenant_id, turn_id)
    if snapshot is None:
        raise HTTPException(404, {"error": "SNAPSHOT_NOT_FOUND", "detail": f"turn {turn_id}"})
    try:
        receipt, restored = restore_undo_snapshot(store, session_id, tenant_id, snapshot)
    except DraftNoChangeError:  # already undone — idempotent, nothing written
        return {"ok": True, "analysis": sess.get("analysis"), "changed_fields": [],
                "version": int(sess.get("draft_version") or 0)}
    except (DraftMutationError, ValueError) as exc:
        raise HTTPException(409, {"error": getattr(exc, "code", "UNDO_SNAPSHOT_INVALID"),
                                  "detail": str(exc)}) from exc
    changed = {"fields": list(receipt.changed_fields), "version": receipt.after_version,
               "action_id": receipt.action_id}
    _record_audit(tenant_id, session_id, p, "chat_undo", sess.get("phase") or "recruit",
                  before_state={"turn_id": turn_id}, after_state=changed)
    _emit_sse(session_id, "draft_updated", changed)
    return {"ok": True, "analysis": restored.get("analysis", sess.get("analysis")),
            "changed_fields": changed["fields"], "version": receipt.after_version}


# ── POST /{session_id}/telemetry ─────────────────────────────────────────────


@router.post("/{session_id}/telemetry")
async def telemetry(
    session_id: str, body: TelemetryBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """W2.5 (T-2.5.2): record one funnel phase transition for the teams/new entry.

    Tenant- + owner-scoped exactly like the other teams endpoints (the FE only
    reports for the session it owns). Validates the three enums fail-closed, writes
    the metric (counter + time-to-value histogram on the shared registry) AND an
    audit row so the funnel is reconstructable per-tenant after the fact.
    """
    from .teams_telemetry import EVENTS, INPUT_TYPES, PHASES, record_phase_transition

    tenant_id = _get_tenant_id(p)
    store = _get_store()
    _require_session(session_id, tenant_id, store, actor=p.username)

    fields: dict[str, str] = {}
    if body.input_type not in INPUT_TYPES:
        fields["input_type"] = "invalid"
    if body.phase not in PHASES:
        fields["phase"] = "invalid"
    if body.event not in EVENTS:
        fields["event"] = "invalid"
    if fields:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": fields})

    record_phase_transition(
        body.input_type, body.phase, body.event,
        elapsed_seconds=body.elapsed_seconds,
    )
    # Audit row — the durable per-tenant funnel record (metrics are aggregate-only).
    # input_type is the step-1 seed kind (text/upload/both) the FE latched for this
    # session — the durable funnel dimension (R-13).
    _record_audit(
        tenant_id, session_id, p, "teams_telemetry", body.phase,
        after_state={
            "input_type": body.input_type,
            "phase": body.phase,
            "event": body.event,
            "elapsed_seconds": body.elapsed_seconds,
        },
    )
    return {"ok": True}
