"""KB chatbot endpoints — SSE answer turn + conversation history (spec T-6, D-10).

Routes are registered WITHOUT the ``/api`` prefix (the ingress rewrites
``/api(/|$)(.*)`` → ``/$2``; see ``.kiro/steering/rules.md`` §5.6) and every one
carries ``require_permission`` — auth is deny-by-default.

====================================================  ==========  ===============
``POST   /kb/chat``                                   kb.read     SSE answer turn
``GET    /kb/conversations``                          kb.read     own list (paged, ?q=)
``GET    /kb/conversations/{id}``                     kb.read     own transcript (paged)
``POST   /kb/messages/{id}/feedback``                 kb.read     👍/👎 + reason
``GET    /kb/scopes/mine``                            kb.read     choosable scopes
``*      /kb/chat-switch*``                           see module  R-40 kill switch
====================================================  ==========  ===============

Ownership is enforced in the handler on top of the permission: ``kb.read`` says
"may use the chatbot", it does NOT say "may read another employee's
conversation" (R-09). The SSE plumbing mirrors ``routes_teams_chat`` — a sync
generator driven through ``asyncio.to_thread``, the same ``delta / tool_call /
done / error`` vocabulary (plus ``rewrite``, R-29), and the contract fields
filtered on the way out.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any, Literal

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from . import admission
from ._kb_chat_sse import _STREAM_END, _event_stream, _sse_frame  # noqa: F401 (re-export)
from ._kb_chat_contract import (
    DONE_FIELDS, conversation_detail, cursor_errors, done_payload,
    forbid_offset_params, own_conversation,
)
from ._intent_chat import parse_intent_label, portal_turn
from ._kb_db import kb_connection
from ._kb_turn_conn import kb_turn_connection
from ._kb_replay_principal import kb_chat_principal
from ._kb_response import KbJSONResponse
from .auth import Principal, bearer, require_permission, tenant_of
from .rate_limit_redis import quota_guard
from .routes_chat_gateway import MAX_FORM_VALUES, MAX_ID_CHARS
from services.runtime.knowledge import metrics as kb_metrics

logger = logging.getLogger("agentos.api.routes_kb_chat")

router = APIRouter(tags=["kb-chat"], default_response_class=KbJSONResponse)

MAX_QUESTION_CHARS = 2000


class KbFormBody(BaseModel):
    """A submitted in-chat ``form`` card (spec access-request-chat-self-service R-1) —
    the SAME shape and limits as Cowork's ``FormMessage`` minus the ``kind`` tag."""

    model_config = ConfigDict(extra="forbid")

    #: ``form.turn_id`` of the card being answered (its sentence is read again).
    of_turn: str = Field(min_length=1, max_length=MAX_ID_CHARS)
    #: ``form.form_id`` — an intent label, re-checked by the gateway.
    form_id: str = Field(min_length=1, max_length=128)
    #: ``{field name: value}``; checked against the input contract downstream.
    values: dict[str, Any] = Field(default_factory=dict, max_length=MAX_FORM_VALUES)


class ChatBody(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=64)
    message: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS)
    #: The user's answer to a ``needs_scope`` ask-back (ADR-0054 §2). The server
    #: never fills it in — and it is NOT needed on follow-ups, because the
    #: conversation keeps its scope server-side (R-30).
    scope_id: int | None = Field(default=None, ge=1)
    #: The user's answer to a ``needs_clarify`` ask-back: the ``section_id`` of the
    #: chosen ``done.data.clarify_options[]`` entry (R-31). Retrieval is then
    #: restricted to that section.
    section_id: int | None = Field(default=None, ge=1)
    #: Deliberately DROP the conversation's kept scope (ADR-0054 §2 "đổi được bất
    #: kỳ lúc nào"). A separate flag because ``scope_id: null`` only means "this
    #: question names no scope", which still inherits the kept one (R-30).
    clear_scope: bool = False
    #: The user's pick on a gateway ``clarify`` card (spec R-1): an intent label the
    #: gateway re-checks against the caller's allowed set before routing.
    intent_label: str | None = Field(default=None, max_length=128)
    #: The values of an in-chat form card (R-1); ``message`` then only labels the turn.
    form: KbFormBody | None = None


