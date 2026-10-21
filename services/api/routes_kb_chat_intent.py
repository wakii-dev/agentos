"""``POST /kb/chat/confirm`` — Portal Tím's "Đồng ý" on a run confirm card (R-1).

Spec ``docs/specs/tax-reconciliation-onboarding.html`` T-1. Portal turns that the
Intent Gateway routes to ``workflow:<id>`` park a confirmation bound to
``plan_hash`` (``_intent_chat.portal_turn`` → ``surface_cowork.park_confirmation``).
This route consumes it — through the EXACT door Cowork's ``POST /chat`` confirm
uses (``routes_chat_gateway._prepare_confirm`` → ``chat_confirm`` →
``_chat_dispatch.start_confirmed_plan``), so there is one consume rule, one
``runs.trigger`` check and one executor, not a Portal copy of them.

Only the RESPONSE differs: Portal is a JSON client (the run then lives on
``/runs/:id``), so this returns the started run and its first ``run_status`` card
instead of relaying the run over an AI-SDK stream.

No ``/api/`` prefix on the decorator (ingress strips it — rules §5.6).
"""
from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field

from ._chat_dispatch import await_tool_reply, remember_run, start_confirmed_plan
from ._intent_chat import ROUTE_PERMISSION
from ._kb_response import KbJSONResponse
from .auth import Principal, bearer, require_permission, tenant_of
from .rate_limit_redis import quota_guard
from .routes_chat_gateway import (
    MAX_ID_CHARS, MAX_IDEMPOTENCY_CHARS, ConfirmMessage, _prepare_confirm, _problem,
)

router = APIRouter(tags=["kb-chat"], default_response_class=KbJSONResponse)

#: Portal path of a run's result page.
RUN_PATH = "/runs/{run_id}"


class KbConfirmBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: ``confirm.turn_id`` of the card being answered.
    turn_id: str = Field(min_length=1, max_length=MAX_ID_CHARS)
    #: ``confirm.plan_hash`` exactly as the card carried it.
    plan_hash: str = Field(min_length=8, max_length=96)
    decision: Literal["approve", "cancel"]


@router.post("/kb/chat/confirm")
async def kb_chat_confirm(
    body: KbConfirmBody,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    p: Principal = Depends(require_permission(ROUTE_PERMISSION)),
    _q: Principal = Depends(quota_guard),
) -> dict:
    """Approve / cancel a parked run plan. Errors are ``problem+json`` (404/409/403/503).

    Returns ``{ok, data: {cancelled, run_id, workflow_id, run_path, card}}`` where
    ``card`` is a validated ``run_status`` card (``null`` on cancel). A retry with
    the same ``Idempotency-Key`` answers with the run the first attempt started.
    """
    from services.runtime.ai import chat_cards as cards

    tenant_id = tenant_of(p)
    key = (idempotency_key or "").strip()
    if not key or len(key) > MAX_IDEMPOTENCY_CHARS:
        raise _problem("VALIDATION_ERROR", "Thiếu khoá chống trùng (Idempotency-Key).",
                       reason="idempotency_key_required")
    message = ConfirmMessage(kind="confirm", of_turn=body.turn_id,
                             plan_hash=body.plan_hash, decision=body.decision)
    prepared = dict(await asyncio.to_thread(_prepare_confirm, p, tenant_id, message, key))
    if prepared.get("cancelled"):
        return {"ok": True, "data": {"cancelled": True, "run_id": None,
                                     "workflow_id": None, "run_path": None,
                                     "card": None}}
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


__all__ = ["KbConfirmBody", "router"]
