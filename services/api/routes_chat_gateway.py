"""``POST /chat`` — the ONE door for every RAI Cowork turn (G-21).

    POST /chat    intent.route (+ the run rule, R-9, when a confirm starts a run)
                  → Server-Sent Events, AI SDK UI message stream

No ``/api/`` prefix on the decorator: the ingress rewrites ``/api(/|$)(.*)`` →
``/$2`` (rules.md §5.6), so a prefixed route would register where nothing can
reach it. Outside, this is ``https://agentos.test:8443/api/chat``.

The router is THIN on purpose (same shape as ``routes_intent.py``): auth →
surface → frames. Every decision lives behind it —
``runtime/ai/surface_cowork.py`` (guard + gateway + cards for one turn),
``runtime/ai/chat_confirm.py`` (the ``plan_hash`` gate),
``runtime/ai/chat_stream.py`` (the wire), ``runtime/intent/**`` (S0–S6). This
file only decides WHEN something is an HTTP error and WHEN it is a frame.

Two rules from the plan that are enforced HERE because they are HTTP-shaped:

* **Errors before the first frame are ``application/problem+json``** (plan
  §2.1); a failure after the stream opens is an ``error`` part followed by
  ``finish``, never a torn connection. The canonical problem path is
  ``errors.workflow_problem`` + the registered code table, so this surface
  reports like every other migrated route. Three precise codes
  (``CHAT_CONFIRMATION_*``) would make the ``type`` URI say exactly which
  conflict it was; ``error_registry.py`` is the integration stage's file, so the
  handoff carries the request and until then the reason rides in the RFC 9457
  extension member ``reason`` (``confirmation_consumed`` /
  ``plan_hash_mismatch`` / ``confirmation_expired`` / ``confirmation_not_found``).
* **A confirm that starts a run passes the run rule too** (plan AD-9; since
  kb-chat-intent-access R-9 that is ``membership_access.may_trigger`` via
  ``dispatch.may_start_plan``: ``runs.trigger`` ∧ assignment, or an explicit roster
  row). Checked BEFORE the confirmation is consumed, so a 403 never burns it.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import date, datetime
from typing import Annotated, Any, AsyncIterator, Literal, Mapping
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field

from services.runtime.ai.chat_attachment_turn import AttachmentMessage, open_turn
from services.runtime.intent.dispatch import may_start_plan

from ._chat_dispatch import (assert_tool_still_allowed, remember_run, run_context,
                             start_confirmed_plan, tool_reply_now)
from ._cowork_transcript import record_turn
from ._intent_chat import teach_opener
from ._origin_device import bind_origin_device
from .auth import Principal, bearer, require_permission, tenant_of
from .errors import workflow_problem
from .rate_limit_redis import quota_guard
from .routes_intent import MAX_TEXT_CHARS

logger = logging.getLogger("agentos.api.routes_chat_gateway")

router = APIRouter(tags=["chat"])

#: "May ask a digital employee to do your job in chat" (registered in
#: ``permissions.py`` by the T-15 slice).
_PERMISSION = "intent.route"
#: ``reason`` of the confirm refusal (``dispatch.may_start_plan`` said no — R-9).
RUN_DENIED_REASON = "runs_trigger_required"

#: An id the client minted (a thread id, a chip id). Bounded because it reaches
#: SQL as a bound parameter and a log line.
MAX_ID_CHARS = 64
MAX_IDEMPOTENCY_CHARS = 128
#: Ceiling on a single form submission (fields are validated against the
#: definition's own schema downstream; this only stops a megabyte body).
MAX_FORM_VALUES = 32

#: ``reason`` member → canonical code; the status + ``problem+json`` ``type``
#: come from the registry entry. ``expired`` shares the 409 "already used" type
#: with ``consumed`` (both mean unusable); ``reason`` tells them apart.
_CONFIRM_PROBLEM: dict[str, str] = {
    "not_found": "CHAT_CONFIRMATION_NOT_FOUND",   # 404
    "consumed": "CHAT_CONFIRMATION_CONSUMED",     # 409
    "expired": "CHAT_CONFIRMATION_CONSUMED",      # 409
    "mismatch": "CHAT_PLAN_HASH_MISMATCH",        # 409
}


# ── body (discriminated union — plan §2.1) ───────────────────────────────────

class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextMessage(_Message):
    kind: Literal["text"]
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)


class ChipMessage(_Message):
    kind: Literal["chip"]
    of_turn: str = Field(min_length=1, max_length=MAX_ID_CHARS)
    #: The intent label the chip offered. Ids on this wire ARE labels, so a chip
    #: round-trips without the server having to remember what it offered — and
    #: the gateway re-checks the label against the caller's allowed set.
    chip_id: str = Field(min_length=1, max_length=128)


class FormMessage(_Message):
    kind: Literal["form"]
    of_turn: str = Field(min_length=1, max_length=MAX_ID_CHARS)
    #: Same convention as ``chip_id`` (the form card's ``form_id``).
    form_id: str = Field(min_length=1, max_length=128)
    values: dict[str, Any] = Field(default_factory=dict)


class ConfirmMessage(_Message):
    kind: Literal["confirm"]
    of_turn: str = Field(min_length=1, max_length=MAX_ID_CHARS)
    plan_hash: str = Field(min_length=8, max_length=96)
    decision: Literal["approve", "cancel"]


ChatMessage = Annotated[
    TextMessage | ChipMessage | FormMessage | ConfirmMessage | AttachmentMessage,
    Field(discriminator="kind"),
]


class ChatBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    surface: str
    conversation_id: str = Field(min_length=1, max_length=MAX_ID_CHARS)
    turn_id: str | None = Field(default=None, max_length=MAX_ID_CHARS)
    message: ChatMessage


# ── helpers ──────────────────────────────────────────────────────────────────

def _connection():
    from ._kb_db import kb_connection
    return kb_connection


def _problem(code: str, detail: str, *, reason: str, resolution: str = "") -> Exception:
    return workflow_problem(
        code, detail=detail, detail_en=detail,
        resolution=resolution or None, resolution_en=resolution or None,
        scope="chat_gateway", phase="chat",
        extensions={"reason": reason})


def _today(tenant_id: str) -> date:
    """The tenant's calendar day — what "thứ 3 tuần sau" is measured from."""
    from .config import tenant_timezone

    return datetime.now(ZoneInfo(tenant_timezone(tenant_id))).date()


