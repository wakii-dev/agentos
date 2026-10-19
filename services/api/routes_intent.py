"""HTTP surface of the Intent Gateway (T-15).

    POST /intent/route    → one turn in, a JobPlan or a question out
    POST /intent/confirm  → the user's verdict on a routed turn (S7 learning)

Paths are NOT in ``contracts/openapi/agentos-core.yaml`` yet — the contract file
belongs to the integration stage, so the exact schemas to add are written out in
the handoff (INTEGRATION REQUEST IR-3/IR-4). The response shape here is
``GatewayOutcome.to_dict()``, which is the contract the eval and the FE both
read, so adding it to the YAML is a transcription, not a redesign.

No ``/api/`` prefix on the decorator: the ingress rewrites ``/api(/|$)(.*)`` →
``/$2`` (rules.md §5.6), so a prefixed route would register at a path nothing
can reach.

Auth: both routes are gated with ``require_permission("kb.read")`` as an INTERIM
key — it is already "every authenticated employee may ask a question", which is
exactly this surface's audience. Dedicated ``intent.route`` / ``intent.confirm``
rows are IR-2 (``permissions.py`` is owned by the integration stage); swapping
the key is a one-line change in this file once they exist.

The router stays THIN: auth → gateway → HTTP. Every decision lives in
``services/runtime/intent/``.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_intent")

router = APIRouter(tags=["intent"])

#: Interim permission key — see the module docstring (IR-2).
_PERMISSION = "kb.read"

#: Upper bound on a routed turn. The embedding model truncates far earlier; this
#: only stops a multi-megabyte body from reaching the guard model at all.
MAX_TEXT_CHARS = 4000


def _gateway():
    from ..runtime.intent import gateway as _g
    return _g


def _connection():
    from ._kb_db import kb_connection
    return kb_connection


class RouteBody(BaseModel):
    """One conversational turn."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    surface: str
    turn_id: str | None = None
    #: set when the user answered a clarify question — pins the label and skips
    #: kNN/T1 entirely (the answer IS the decision).
    chosen_label: str | None = None
    #: values the surface already collected (Cowork's input picker, a form)
    inputs: dict | None = None


class ConfirmBody(BaseModel):
    """The user's verdict on a turn the gateway routed."""

    model_config = ConfigDict(extra="forbid")

    turn_id: str
    #: ``None`` ⇒ "the route was right"; a different label ⇒ a correction.
    chosen_label: str | None = None


@router.post("/intent/route")
def route_turn(body: RouteBody,
               p: Principal = Depends(require_permission(_PERMISSION))) -> dict:
    """Route one turn. Returns a plan, a clarify question, or a block."""
    gateway = _gateway()
    tenant = tenant_of(p)
    if body.surface not in gateway.INTENT_SURFACES:
        raise HTTPException(
            422, f"unknown surface {body.surface!r}; expected one of "
                 f"{list(gateway.INTENT_SURFACES)}")
    with _connection()() as conn:
        try:
            outcome = gateway.gateway_turn(
                conn, principal=p, surface=body.surface, text=body.text,
                tenant_id=tenant, turn_id=body.turn_id,
                chosen_label=body.chosen_label, inputs=body.inputs)
        except gateway.SurfaceError as exc:
            raise HTTPException(422, str(exc)) from exc
    return outcome.to_dict()


@router.post("/intent/confirm")
def confirm_turn(body: ConfirmBody,
                 p: Principal = Depends(require_permission(_PERMISSION))) -> dict:
    """Record the verdict, and learn from it OWNER-SCOPED (never tenant-wide).

    A confirmation only ever helps the person who gave it (SDD 3.6 / B-P1-30):
    promoting an example to tenant-wide needs N distinct confirmations and a
    golden re-run, which is a periodic job (IR-10), not a request handler.
    """
    from ..runtime.intent import config as intent_config
    from ..runtime.intent import events, router as intent_router

    tenant = tenant_of(p)
    settings = intent_config.load(tenant)
    with _connection()() as conn:
        result = events.confirm(
            conn, tenant_id=tenant, turn_id=body.turn_id,
            confirmed_by=p.username, chosen_label=body.chosen_label,
            learn=settings.learn_from_confirmed, embed=intent_router.embed)
    if not result.get("updated"):
        raise HTTPException(404, "không tìm thấy lượt hội thoại này")
    return {"turn_id": body.turn_id, "label": result.get("label"),
            "learned_example_id": result.get("learned"),
            "owner_scoped": True}


__all__ = ["MAX_TEXT_CHARS", "ConfirmBody", "RouteBody", "router"]
