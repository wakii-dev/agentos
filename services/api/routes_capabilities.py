"""``/capabilities/*`` — the Capability Registry read + capability-card review (T-4, T-4b).

Spec capability-registry-orchestrator R-1/R-5. Thin router: auth gate → runtime call →
HTTP status. The projection lives in ``runtime/capabilities/registry``, the card
lifecycle in ``runtime/capabilities/cards``.

**Path note (autonomous decision, recorded in the R1 handoff):** the spec names
``GET /capabilities``, but that exact path is already the carried GLOBAL capability
catalog (``routes_workers.list_capabilities_catalog``, pinned by
``test_sot_closeout_a1`` / ``test_endpoint_auth``). Registering it twice would make one
of them silently unreachable, so the registry is ``GET /capabilities/registry`` and the
card review surface sits beside it under ``/capabilities/cards``.

Gates (deny-by-default): the registry read is ``intent.route`` — "what may I ask a
digital worker for" is exactly the set the router may route this caller to, and the
items are filtered by ``intent.context.allowed_labels`` on top. Card review is
``capabilities.admin`` (admin floor; pilot reviewer = B's account). No ``/api`` prefix
(rules §5.6). List endpoints use the cursor envelope (api-contract §3).
"""
from __future__ import annotations

import base64
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_capabilities")

router = APIRouter(tags=["capabilities"])

READ_PERMISSION = "intent.route"
REVIEW_PERMISSION = "capabilities.admin"
DEFAULT_LIMIT, MAX_LIMIT = 50, 200
_CARD_HTTP = {"card_not_found": 404, "card_retired": 409, "card_stale": 409,
              "card_name_required": 422, "suggestion_not_found": 404,
              "label_not_published": 409}


def _connection():
    from ._kb_db import kb_connection
    return kb_connection


def _registry():
    from ..runtime.capabilities import registry
    return registry


def _cards():
    from ..runtime.capabilities import cards
    return cards


def _encode(payload: list) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()


def _decode(cursor: str | None) -> list | None:
    if not cursor:
        return None
    try:
        value = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(422, "invalid cursor") from exc
    if not isinstance(value, list) or len(value) != 2:
        raise HTTPException(422, "invalid cursor")
    return value


def _actor(p: Principal) -> str:
    """The subject recorded on cards + audit rows (same as ``skill_actor``)."""
    return p.username


def _review():
    from ..runtime.capabilities import review
    return review


def _card_out(row: dict) -> dict[str, Any]:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in row.items()}


class GenerateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_ids: list[str] | None = Field(default=None, max_length=500)
    system: bool = False


class RetireBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="rejected", min_length=1, max_length=200)


_Text = Field(default=None, max_length=500)


class NotThis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hint: str = Field(min_length=1, max_length=500)
    see: str | None = Field(default=None, max_length=256)


class CardLangEdit(BaseModel):
    """The reviewer-editable half of a card body (slots/source come from the version)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = _Text
    purpose: str | None = _Text
    keys: list[str] | None = Field(default=None, max_length=20)
    examples: list[str] | None = Field(default=None, max_length=3)
    not_this: list[NotThis] | None = Field(default=None, max_length=2)


class CardRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vi: CardLangEdit | None = None
    en: CardLangEdit | None = None


class RejectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=200)


@router.get("/capabilities/registry")
def list_registry(
    kind: list[str] | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    p: Principal = Depends(require_permission(READ_PERMISSION)),
) -> dict:
    """Registry items the caller may be routed to, in the caller's tenant only."""
    tenant = tenant_of(p)
    registry = _registry()
    with _connection()() as conn:
        try:
            items = registry.list_capabilities(conn, p, tenant_id=tenant, kinds=kind)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    items.sort(key=lambda i: (i["kind"], i["id"]))
    after = _decode(cursor)
    if after is not None:
        items = [i for i in items if (i["kind"], i["id"]) > (str(after[0]), str(after[1]))]
    page, more = items[:limit], len(items) > limit
    return {"items": page, "has_more": more,
            "next_cursor": _encode([page[-1]["kind"], page[-1]["id"]]) if more else None}


@router.get("/capabilities/cards")
def list_cards(
    status: str | None = Query(default=None, pattern="^(draft|approved|retired)$"),
    label: str | None = Query(default=None, max_length=256),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    p: Principal = Depends(require_permission(REVIEW_PERMISSION)),
) -> dict:
    """The review queue / history of capability cards (tenant-scoped)."""
    tenant = tenant_of(p)
    after = _decode(cursor)
    try:
        keyset = (str(after[0]), int(after[1])) if after is not None else None
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, "invalid cursor") from exc
    with _connection()() as conn:
        rows = _cards().list_cards(conn, tenant_id=tenant, status=status, label=label,
                                   after=keyset, limit=limit + 1)
    page, more = rows[:limit], len(rows) > limit
    return {"items": [_card_out(r) for r in page], "has_more": more,
            "next_cursor": _encode([page[-1]["label"], page[-1]["card_version"]])
            if more else None}


