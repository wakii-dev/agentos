"""Audit + Inbox (global) — /audit, /inbox routes.

Extracted from app.py (P7a, mechanical behavior-preserving move).
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query

from .auth import Principal, require_permission, tenant_of

router = APIRouter(tags=["audit"])


def _get_store():
    from .app import get_store
    return get_store()


@router.get("/audit")
async def audit_events(
    run_id: str | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
    p: Principal = Depends(require_permission("audit.read")),
) -> dict:
    # Hard tenant isolation: a non-admin reader sees only their own tenant's events
    # (+ un-stamped global/system events); a platform admin sees all. Previously this
    # endpoint took any authenticated token and returned ALL tenants' audit payloads
    # (incl. test-run dynamic_params / export filenames) — a cross-tenant leak.
    #
    # Phase-1 pagination: replaces the old bump-`limit` full-refetch with real
    # page/page_size paging. The run_id + tenant predicates scope BOTH the COUNT
    # (``total``) and the page query. Envelope: {items, page, page_size, total}.
    tenant = None if p.is_admin else tenant_of(p)
    items, total = _get_store().list_audit(run_id=run_id, page=page, page_size=page_size,
                                     tenant_id=tenant)
    return {"items": items, "page": page, "page_size": page_size, "total": total}


@router.get("/inbox")
async def get_inbox(p: Principal = Depends(require_permission("approvals.inbox_read"))) -> list[dict]:
    # Hard tenant isolation: a non-admin reader sees ONLY their own tenant's
    # approvals (+ legacy NULL/'' rows whose run carried no chain — cannot be
    # isolated); a platform admin sees all. Previously this returned EVERY
    # tenant's approvals to any inbox-role holder (cross-tenant leak). Tenant
    # comes ONLY from the verified identity (fail-closed via tenant_of).
    store = _get_store()
    base_sql = ("SELECT approval_id, run_id, step_id, approver_role, status, "
                "payload_json, created_at, comment, assigned_sub FROM approvals")
    params: tuple = ()
    if not p.is_admin:
        base_sql += " WHERE (tenant_id = %s OR tenant_id IS NULL OR tenant_id = '')"
        params = (tenant_of(p),)
    base_sql += " ORDER BY created_at DESC"
    with store._conn() as c:
        rows = store._fetchall(c, base_sql, params)
    # R-9 (#1845) / O-4: the same visibility rule as GET /approvals — a per-ticket
    # assignee sees its own approvals; nobody else does (admin bypass in the rule).
    from ..runtime.workers.membership import visible_approvals
    rows = visible_approvals(store, p, [dict(r) for r in rows])
    items = []
    for r in rows:
        rd = dict(r)
        payload_raw = rd.get("payload_json", "{}")
        payload = json.loads(payload_raw) if isinstance(payload_raw, str) else (payload_raw or {})
        item_type = "governance_gate" if payload.get("_governance_gate") else ("review" if payload.get("_review") else "approval")
        items.append({"id": rd["approval_id"], "run_id": rd["run_id"], "type": item_type,
            "step_id": rd["step_id"], "requested_role": rd["approver_role"] or "",
            "requested_at": rd["created_at"], "summary": payload.get("summary", ""),
            "action_required": rd["status"] == "pending", "evidence_uri": payload.get("evidence_uri"),
            "ai_summary": payload.get("ai_summary"), "status": rd["status"]})
    return items