def _label_or_422(raw: str) -> str:
    from services.runtime.intent.labels import is_valid_label

    if not is_valid_label(raw):
        raise _problem("VALIDATION_ERROR",
                       "Lựa chọn này không còn hợp lệ — anh chị thử lại nhé.",
                       reason="unknown_chip",
                       resolution="Gửi lại câu hỏi để em đưa lựa chọn mới.")
    return raw


def _prepare_confirm(
    principal: Principal, tenant_id: str, message: ConfirmMessage, key: str = "",
) -> dict[str, Any]:
    """Authorise, then consume the confirmation. SYNC (DB only), no dispatch.

    A retry carrying the SAME ``Idempotency-Key`` (TD-0466) is answered with the
    run the first attempt started (``replayed_run_id``) — still behind the
    run rule — instead of a 409, and never with a second run.
    """
    from services.runtime.ai import chat_confirm

    with _connection()() as conn:
        replay = None if message.decision == "cancel" else chat_confirm.find_replay(
            conn, tenant_id=tenant_id, turn_id=message.of_turn,
            plan_hash=message.plan_hash, principal_sub=principal.username,
            idempotency_key=key)
        stored = replay or chat_confirm.peek_confirmation(
            conn, tenant_id=tenant_id, turn_id=message.of_turn,
            principal_sub=principal.username)
        if stored is None:
            raise _problem(_CONFIRM_PROBLEM["not_found"],
                           "Không tìm thấy việc cần xác nhận này.",
                           reason="confirmation_not_found")
        kind = str(stored.get("kind") or "")
        # A CANCEL is settled before the run gate: declining work neither starts
        # it nor needs the permission to start it, so a caller who may not
        # trigger runs can still dismiss the card instead of being told 403.
        if kind and not chat_confirm.is_startable(kind, str(stored.get("target") or "")):
            raise _problem("VALIDATION_ERROR",
                           "Việc này chưa chạy được từ kênh chat.",
                           reason="unsupported_kind")
        if kind and message.decision != "cancel" and not may_start_plan(  # R-9 rule
                conn, principal, kind=kind, plan_target=str(stored.get("target") or ""),
                tenant_id=tenant_id):
            raise _problem("PERMISSION_DENIED", "Anh chị chưa có quyền khởi chạy việc này.",
                           reason=RUN_DENIED_REASON)
        assert_tool_still_allowed(conn, principal, stored, tenant_id, message.decision)  # R-11
        if replay is not None:
            return {**run_context(conn, chat_confirm.rebuild_plan(
                        replay, turn_id=message.of_turn), message.of_turn, tenant_id,
                        replay.get("workflow_id")),
                    "replayed_run_id": replay["run_id"]}
        try:
            consumed = chat_confirm.consume_confirmation(
                conn, tenant_id=tenant_id, turn_id=message.of_turn,
                plan_hash=message.plan_hash,
                principal_sub=principal.username, idempotency_key=key or None)
        except chat_confirm.ConfirmationError as exc:
            # BOTH decisions share this mapping. A cancel used to call consume outside
            # the try, so a stale/forged ``plan_hash`` on "Thôi" was a 500 (no handler
            # for ConfirmationError) where the contract (plan §2.1) says 409/404.
            raise _problem(_CONFIRM_PROBLEM.get(exc.reason, "RESOURCE_CONFLICT"),
                           exc.message_vi,
                           reason=f"confirmation_{exc.reason}"
                           if exc.reason != "mismatch" else "plan_hash_mismatch") from exc
        if message.decision == "cancel":
            return {"cancelled": True}
        plan = chat_confirm.rebuild_plan(consumed, turn_id=message.of_turn)
        return {**run_context(conn, plan, message.of_turn, tenant_id,
                              consumed.get("workflow_id")),
                "task_id": consumed.get("task_id")}