class FeedbackBody(BaseModel):
    value: int = Field(..., description="1 = 👍, -1 = 👎")
    #: R-9 quick reason, MANDATORY on 👎 (checked in the handler, which knows the
    #: ``value``): a 👎 with no reason is unactionable on the review screen.
    #: Vocabulary = the DB CHECK's (``kb_feedback_store.FEEDBACK_REASONS``).
    reason: Literal["wrong_info", "missing_info", "irrelevant",
                    "hard_to_understand", "other"] | None = None
    note: str | None = Field(default=None, max_length=1000)


# ── POST /kb/chat ────────────────────────────────────────────────────────────


def _prepare_turn(
    conn: Any, p: Principal, tenant_id: str, body: ChatBody, turn_id: str,
    principal_token: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Resolve/create the conversation and build the cascade generator (sync).

    The conversation exists BEFORE the gateway runs, so both branches report into it
    (#2968). The person's row is written once per turn by the ONE writer
    (``kb_answer_store.insert_message``): ``run_kb_turn`` writes it on the KB branch,
    this function on a gateway-handled turn — never both.
    """
    from services.runtime.ai import kb_answer_store as store
    from services.runtime.ai.kb_answer import run_kb_turn

    message = body.message.strip()
    if not message:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"message": "required"}})
    form = body.form.model_dump() if body.form is not None else None
    if form is not None:
        form["form_id"] = parse_intent_label(form["form_id"])  # grammar-valid or 422
    chosen_label = parse_intent_label(body.intent_label)
    if body.conversation_id:
        own_conversation(conn, tenant_id, body.conversation_id, p)
        conversation_id = body.conversation_id
    else:
        conversation_id = store.create_conversation(
            conn, tenant_id, p.username, title=message)
    # Spec R-1: the ONE Intent Gateway first; ``None`` ⇒ the KB cascade, unchanged.
    routed = portal_turn(conn, p, tenant_id, text=message, turn_id=turn_id,
                         conversation_id=conversation_id, chosen_label=chosen_label,
                         principal_token=principal_token, form=form)
    if routed is not None:
        # #2968: the transcript keeps what the person sent, as run_kb_turn does.
        store.insert_message(conn, tenant_id, conversation_id, role="user", content=message)
        store.touch_conversation(conn, tenant_id, conversation_id, title=message)
        return (frame for frame in routed)  # a generator: the stream closes it
    return run_kb_turn(
        conn, tenant_id=tenant_id, user_sub=p.username,
        conversation_id=conversation_id, question=message,
        groups=list(p.groups), roles=list(p.roles),
        department_codes=list(getattr(p, "departments", []) or []),
        chosen_scope_id=body.scope_id, section_id=body.section_id,
        clear_scope=body.clear_scope, turn_id=turn_id,
    )


@router.post("/kb/chat")
async def kb_chat(
    body: ChatBody, request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    # kb.read, or the tenant's regression-replay identity (kb-learning-loop R-3).
    p: Principal = Depends(kb_chat_principal),
    _q: Principal = Depends(quota_guard),
) -> StreamingResponse:
    """One question → SSE stream (``delta`` / ``tool_call`` / ``done`` / ``error``).

    Uses a PARKING turn connection (:func:`kb_turn_connection`, TD-0315): the turn
    returns its pooled connection to the pool on every ``commit()`` and re-leases
    lazily, so it never holds a pool slot while waiting on the LLM (guard, rewrite,
    compose, output-guard). The user row is committed before any model call and the
    assistant row when the turn ends; read-your-writes still holds because every
    write is committed before the connection is returned to the pool.
    """
    tenant_id = tenant_of(p)
    turn_id = f"kbt_{uuid.uuid4().hex[:12]}"

    # T-7 / R-13 backpressure: admit the turn (bounded concurrent turns) BEFORE
    # opening a DB connection or touching the model. Rejected ⇒ a polite "Em đang
    # bận" frame on a 200 SSE stream (verdict ``abstained``, tier ``busy``) — NEVER
    # a 503, never a liveness-kill. Acquired on the event loop so the bounded wait
    # YIELDS (``/healthz`` stays responsive). Copy is the surface's (``kb_persona``).
    try:
        slot = await admission.acquire_admission("kb_chat")
    except admission.TurnRejected:
        from services.runtime.ai import kb_persona

        async def _busy() -> AsyncIterator[str]:
            fr = admission.busy_event(kb_persona.GUARD_BUSY_REPLY, turn_id=turn_id)
            yield _sse_frame(fr["event"], done_payload(fr["data"]))

        return StreamingResponse(
            _busy(), media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
        )

    # R-1/R-2/R-4 per-tenant SLO timer (T-8); first-frame deferred to ``finish``
    # (the tier is only known at ``done``).
    timer = kb_metrics.KbTurnTimer(tenant_id)

    cm = kb_turn_connection()
    conn = cm.__enter__()
    try:
        # The person's own bearer: a slot whose choices come from a read tool
        # (`x-agentos-options-from`) is loaded AS them (spec leave-request-aegis R-4).
        token = getattr(creds, "credentials", None)
        events = await asyncio.to_thread(_prepare_turn, conn, p, tenant_id, body, turn_id,
                                         token)
    except BaseException:
        # A validation / ownership HTTPException (422/404) is a client outcome, not a
        # stream error — do NOT count it on the R-4 error metric. Just release the
        # admitted slot + the pooled connection and let it propagate.
        cm.__exit__(None, None, None)
        slot.release()
        raise

    async def _stream() -> AsyncIterator[str]:
        try:
            async for frame in _event_stream(events, request, turn_id=turn_id, timer=timer):
                yield frame
        finally:
            # Off the loop, after the in-flight step drained; the slot is released
            # whatever happens (a skipped release leaks admission for good).
            try:
                with anyio.CancelScope(shield=True):
                    await asyncio.to_thread(cm.__exit__, None, None, None)
            finally:
                slot.release()

    return StreamingResponse(
        _stream(), media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


# ── conversations ────────────────────────────────────────────────────────────


@router.get("/kb/conversations")
async def list_conversations(
    request: Request, limit: int = 50, cursor: str | None = None, q: str | None = None,
    p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """One PAGE of the caller's OWN conversations, newest first (R-09).

    Cursor pagination per ``docs/conventions/api-contract.md`` §3:
    ``?cursor=<opaque>&limit=<default 50, max 200>`` → ``{conversations, next_cursor,
    has_more}``. ``limit`` is CLAMPED (not rejected); a cursor the server did not mint
    fails loud with 400 (never a silent page 1), and so does ``?offset=``/``?page=``.

    ``?q=`` (R-28) narrows to the caller's own threads whose title or own question
    text contains the needle, diacritic-insensitively — a WHERE-clause filter, so
    this envelope and the owner scoping are untouched (predicate + rationale:
    ``kb_conversation_page._SEARCH_SQL``).
    """
    from services.runtime.ai.kb_conversation_page import list_page

    forbid_offset_params(request)
    with cursor_errors(), kb_connection() as conn:
        return list_page(conn, tenant_of(p), p.username, limit=limit, cursor=cursor, q=q)


@router.get("/kb/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str, request: Request, limit: int = 50,
    before: str | None = None,
    p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """One PAGE of a transcript the caller owns — the NEWEST page first (TD-0343).

    Reopening a conversation must land where the employee left off, so the window
    starts at the newest message and walks BACKWARDS: ``?before=<older_cursor>``
    returns the page just before the one in hand (api-contract §3 cursor paging,
    same codec as the list). ``messages`` is always oldest-first inside a page, so
    the FE renders a page as-is and prepends older ones; ``has_older`` is what
    keeps the "Xem tin cũ hơn" control on screen.

    Before this, the read was ``LIMIT 50`` oldest-first: a thread past ~25 turns
    reopened on its OPENING turns and the latest answer could not be reached at
    all.
    """
    from services.runtime.ai import kb_answer_store as store

    forbid_offset_params(request)
    tenant_id = tenant_of(p)
    with kb_connection() as conn:
        row = own_conversation(conn, tenant_id, conversation_id, p)
        with cursor_errors():
            page = store.list_message_page(
                conn, tenant_id, conversation_id, limit=limit, before=before)
        detail = conversation_detail(conn, tenant_id, row, page)
    from ._kb_chat_viewer import with_viewer_state  # chat-inline-approval R-2 / R-4

    # Off the loop: per approval and per followed run, on a transcript polled every 10 s.
    return {**detail, "messages": await asyncio.to_thread(with_viewer_state, detail["messages"], p)}


@router.post("/kb/messages/{message_id}/feedback")
async def message_feedback(
    message_id: str, body: FeedbackBody,
    p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """👍/👎 (+ reason) on an assistant message in the caller's own conversation.

    A 👎 REQUIRES ``reason`` (R-9) — the review screen groups by it. The enum is
    the body model's job, so the only check here is "a 👎 carried one"; the DB
    independently refuses a reason with no vote (``kb_message_feedback_reason_chk``).
    """
    from services.runtime.ai import kb_answer_store as store
    from services.runtime.ai import kb_feedback_store as feedback_store

    if body.value not in (1, -1):
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"value": "chỉ nhận 1 hoặc -1"}})
    if body.value == -1 and not body.reason:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"reason": "bắt buộc khi đánh giá không hữu ích"},
            "message_vi": "Hãy chọn lý do để bộ phận quản trị biết cần sửa gì."})
    tenant_id = tenant_of(p)
    with kb_connection() as conn:
        message = store.get_message(conn, tenant_id, message_id)
        if message is None or message.get("user_sub") != p.username:
            raise HTTPException(404, {"error": "MESSAGE_NOT_FOUND"})
        if message.get("role") != "assistant":
            raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                      "detail": "chỉ đánh giá được câu trả lời"})
        feedback_store.set_feedback(conn, tenant_id, message_id, value=body.value,
                                    note=body.note or "", reason=body.reason)
        # A T1 answer is a published FAQ: its 👍/👎 also feeds the auto-retract
        # rule (≥3 👎 / 30 ngày ⇒ gỡ khỏi T1, R-25). Not a T1 answer ⇒ no-op.
        from services.runtime.knowledge import faq_lifecycle

        faq_id = faq_lifecycle.faq_id_for_message(conn, tenant_id, message_id)
        retracted = False
        if faq_id is not None:
            outcome = faq_lifecycle.record_faq_feedback(
                conn, tenant_id, faq_id, body.value == 1, message_id=message_id)
            retracted = bool(outcome.get("retracted"))
            conn.commit()
    return {"ok": True, "message_id": message_id, "value": body.value,
            "reason": body.reason, "faq_retracted": retracted}


@router.get("/kb/scopes/mine")
async def my_scopes(p: Principal = Depends(require_permission("kb.read"))) -> dict:
    """Scopes the asker may choose when answering a ``needs_scope`` question.

    ``is_own`` marks the scopes mapped from the caller's SSO department codes.
    ``account_scope`` is the one that is actually USABLE as a basis (R-26 /
    ADR-0054 §2b): exactly one mapped scope ⇒ that scope, which the cascade
    applies with the LOWEST precedence and the UI shows on the chip. Zero or
    several mapped scopes ⇒ ``null``: electing one of them would be the guess
    ADR-0054 forbids, so the ask-back protocol runs instead. The rule lives in
    ``kb_scope.account_scope`` only — the FE must not re-derive it.
    """
    from services.runtime.ai import kb_scope as scope_mod

    tenant_id = tenant_of(p)
    departments = list(getattr(p, "departments", []) or [])
    with kb_connection() as conn:
        scopes = scope_mod.list_visible_scopes(conn, tenant_id)
    own = set(scope_mod.scope_ids_for_departments(scopes, departments))
    account = scope_mod.account_scope(scopes, departments)
    return {
        "scopes": [
            {"id": s.id, "label": s.label, "business_unit": s.business_unit,
             "is_own": s.id in own}
            for s in scopes
        ],
        "departments": departments,
        "account_scope": account.as_option() if account else None,
    }


# R-40 kill switch routes (/kb/chat-switch*) ride this router tree (app.py untouched).
from .routes_kb_chat_switch import router as _chat_switch_router  # noqa: E402

router.include_router(_chat_switch_router)

__all__ = ["DONE_FIELDS", "router"]
