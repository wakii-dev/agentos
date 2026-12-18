"""``GET /approvals/{approval_id}/labels`` - the names of the codes on ONE approval card
(spec approval-picker-dropdown R-7 / R-11, #3081).

Harness component: **Context**, behind **Governance** (default DENY): the caller must pass EVERY
gate a decider of THIS approval passes (``routes_approvals._decidable``) and hold
``approvals.decide`` - the same rule as the card's ``/options`` route, whose source this reads
(AS THE APPROVER). The names are looked up for the approval the approver opened, with a budget of
its own, instead of for every pending card of ``GET /approvals`` (where a card that repeats its
pickers per shop starved behind the others and was left with codes).

Answer ``{"labels": {"<input name>": {"<value>": "<name>"}}}``; an input with no verified name is
absent, a source that fails or is slow leaves the codes (always 200 once the gates pass).
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials

from .auth import Principal, bearer, require_permission

router = APIRouter(tags=["approvals"])


@router.get("/approvals/{approval_id}/labels")
async def approval_labels(approval_id: str,
                          p: Principal = Depends(require_permission("approvals.decide")),
                          creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    from ._approval_labels import card_labels
    from .routes_approvals import _decidable, _get_store

    store = _get_store()
    approval = await asyncio.to_thread(_decidable, store, approval_id, p)  # 404 / 403 / 409
    return {"labels": await card_labels(store, approval, token=getattr(creds, "credentials", None),
                                        sub=str(p.username))}


__all__ = ["approval_labels", "router"]
