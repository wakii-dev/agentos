"""Approvals — /approvals, /approvals/{id}/decide routes.

Extracted from app.py (P7a, mechanical behavior-preserving move). The shared
signal-delivery helpers (``_deliver_approval_signal`` / ``_signal_workflow_approve``)
and the background reconciler stay in app.py — they are referenced by the lifespan
reconciler and pinned by app-level tests — and are lazy-imported here at call time
(avoids the app↔router import cycle). The SSE ``/approvals/stream`` endpoint lives
in routes_streams.py.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission, tenant_of

router = APIRouter(tags=["approvals"])


def _get_store():
    from .app import get_store
    return get_store()


@router.get("/approvals")
async def list_approvals(status: str | None = None, p: Principal = Depends(current_principal)) -> list[dict]:
    # Hard tenant isolation (same defect class as /inbox): a non-admin sees ONLY
    # their tenant's approvals (+ legacy NULL/'' rows); admin sees all. Tenant
    # comes ONLY from the verified identity (fail-closed via tenant_of).
    tenant = None if p.is_admin else tenant_of(p)
    return _get_store().list_approvals(status=status, tenant_id=tenant)


class ApprovalDecision(BaseModel):
    status: str
    comment: str | None = None
    reason_category: str | None = None
    reason_note: str | None = None


@router.post("/approvals/{approval_id}/decide")
async def decide(approval_id: str, body: ApprovalDecision,
    p: Principal = Depends(require_permission("approvals.decide"))) -> dict:
    from .app import _deliver_approval_signal
    store = _get_store()
    appr = store.get_approval(approval_id)
    if not appr:
        raise HTTPException(404, "approval not found")
    # Hard tenant gate (same defect class as the /inbox + /approvals reads, but a
    # MUTATION — a tenant-B approver guessing a tenant-A approval_id could approve/
    # reject it and signal that run's workflow). Gate on the approval's OWNING run
    # (server-authoritative chain). Admin bypass; legacy chain-less run allowed;
    # 404 unknown run; 403 cross-tenant. Reuses the run-scoped gate.
    from .routes_runs_views import _assert_run_tenant
    from .routes_runs import _get_store as _runs_get_store
    if appr.get("run_id"):  # always set by create_approval; legacy run-less rows
        _assert_run_tenant(_runs_get_store(), appr["run_id"], p)  # cannot be isolated
    combined_comment = body.comment
    if body.reason_category or body.reason_note:
        prefix = f"[{body.reason_category}] " if body.reason_category else ""
        combined_comment = f"{prefix}{body.reason_note or body.comment or ''}".strip() or None

    # MR-F / P1-7 (no-wedge). The DB decision and the durable Temporal signal are
    # TWO writes that can split: a prior decide can have already transitioned the
    # row terminal (the DB is the single source of terminal truth) while the
    # follow-up ``approve`` signal failed TRANSIENTLY (a Temporal blip) — leaving
    # the run wedged AWAITING a signal it will never get. The OLD code hard-409'd
    # any non-pending row, so the operator could never RE-DELIVER the signal to
    # unblock the run. Now: if the row is ALREADY terminal, treat this decide as an
    # idempotent SIGNAL RE-DELIVERY — re-send the ``approve`` signal (the workflow
    # confirms terminal with the store before resuming, so a duplicate signal is a
    # safe no-op) and return success, instead of wedging the operator with a 409.
    already_terminal = appr.get("status") in ("approved", "rejected")
    if already_terminal:
        return await _deliver_approval_signal(
            approval_id, appr, appr.get("status"), p.username, combined_comment,
            body.reason_category, body.reason_note)

    result = store.decide_approval(approval_id, body.status, decided_by=p.username, comment=combined_comment)
    if result is None:
        raise HTTPException(404, "approval not found")
    # Quorum gate (governance-policy enforcement): decide_approval is the SINGLE
    # source of terminal truth. ``result["terminal"]`` is the SIGNAL-GATING flag —
    # True ONLY when THIS decision transitioned the row terminal (quorum reached or
    # first reject), so the run is signalled/resumed EXACTLY once. A partial approve
    # (k < N) OR a re-decide of an already-settled row returns terminal=False and
    # MUST NOT signal (no premature resume, no double-resume). The already-terminal
    # re-delivery above handles the wedge case; the store's no-op-on-settled is the
    # race-safe backstop (two concurrent terminal-causing requests).
    terminal = bool(result.get("terminal"))
    if not terminal:
        return {
            "approval_id": approval_id,
            "status": "pending",
            "approvals": result.get("approvals", 0),
            "required": result.get("required", 1),
            "escalated": bool(result.get("escalated")),
        }
    return await _deliver_approval_signal(
        approval_id, appr, result.get("status"), p.username, combined_comment,
        body.reason_category, body.reason_note, result=result)
