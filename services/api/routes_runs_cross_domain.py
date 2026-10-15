"""Cross-domain enterprise orchestration route — POST /runs/cross-domain.

Wires the enterprise orchestrator (spec enterprise-orchestration, T-03/T-05) so
a caller can launch one objective that spans ≥2 domain packs and get back a real,
persisted run whose accountability chain (worker_invocations + contributions +
cross-domain handoff_events) is queryable via the existing
``GET /runs/:id/worker-work`` view.

Security (deny-by-default):
  * auth: every caller must hold one of the platform/finance roles below;
  * tenant: taken ONLY from the verified identity's chain claim (``tenant_of``),
    never from the request body — the hard multi-tenant isolation boundary;
  * RBAC union: the cross-domain orchestrator additionally enforces the *union*
    of per-domain roles (``enforce_cross_domain_access``); missing roles → 403.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_runs_cross_domain")

router = APIRouter(tags=["runs"])

# config-sot P4 (§3D): the initiate role tuple moved into the DB-overridable RBAC
# matrix as ``cross_domain.run`` (default = tax_lead + operator + approver + admin).
# The per-domain role union is still enforced inside the orchestrator (defence in
# depth). Code default lives in ``permissions.PERMISSIONS``.


class CrossDomainRunRequest(BaseModel):
    """v2 cross-domain workflow definition.

    ``tenant``/``chain`` is intentionally NOT a field here — tenant is sourced
    from the identity, never the request (multi-tenant isolation boundary)."""

    workflow: dict[str, Any] = Field(..., description="Parsed v2 cross-domain workflow JSON")


def _get_store():
    from .app import get_store
    return get_store()


async def _get_temporal_client():
    """The cached Temporal client (or ``None`` when unavailable) — the SAME door
    ``routes_runs`` uses, so cross-domain and single-domain pick the durable engine
    identically."""
    from .app import _get_temporal_client as _gtc
    return await _gtc()


def _enterprise_registry():
    """Return the dedicated cross-domain worker registry (seeded, idempotent).

    Uses a SEPARATE registry from the per-domain finance singleton so enterprise/
    bank kinds never pollute it (the DOMAIN_LEVEL_KINDS invariant). The registry
    is seeded with finance + enterprise + bank personas so capability→worker
    resolution succeeds for every step of a tax × bank flow."""
    from services.runtime.workers.bootstrap_enterprise import bootstrap_enterprise_registry
    return bootstrap_enterprise_registry()


def _ensure_domains() -> None:
    """Lazily register the demo domain packs for the tax × bank cross-domain flow.

    The domain registry is a process-singleton, so this is idempotent and cheap
    on warm calls. Needed so cross-domain RBAC (per-domain role union) succeeds
    for a fresh worker."""
    from services.runtime.domain_registry import registry as domain_registry

    # Domain packs in scope for the tax × bank cross-domain demo (D5). Idempotent
    # (register overwrites). owner_role mirrors the per-domain RBAC expectation.
    if not domain_registry.lookup("tax_reconciliation"):
        domain_registry.register(
            "tax_reconciliation", name="Tax Reconciliation",
            owner_role="finance.tax_lead", default_approver_role="finance.director",
            template_ids=[])
    if not domain_registry.lookup("bank_reconciliation"):
        domain_registry.register(
            "bank_reconciliation", name="Bank Reconciliation",
            owner_role="finance.bank_ops", default_approver_role="finance.director",
            template_ids=[])
    if not domain_registry.lookup("revenue_aggregation"):
        domain_registry.register(
            "revenue_aggregation", name="Revenue Aggregation",
            owner_role="finance.controller", default_approver_role="finance.director",
            template_ids=[])


@router.post("/runs/cross-domain")
async def start_cross_domain_run(
    body: CrossDomainRunRequest,
    p: Principal = Depends(require_permission("cross_domain.run")),
) -> dict:
    """Launch a cross-domain enterprise run and return its REAL persisted run id.

    D2/MR-P: when Temporal is the durable engine the route COMPILES the workflow,
    persists the compiled definition + a ``running`` run, and starts ``RunWorkflow``
    on the worker — exactly like a single-domain run (``routes_runs.start_run``). The
    run's terminal status then comes from the worker, never a route INSERT. With no
    durable engine the route falls back to the SIMULATED path (persists nothing) in
    dev and fails loud in prod (``get_require_temporal()``)."""
    from services.runtime.cross_domain.compile import CrossDomainCompileError
    from services.runtime.cross_domain.enterprise_service import (
        EnterpriseOrchestrationService,
    )
    from services.runtime.cross_domain.rbac import (
        CrossDomainTenantError,
        InsufficientRolesError,
    )

    tenant_id = tenant_of(p)

    # D1 (board P1-5): cross-domain is an L5 capability, default-OFF + fail-closed.
    # While disabled the route is dark (404) so the orchestrator can never fabricate
    # a 'succeeded' accountability chain. An admin opts a tenant in via the admin
    # flags surface (orchestration.cross_domain_enabled).
    from .config import cross_domain_enabled
    if not cross_domain_enabled(tenant_id=tenant_id):
        raise HTTPException(404, {"error": "CROSS_DOMAIN_DISABLED",
                                  "message": "cross-domain orchestration is not enabled"})

    worker_registry = _enterprise_registry()
    _ensure_domains()

    workflow = body.workflow or {}
    if not workflow.get("nodes"):
        raise HTTPException(400, {"error": "EMPTY_WORKFLOW",
                                  "message": "workflow has no nodes"})

    store = _get_store()
    service = EnterpriseOrchestrationService(store, worker_registry)

    # Choose the engine the SAME way routes_runs.start_run does: a real Temporal
    # client → REAL compile-delegate run; no client → fail loud in prod, simulated
    # dev fallback (persists nothing).
    client = await _get_temporal_client()
    mode = "real" if client is not None else "simulated"

    try:
        result = service.run(
            workflow,
            tenant_id=tenant_id,
            user_roles=set(p.roles),
            initiator=p.username,
            is_admin=p.is_admin,
            mode=mode,
        )
    except CrossDomainTenantError as exc:
        raise HTTPException(403, {"error": "CROSS_DOMAIN_TENANT_DENIED",
                                  "message": str(exc)})
    except InsufficientRolesError as exc:
        raise HTTPException(403, {"error": "CROSS_DOMAIN_RBAC_DENIED",
                                  "message": str(exc)})
    except CrossDomainCompileError as exc:
        # A functional capability resolved no worker — the compile REFUSED rather
        # than fabricate a success. Surface it (422) so the operator fixes the
        # workflow; nothing was persisted as succeeded.
        raise HTTPException(422, {"error": "CROSS_DOMAIN_COMPILE_FAILED",
                                  "message": str(exc)})

    if mode != "real":
        # Dev path: Temporal unavailable. Fail loud in prod, return the simulated
        # (non-persisted) result in dev — identical policy to routes_runs.
        from .config import get_require_temporal, get_temporal_host
        if get_require_temporal():
            logger.error(
                "Cross-domain run refused: durable engine (Temporal) unavailable "
                "(%s) and AGENTOS_REQUIRE_TEMPORAL is set",
                "AGENTOS_TEMPORAL_HOST unset" if not get_temporal_host()
                else "Temporal connect failed")
            raise HTTPException(503, "durable workflow engine (Temporal) unavailable")
        logger.warning(
            "Temporal unavailable — cross-domain run is SIMULATED (dev only, "
            "persists nothing); prod must fail loud")
        return result

    # REAL: start RunWorkflow on the worker, mirroring routes_runs.start_run:264-282.
    run_id = result["run_id"]
    try:
        await client.start_workflow(
            "RunWorkflow",
            args=[run_id, result["compiled_workflow_id"], result["workflow_inputs"]],
            id=run_id,
            task_queue="agentos-default",
        )
    except Exception as exc:
        store.set_run_status(run_id, "failed", error=str(exc))
        raise HTTPException(500, f"failed to start cross-domain workflow: {exc}")

    return {"run_id": run_id, "mode": "real", "persisted": True,
            "compiled_workflow_id": result["compiled_workflow_id"],
            "handoffs": result.get("handoffs", [])}
