"""Conflict re-evaluation after a gate-rules change (spec kb-learning-loop R-4, T-4).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6); every route is
``kb.admin`` (OQ-1: the tenant's KB admin approves) and the tenant comes from the token.

=================================================  ========  ==============================
``GET  /kb/conflicts/reconcile``                    kb.admin  latest dry-run report (or null)
``POST /kb/conflicts/reconcile/plan``               kb.admin  run a new dry-run now
``POST /kb/conflicts/reconcile/{plan_id}/apply``    kb.admin  apply that plan (HITL, idempotent)
=================================================  ========  ==============================

The logic is :mod:`services.runtime.knowledge.fact_conflict_reconcile`; the daily KB job
plans by itself when the rules version changed. Errors: 404 ``RECONCILE_PLAN_NOT_FOUND``,
409 ``RECONCILE_PLAN_STALE`` (not the latest plan, or the rules changed — plan again).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from . import _kb_db as kbdb
from ._kb_faq_http import READ
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

router = APIRouter(tags=["kb-faq"], default_response_class=KbJSONResponse)


def _not_found(plan_id: int) -> HTTPException:
    return HTTPException(404, {"error": "RECONCILE_PLAN_NOT_FOUND", "plan_id": plan_id})


@router.get("/kb/conflicts/reconcile")
async def latest_reconcile_plan(p: Principal = Depends(require_permission(READ))) -> dict:
    """The latest dry-run report for the caller's tenant (``plan: null`` when none yet)."""
    from services.runtime.knowledge import fact_conflict_reconcile as rec

    with kbdb.kb_connection() as conn:
        return {"plan": rec.latest_plan(conn, tenant_of(p)),
                "current_rules_version": rec.rules_version()}


@router.post("/kb/conflicts/reconcile/plan")
async def create_reconcile_plan(p: Principal = Depends(require_permission(READ))) -> dict:
    """Re-classify every open fact conflict with the gate's predicate; writes nothing but
    the stored report."""
    from services.runtime.knowledge import fact_conflict_reconcile as rec

    with kbdb.kb_connection() as conn:
        return {"plan": rec.plan(conn, tenant_of(p), actor=p.username)}


@router.post("/kb/conflicts/reconcile/{plan_id}/apply")
async def apply_reconcile_plan(
    plan_id: int, p: Principal = Depends(require_permission(READ)),
) -> dict:
    """Close the plan's fake conflicts + restore their facts (journalled as the caller)."""
    from services.runtime.knowledge import fact_conflict_reconcile as rec

    with kbdb.kb_connection() as conn:
        try:
            result = rec.apply(conn, tenant_of(p), plan_id, actor=p.username)
        except rec.PlanNotFound:
            raise _not_found(plan_id) from None
        except rec.PlanStale:
            raise HTTPException(409, {"error": "RECONCILE_PLAN_STALE",
                                      "plan_id": plan_id}) from None
    return {"result": result}


__all__ = ["router"]