@router.post("/capabilities/cards/generate")
def generate_cards(body: GenerateBody,
                   p: Principal = Depends(require_permission(REVIEW_PERMISSION))) -> dict:
    """Draft cards for published workflows (all, or ``workflow_ids``) + system cards."""
    tenant, cards = tenant_of(p), _cards()
    with _connection()() as conn:
        result = {"workflows": cards.generate_workflow_cards(
            conn, tenant_id=tenant, actor=_actor(p), workflow_ids=body.workflow_ids)}
        if body.system:
            result["system"] = cards.ensure_system_cards(conn, tenant_id=tenant,
                                                         actor=_actor(p))
    return result


def _card_call(fn_name: str, p: Principal, card_id: str, **kwargs: Any) -> dict:
    tenant, cards = tenant_of(p), _cards()
    with _connection()() as conn:
        try:
            return getattr(cards, fn_name)(conn, tenant_id=tenant, card_id=card_id,
                                           actor=_actor(p), **kwargs)
        except cards.CardError as exc:
            raise HTTPException(_CARD_HTTP.get(exc.code, 409), str(exc)) from exc


@router.post("/capabilities/cards/{card_id}/approve")
def approve_card(card_id: str,
                 p: Principal = Depends(require_permission(REVIEW_PERMISSION))) -> dict:
    """Approve a draft (re-approving an approved card re-syncs its intent index)."""
    return _card_call("approve", p, card_id)


@router.post("/capabilities/cards/{card_id}/retire")
def retire_card(card_id: str, body: RetireBody,
                p: Principal = Depends(require_permission(REVIEW_PERMISSION))) -> dict:
    """Reject a draft or withdraw an approved card (its examples leave the index)."""
    return _card_call("retire", p, card_id, reason=body.reason)


def _review_call(fn_name: str, p: Principal, **kwargs: Any) -> dict:
    tenant, review = tenant_of(p), _review()
    with _connection()() as conn:
        try:
            return getattr(review, fn_name)(conn, tenant_id=tenant, actor=_actor(p), **kwargs)
        except (review.ReviewError, _cards().CardError) as exc:
            raise HTTPException(_CARD_HTTP.get(exc.code, 409), str(exc)) from exc


@router.put("/capabilities/cards/{card_id}")
def revise_card(card_id: str, body: CardRevision,
                p: Principal = Depends(require_permission(REVIEW_PERMISSION))) -> dict:
    """Store the reviewer's vi/en edit as the label's next DRAFT (approve separately)."""
    return _review_call("revise_card", p, card_id=card_id,
                        vi=body.vi.model_dump(exclude_unset=True) if body.vi else None,
                        en=body.en.model_dump(exclude_unset=True) if body.en else None)


@router.get("/capabilities/curation")
def curation_queue(
    cursor: str | None = Query(default=None, max_length=32, pattern="^[0-9]+$"),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    p: Principal = Depends(require_permission(REVIEW_PERMISSION)),
) -> dict:
    """Confirmed turns suggested as tenant-wide examples (R-3), newest first."""
    tenant = tenant_of(p)
    with _connection()() as conn:
        rows = _review().curation_queue(conn, tenant_id=tenant,
                                        before_id=int(cursor) if cursor else None,
                                        limit=limit + 1)
    page, more = rows[:limit], len(rows) > limit
    return {"items": [_card_out(r) for r in page], "has_more": more,
            "next_cursor": str(page[-1]["event_id"]) if more else None}


@router.post("/capabilities/curation/{event_id}/approve")
def approve_suggestion(event_id: int,
                       p: Principal = Depends(require_permission(REVIEW_PERMISSION))) -> dict:
    """Write the suggestion as a tenant-wide ``origin='curated'`` example (audited)."""
    return _review_call("approve_suggestion", p, event_id=event_id)


@router.post("/capabilities/curation/{event_id}/reject")
def reject_suggestion(event_id: int, body: RejectBody,
                      p: Principal = Depends(require_permission(REVIEW_PERMISSION))) -> dict:
    """Keep the suggestion out of the corpus and the queue (audited, with reason)."""
    return _review_call("reject_suggestion", p, event_id=event_id, reason=body.reason)


@router.get("/capabilities/coverage")
def coverage(p: Principal = Depends(require_permission(REVIEW_PERMISSION))) -> dict:
    """R-1/R-2 health: published workflows with no examples / no approved current card.
    Also refreshes the ``agentos_intent_examples_missing`` gauge for the tenant."""
    from ..runtime.intent.backfill import missing_examples

    tenant = tenant_of(p)
    with _connection()() as conn:
        return {"tenant_id": tenant,
                "missing_examples": missing_examples(conn, tenant_id=tenant),
                "uncovered_cards": _cards().uncovered_workflows(conn, tenant_id=tenant)}


__all__ = ["READ_PERMISSION", "REVIEW_PERMISSION", "router"]