# ── streams ──────────────────────────────────────────────────────────────────

async def _turn_stream(
    principal: Principal, tenant_id: str, body: ChatBody, label: str | None,
    token: str | None = None) -> AsyncIterator[str]:
    """text / chip / form: one gateway turn rendered as frames."""
    from services.runtime.ai import chat_cards as cards
    from services.runtime.ai.chat_stream import UiMessageStream
    from services.runtime.ai.surface_cowork import run_turn

    out = UiMessageStream("msg_" + secrets.token_hex(6))
    yield out.start()
    message = body.message
    text, of_turn = getattr(message, "text", "") or "", getattr(message, "of_turn", None)
    values = dict(getattr(message, "values", {}) or {})
    try:
        yield out.card(cards.thinking("Em đang xem lại quy định và quy trình…"))
        today = _today(tenant_id)

        def _work() -> Any:
            with _connection()() as conn:
                return run_turn(
                    conn, principal=principal, tenant_id=tenant_id,
                    kind=message.kind, text=text, label=label, values=values, of_turn=of_turn,
                    today=today, turn_id=body.turn_id, conversation_id=body.conversation_id,
                    open_teach=teach_opener(principal, tenant_id), principal_token=token)

        result = await asyncio.to_thread(_work)
        for frame in out.text(result.text):
            yield frame
        for card in result.cards:
            yield out.card(card)
    except Exception as exc:  # noqa: BLE001 — terminal: never a torn stream
        logger.exception("chat turn failed (surface=%s)", body.surface)
        yield out.error(_safe_error(exc))
    for frame in out.finish():
        yield frame


async def _confirm_stream(prepared: Mapping[str, Any]) -> AsyncIterator[str]:
    """confirm: start the run, then relay its status until it parks or ends."""
    from services.runtime.ai import chat_cards as cards
    from services.runtime.ai.chat_stream import UiMessageStream, relay_run_status
    from services.runtime.ai.chat_run_followup import recheck_of_run
    out = UiMessageStream("msg_" + secrets.token_hex(6))
    yield out.start()
    if prepared.get("cancelled"):
        for frame in out.text("Dạ, em bỏ qua việc này. Anh chị cần gì cứ nhắn em."):
            yield frame
        for frame in out.finish():
            yield frame
        return
    run_id = str(prepared["run_id"])
    workflow_id = str(prepared["workflow_id"])
    store = prepared["store"]
    viewer = prepared.get("principal")  # C-3: the card is read as the person who is chatting
    try:
        async for card in relay_run_status(
                run_id=run_id, workflow_id=workflow_id,
                steps_total=int(prepared.get("steps_total") or 0),
                read_run=lambda: store.get_run(run_id), read_steps=lambda: store.list_steps(run_id),
                read_approval=lambda: _pending_approval(store, run_id, viewer),
                read_recheck=lambda run: recheck_of_run(store, run)):
            yield out.card(card)
        reply = await asyncio.to_thread(tool_reply_now, prepared)  # R-7: the tool's answer
        for frame in out.text(reply or ""):
            yield frame
        chips = cards.next_steps_from_definition(
            prepared.get("definition"), str(prepared.get("turn_id") or "") or None)
        if chips:
            yield out.card(chips)
    except Exception as exc:  # noqa: BLE001 — terminal: never a torn stream
        logger.exception("chat run relay failed (run=%s)", run_id)
        yield out.error(_safe_error(exc))
    for frame in out.finish():
        yield frame


