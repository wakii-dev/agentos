"""Policies — /policies, /policies/decisions[/{id}] routes.

Extracted from app.py (P7a, mechanical behavior-preserving move).

config-sot P4 (§3D): the policy-read role tuple moved into the DB-overridable RBAC
matrix as ``policy.read`` (default = tax_lead + approver + auditor + admin). Code
default lives in ``permissions.PERMISSIONS``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from .auth import Principal, require_permission
from .repos import policy_decisions as policy_decisions_repo

router = APIRouter(tags=["policies"])


def _get_store():
    from .app import get_store
    return get_store()


@router.get("/policies")
async def list_policies(_p: Principal = Depends(require_permission("policy.read"))) -> list[dict]:
    from ..runtime.policy_dsl import default_registry as _default_registry
    return _default_registry().list_raw()


@router.get("/policies/decisions")
async def list_policy_decisions(
    effect: str | None = Query(None), policy_name: str | None = Query(None),
    invocation_id: str | None = Query(None), since: str | None = Query(None),
    until: str | None = Query(None), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
    _p: Principal = Depends(require_permission("policy.read"))) -> dict:
    # Phase-1: tenant-scope the audit read (closes the P1 cross-tenant leak).
    # Non-admin → only their tenant's decisions; admin → all. Tenant comes ONLY
    # from the verified identity (fail-closed via tenant_of).
    from .auth import tenant_of
    _tid = None if _p.is_admin else tenant_of(_p)
    try:
        return policy_decisions_repo.list_decisions(_get_store(), effect=effect, policy_name=policy_name,
            invocation_id=invocation_id, since=since, until=until, tenant_id=_tid,
            page=page, page_size=page_size)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/policies/decisions/{decision_id}")
async def get_policy_decision(decision_id: str, _p: Principal = Depends(require_permission("policy.read"))) -> dict:
    # Phase-1: tenant-scope (non-admin sees only their tenant's decision; a
    # cross-tenant / unresolvable decision returns 404 — no existence leak).
    from .auth import tenant_of
    _tid = None if _p.is_admin else tenant_of(_p)
    row = policy_decisions_repo.get_decision(_get_store(), decision_id, tenant_id=_tid)
    if row is None:
        raise HTTPException(404, "policy decision not found")
    return row
