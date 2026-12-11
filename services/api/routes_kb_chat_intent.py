"""``POST /kb/chat/confirm`` — Portal Tím's "Đồng ý" on a run confirm card (R-1).

Spec ``docs/specs/tax-reconciliation-onboarding.html`` T-1. Portal turns that the
Intent Gateway routes to ``workflow:<id>`` park a confirmation bound to
``plan_hash`` (``_intent_chat.portal_turn`` → ``surface_cowork.park_confirmation``).
This route consumes it — through the EXACT door Cowork's ``POST /chat`` confirm
uses (``routes_chat_gateway._prepare_confirm`` → ``chat_confirm`` →
``_chat_dispatch.start_confirmed_plan``), so there is one consume rule, one run rule
(``dispatch.may_start_plan`` → ``membership_access.may_trigger``, spec
kb-chat-intent-access R-9) and one executor, not a Portal copy of them.

Only the RESPONSE differs: Portal is a JSON client (the run then lives on
``/runs/:id``), so this returns the started run and its first ``run_status`` card
instead of relaying the run over an AI-SDK stream.

A person the run rule refuses (no ``runs.trigger`` and no explicit roster row of the
workflow's worker) gets a ``held`` card naming the roles to ask an administrator for, not
a raw 403 (spec access-request-chat-self-service R-15); nothing is consumed and no run
starts.

``follow: true`` (spec access-request-chat-self-service R-8/R-12): the answer is the KB
SSE stream of ``_kb_chat_follow.follow_stream`` instead — the run relayed in the chat
until it parks / ends / the relay window closes, then ONE message written into the
conversation (``conversation_id``, or a new one). ``POST /kb/chat/recheck`` is the
``recheck:<run_id>`` chip's door: the same request started again, streamed the same way.

No ``/api/`` prefix on the decorator (ingress strips it — rules §5.6).
"""
from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field

from ._chat_dispatch import await_tool_reply, remember_run, start_confirmed_plan
from ._kb_chat_follow import answer_stream, follow_stream, prepare_recheck
from ._intent_chat import ROUTE_PERMISSION
from ._kb_response import KbJSONResponse
from .auth import Principal, bearer, require_permission, tenant_of
from .rate_limit_redis import quota_guard
from .errors import AppException
from .routes_chat_gateway import (
    MAX_ID_CHARS, MAX_IDEMPOTENCY_CHARS, RUN_DENIED_REASON, ConfirmMessage, _prepare_confirm,
    _problem,
)

router = APIRouter(tags=["kb-chat"], default_response_class=KbJSONResponse)

#: Portal path of a run's result page.
RUN_PATH = "/runs/{run_id}"
#: The permission a confirmed run needs — the key ``POST /runs`` and Cowork use.
RUN_PERMISSION = "runs.trigger"


def run_role_hint() -> str:
    """R-15: the friendly refusal, naming the roles that grant ``runs.trigger`` NOW.

    Read from the live RBAC matrix (DB override → code default), so the hint follows
    an admin's change; the platform-admin floor is left out — it is not a role a
    person asks for to run their own work.
    """
    from services.runtime.rbac_permissions_store import get_roles

    from .permissions import ADMIN_FLOOR_ROLE

    roles = [r for r in get_roles(RUN_PERMISSION) if r != ADMIN_FLOOR_ROLE]
    named = ", ".join(f"«{r}»" for r in roles)
    return ("Anh chị chưa có quyền khởi chạy việc này. Anh chị cần nhờ quản trị hệ thống "
            f"gán vai {named} rồi bấm Đồng ý lại giúp em nhé.")


class KbConfirmBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: ``confirm.turn_id`` of the card being answered.
    turn_id: str = Field(min_length=1, max_length=MAX_ID_CHARS)
    #: ``confirm.plan_hash`` exactly as the card carried it.
    plan_hash: str = Field(min_length=8, max_length=96)
    decision: Literal["approve", "cancel"]
    #: R-8/R-12: answer with the follow stream (SSE) instead of one JSON object.
    follow: bool = False
    #: The Portal conversation the card is in (owned by the caller, else 404); none ⇒
    #: the follow opens one, named after the card, and ``done`` says which.
    conversation_id: str | None = Field(default=None, max_length=64)


class KbRecheckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: ``recheck:<run_id>`` — the chip id a degraded run's message offered (R-8).
    chip_id: str = Field(min_length=1, max_length=128)
    conversation_id: str | None = Field(default=None, max_length=64)


def _held_hint(exc: AppException) -> str | None:
    """The held card's copy for a confirm-door refusal, or ``None`` (re-raise it): the run
    rule (R-9) → R-15's roles hint; a tool whose server no longer admits the caller
    (R-11, re-judged at confirm — #3038) → that refusal's own copy, never the run hint."""
    from ._chat_dispatch import TOOL_REFUSED_REASON

    reason = exc.extensions.get("reason")
    if reason == RUN_DENIED_REASON:
        return run_role_hint()
    return exc.safe_detail if reason == TOOL_REFUSED_REASON else None


def _sse(stream) -> StreamingResponse:
    return StreamingResponse(stream, media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


def _idempotency_key(raw: str | None) -> str:
    key = (raw or "").strip()
    if not key or len(key) > MAX_IDEMPOTENCY_CHARS:
        raise _problem("VALIDATION_ERROR", "Thiếu khoá chống trùng (Idempotency-Key).",
                       reason="idempotency_key_required")
    return key


async def _own_conversation(p: Principal, tenant_id: str, conversation_id: str | None) -> None:
    """404 before anything runs when the conversation is not the caller's (R-09)."""
    if not conversation_id:
        return
    from ._kb_chat_contract import own_conversation
    from ._kb_db import kb_connection

    def _check() -> None:
        with kb_connection() as conn:
            own_conversation(conn, tenant_id, conversation_id, p)

    await asyncio.to_thread(_check)


async def _started(p: Principal, tenant_id: str, prepared: dict, creds: Any) -> dict:
    """Start the consumed plan (or take the replayed run) on the canonical door."""
    from .routes_runs import _get_store

    if prepared.get("replayed_run_id"):
        return {**prepared, "run_id": str(prepared["replayed_run_id"]),
                "store": _get_store(), "tenant_id": tenant_id}
    prepared.update(await start_confirmed_plan(
        p, tenant_id, prepared, principal_token=(creds.credentials if creds else None)))
    await asyncio.to_thread(remember_run, prepared)
    return prepared


@router.post("/kb/chat/confirm")
async def kb_chat_confirm(
    body: KbConfirmBody,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    p: Principal = Depends(require_permission(ROUTE_PERMISSION)),
    _q: Principal = Depends(quota_guard),
) -> Any:
    """Approve / cancel a parked run plan. Errors are ``problem+json`` (404/409/403/503).

    Returns ``{ok, data: {cancelled, run_id, workflow_id, run_path, card, reply}}`` where
    ``card`` is a validated ``run_status`` card (``null`` on cancel), or a ``held`` card
    with ``run_id: null`` when the caller lacks ``runs.trigger`` (R-15). A retry with
    the same ``Idempotency-Key`` answers with the run the first attempt started.
    """
    from services.runtime.ai import chat_cards as cards

    tenant_id = tenant_of(p)
    key = _idempotency_key(idempotency_key)
    if body.follow:
        await _own_conversation(p, tenant_id, body.conversation_id)
    message = ConfirmMessage(kind="confirm", of_turn=body.turn_id,
                             plan_hash=body.plan_hash, decision=body.decision)
    try:  # the run rule is checked inside, BEFORE the confirmation is consumed
        prepared = dict(await asyncio.to_thread(_prepare_confirm, p, tenant_id, message, key))
    except AppException as exc:
        hint = _held_hint(exc)  # R-15: guidance, not a raw 403
        if hint is None:
            raise
        if body.follow:
            return _sse(answer_stream(hint, turn_id=body.turn_id,
                                      conversation_id=body.conversation_id,
                                      cards=[cards.held("policy_denied", hint)]))
        return {"ok": True, "data": {"cancelled": False, "run_id": None,
                                     "workflow_id": None, "run_path": None,
                                     "card": cards.held("policy_denied", hint),
                                     "reply": hint}}
    if prepared.get("cancelled") and body.follow:
        return _sse(answer_stream("Dạ, em bỏ qua việc này. Anh chị cần gì cứ nhắn em.",
                                  turn_id=body.turn_id, conversation_id=body.conversation_id))
    if prepared.get("cancelled"):
        return {"ok": True, "data": {"cancelled": True, "run_id": None,
                                     "workflow_id": None, "run_path": None,
                                     "card": None}}
    if body.follow:
        prepared = await _started(p, tenant_id, prepared, creds)
        return _sse(follow_stream(prepared, principal=p, tenant_id=tenant_id,
                                  turn_id=body.turn_id, conversation_id=body.conversation_id))
    if prepared.get("replayed_run_id"):
        run_id = str(prepared["replayed_run_id"])
    else:
        prepared.update(await start_confirmed_plan(
            p, tenant_id, prepared,
            principal_token=(creds.credentials if creds else None)))
        await asyncio.to_thread(remember_run, prepared)
        run_id = str(prepared["run_id"])
    workflow_id = str(prepared["workflow_id"])
    card = cards.run_status(run_id=run_id, workflow_id=workflow_id, phase="pending",
                            steps_total=int(prepared.get("steps_total") or 0))
    # R-7: a tool plan answers with the system's result when it finishes promptly.
    reply = await await_tool_reply({**prepared, "run_id": run_id, "tenant_id": tenant_id})
    return {"ok": True, "data": {"cancelled": False, "run_id": run_id,
                                 "workflow_id": workflow_id,
                                 "run_path": RUN_PATH.format(run_id=run_id),
                                 "card": card, "reply": reply}}


@router.post("/kb/chat/recheck")
async def kb_chat_recheck(
    body: KbRecheckBody,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    p: Principal = Depends(require_permission(ROUTE_PERMISSION)),
    _q: Principal = Depends(quota_guard),
) -> StreamingResponse:
    """``recheck:<run_id>`` (R-8): run the caller's own ended run's request again — same
    workflow, same inputs, same person — and follow it like ``follow: true``.

    Refused BEFORE the stream: a chip that is not ``recheck:<run_id>`` (422), a run that
    is not the caller's (404), one still running / awaiting approval (409), a request
    that no longer matches its hash (409). The same ``Idempotency-Key`` replays the run
    the first click started.
    """
    from services.runtime.ai import chat_cards as cards
    from services.runtime.ai.chat_run_followup import recheck_run_of

    tenant_id = tenant_of(p)
    key = _idempotency_key(idempotency_key)
    source = recheck_run_of(body.chip_id)
    if source is None:
        raise _problem("VALIDATION_ERROR", "Nút kiểm lại không hợp lệ.",
                       reason="recheck_chip_invalid")
    await _own_conversation(p, tenant_id, body.conversation_id)
    try:  # the run rule (R-9) via the same confirm door, as on Đồng ý
        prepared = dict(await asyncio.to_thread(prepare_recheck, p, tenant_id, source, key))
    except AppException as exc:
        hint = _held_hint(exc)  # R-15
        if hint is None:
            raise
        return _sse(answer_stream(hint, turn_id=body.chip_id,
                                  conversation_id=body.conversation_id,
                                  cards=[cards.held("policy_denied", hint)]))
    prepared = await _started(p, tenant_id, prepared, creds)
    return _sse(follow_stream(prepared, principal=p, tenant_id=tenant_id,
                              turn_id=str(prepared["turn_id"]),
                              conversation_id=body.conversation_id))


__all__ = ["KbConfirmBody", "KbRecheckBody", "RUN_PERMISSION", "router", "run_role_hint"]