def _pending_approval(store: Any, run_id: str, principal: Any) -> dict | None:
    """The run's pending approval row ``principal`` sees on /approvals, else ``None``
    (C-3: the card goes through the list's own rule, ``_approval_visibility``)."""
    from ._approval_visibility import visible_run_approval

    return visible_run_approval(store, principal, run_id)


def _safe_error(exc: Exception) -> str:
    """User-safe copy for an in-stream failure (never an internal message)."""
    from services.runtime.ai.chat_confirm import ConfirmationError

    if isinstance(exc, ConfirmationError):
        return exc.message_vi
    return "Em gặp lỗi khi xử lý lượt này. Anh chị thử lại giúp em nhé."


# ── route ────────────────────────────────────────────────────────────────────

@router.post("/chat", dependencies=[Depends(bind_origin_device)])
async def chat(
    body: ChatBody,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    p: Principal = Depends(require_permission(_PERMISSION)),
    _q: Principal = Depends(quota_guard),
) -> StreamingResponse:
    """One turn in, one UI message stream out (plan §2.1 / §2.2).

    Everything that can be refused is refused BEFORE the stream opens, so the
    client never has to unwind a half-rendered turn: unknown surface, malformed
    body, a chip that is not a label, a missing ``Idempotency-Key`` on a confirm,
    a confirmation that is not the caller's, already consumed, expired or bound
    to a different plan, and the run rule (R-9). The run itself is started
    here too — a Temporal fault is then an honest 503 instead of an error frame
    on a turn that looked like it had begun.
    """
    from services.runtime.ai.chat_stream import SSE_HEADERS, SSE_MEDIA_TYPE
    from services.runtime.intent.gateway import INTENT_SURFACES

    tenant_id = tenant_of(p)
    if body.surface not in INTENT_SURFACES:
        raise _problem("VALIDATION_ERROR",
                       f"Kênh hội thoại {body.surface!r} chưa được mở.",
                       reason="unknown_surface")
    message = body.message

    if message.kind == "confirm":
        key = (idempotency_key or "").strip()
        if not key or len(key) > MAX_IDEMPOTENCY_CHARS:
            raise _problem("VALIDATION_ERROR",
                           "Thiếu khoá chống trùng (Idempotency-Key).",
                           reason="idempotency_key_required")
        prepared = dict(await asyncio.to_thread(
            _prepare_confirm, p, tenant_id, message, key), principal=p)
        if prepared.get("replayed_run_id"):
            from .routes_runs import _get_store as _runs_store
            prepared.update(run_id=prepared["replayed_run_id"],
                            store=_runs_store(), tenant_id=tenant_id)
        elif not prepared.get("cancelled"):
            prepared.update(await start_confirmed_plan(
                p, tenant_id, prepared,
                principal_token=(creds.credentials if creds else None)))
            await asyncio.to_thread(remember_run, prepared)
        stream = prepared.get("stream") or _confirm_stream(prepared)
    elif message.kind == "attachment":  # H8: owner + conversation checked pre-stream
        stream = await open_turn(p, tenant_id, body, connection=_connection())
    else:
        from ._chat_dispatch import chip_turn_stream  # R-9 retry chip; other turns unchanged
        label = None
        if message.kind == "chip":
            label = _label_or_422(message.chip_id)
        elif message.kind == "form":
            label = _label_or_422(message.form_id)
            if len(message.values) > MAX_FORM_VALUES:
                raise _problem("VALIDATION_ERROR",
                               "Biểu mẫu có quá nhiều trường.",
                               reason="too_many_values")
        stream = await chip_turn_stream(p, tenant_id, body, label, _turn_stream, creds)

    # Starlette cancels on disconnect; H1 §2 stores the exchange after it (best effort).
    return StreamingResponse(record_turn(stream, p, tenant_id, body, connection=_connection()),
                             media_type=SSE_MEDIA_TYPE, headers=dict(SSE_HEADERS))


__all__ = ["AttachmentMessage", "ChatBody", "ChatMessage", "ChipMessage",
           "ConfirmMessage", "FormMessage", "TextMessage", "router"]
