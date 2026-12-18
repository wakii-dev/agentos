"""Runs management — ``/runs/*`` mutation + read routes.

Owner module for the run lifecycle: start, list, get, cancel, skill rerun. It also
owns the shared accessors every sibling run module resolves through (``_get_store`` /
``_get_executor`` / ``_get_temporal_client`` / ``_s3_client`` / ``_s3_presign_client`` /
``require_run_access``), which is why they stay defined HERE: tests monkeypatch them on
this module and the endpoints below must observe that patch at request time.

Split siblings (MR394 package 2A.1 — code-health 400-LOC route guardrail; no semantic
change, identical paths/dependencies/envelopes/ordering):
  • ``_run_start_flow``        — the POST /runs body (gate chain order + dispatch; run-rerun D-4)
  • ``_run_start_service``     — the POST /runs pre-dispatch gate chain
  • ``_run_dispatch_service``  — S3 source persistence + prod/dev dispatch policy
  • ``_run_lifecycle_service`` — cancel durability gates + rerun bookkeeping
  • ``routes_runs_views``      — read-only run views (earlier split)
  • ``_runs_helpers``          — DAG node/edge/trust-signal builders (earlier split)
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .auth import Principal, bearer, current_principal, require_permission
from .errors import canonical_errors, workflow_problem
from ._origin_device import bind_origin_device
from ._runs_list_query import (
    SinceQ, StatusQ, TextQ, WorkflowIdQ, run_filter_kwargs,
)
from ._runs_helpers import _convert_timestamps_to_local, _lookup_skill_spec
from . import _run_lifecycle_service as lifecycle_service
from ._run_start_service import (  # noqa: F401 — stable public import surface
    bind_run_sessions as _bind_run_sessions,
)

import logging

logger = logging.getLogger("agentos.api.routes_runs")

router = APIRouter(tags=["runs"])


def _get_store():
    from .app import get_store

    return get_store()


def _get_executor():
    from .app import get_executor

    return get_executor()


async def _get_temporal_client():
    from .app import _get_temporal_client as _gtc

    return await _gtc()


def _s3_client():
    from services.infra.s3_client import get_s3_client

    return get_s3_client()


def _s3_presign_client():
    from services.infra.s3_client import get_s3_presign_client

    return get_s3_presign_client()


def require_run_access(run_id: str, p: Principal = Depends(current_principal)) -> str:
    """Local alias of ``routes_runs_views.require_run_access`` (the fail-closed
    run tenant gate), so the run-mutation endpoints below can declare it via
    ``Depends`` without a module-top ``from .routes_runs_views import …`` — which
    would form a circular import (``routes_runs_views`` imports ``_get_store``
    from this module). The delegate is resolved lazily at REQUEST time, after
    both modules are fully initialized."""
    from .routes_runs_views import require_run_access as _gate

    return _gate(run_id, p)


# ── Models ───────────────────────────────────────────────────────────────────


class RunExecutionOptions(BaseModel):
    """Server-validated, durable execution switches for a run."""

    reconciliation_projection: bool = Field(default=False)
    unverified_resolution: bool = Field(default=False)


class RunRequest(BaseModel):
    workflow_id: str
    inputs: dict[str, Any]
    execution_options: RunExecutionOptions = Field(default_factory=RunExecutionOptions)
    # R-21/T-26 — contract ``RunCreate.workflow_version_id``: a caller may pin an EXACT
    # version (rerun an old shift, fixed-pin schedule). Optional while the FE still omits
    # it (wave 2); an UNKNOWN id is 404, never a silent "latest".
    workflow_version_id: str | None = None
    # spec run-rerun D-1: the finished run this one re-runs (its clock + access gate apply).
    rerun_of: str | None = None


class RerunWorkerBody(BaseModel):
    reason: str | None = None


# ── Endpoints ────────────────────────────────────────────────────────────────


@router.post("/runs", dependencies=[Depends(bind_origin_device)])
@canonical_errors(
    "RUN_NOT_RUNNABLE", "INVALID_DATE_RANGE", "SESSION_EXPIRED", "SESSION_NOT_READY",
    "SESSION_REQUIRED", "DEPENDENCY_UNAVAILABLE", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
    "RUN_NOT_FOUND", "VALIDATION_ERROR",
)
async def start_run(
    req: RunRequest,
    p: Principal = Depends(current_principal),
    creds: Any = Depends(bearer),  # the requester's bearer (MCP BYOT, below)
) -> dict:
    """Start a run — the gate chain + dispatch live in ``_run_start_flow`` (spec run-rerun
    D-4: moved verbatim; ``rerun_of`` re-runs a finished run, D-1). Who may start it is
    decided on the ROW (``tenant_of`` fail-closed, then ``membership_access.may_trigger``
    via ``assert_may_run``): ``runs.trigger`` ∧ assignment, or an explicit roster row
    without it (spec kb-chat-intent-access R-9) — so no permission gate up here."""
    from ._run_start_flow import start_run_flow

    return await start_run_flow(req, p, creds)


@router.get("/runs")
async def list_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    p: Principal = Depends(current_principal),
    since: SinceQ = None,
    status: StatusQ = None,
    workflow_id: WorkflowIdQ = None,
    q: TextQ = None,
    mine: bool = False,
) -> dict:
    # Isolation (SQL, so ``total``/slice are exact post-filter; same predicate as
    # ``_run_visible_to``): admin sees ALL runs; a non-admin only their tenant's (plus
    # legacy untenanted) runs AND only runs they OWN (started by them, or unattended
    # runs of their workflows) - never a co-tenant's (cross-user leak). Optional filters
    # (R-B1) AND onto that scope, never widen it; ``mine`` applies the owner rule to
    # admins too. Envelope: {items, page, page_size, total}.
    from .auth import tenant_of

    flt = run_filter_kwargs(since=since, status=status, workflow_id=workflow_id, q=q,
                            mine=mine, username=p.username)
    items, total = _get_store().list_runs(
        page=page, page_size=page_size, tenant_id=None if p.is_admin else tenant_of(p),
        initiator=None if p.is_admin else p.username, **flt
    )
    return {"items": items, "page": page, "page_size": page_size, "total": total}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, p: Principal = Depends(current_principal)) -> dict:
    store = _get_store()
    run = store.get_run(run_id)
    if not run:
        raise workflow_problem(
            "RUN_NOT_FOUND",
            detail="Không tìm thấy lượt chạy.",
            detail_en="Run not found.",
            resolution="Kiểm tra lại mã lượt chạy hoặc tải lại danh sách lượt chạy.",
            resolution_en="Check the run id or reload the run list.",
            scope="run", resource_id=run_id,
        )
    # Tenant isolation: run detail exposes artifact keys, audit + approvals.
    from .routes_runs_views import _run_visible_to

    if not _run_visible_to(run, p):
        raise HTTPException(
            403, {"error": "TENANT_MISMATCH", "message": "run belongs to another tenant"}
        )
    run["steps"] = store.list_steps(run_id)
    run["artifacts"] = store.list_artifacts(run_id)
    run["audit"] = store.list_audit_for_run(run_id)
    run["approvals"] = store.list_approvals(run_id=run_id)
    _convert_timestamps_to_local(run)
    return run


@router.post("/runs/{run_id}/cancel")
@canonical_errors("CANCEL_INVALID_STATE", "DEPENDENCY_UNAVAILABLE", "RUN_NOT_FOUND")
async def cancel_run(
    run_id: str,
    p: Principal = Depends(require_permission("runs.manage")),
    _gate: str = Depends(require_run_access),  # cross-tenant cancel → 403, no write
) -> dict:
    store = _get_store()
    run = store.get_run(run_id)
    if not run:
        raise workflow_problem(
            "RUN_NOT_FOUND",
            detail="Không tìm thấy lượt chạy.",
            detail_en="Run not found.",
            resolution="Kiểm tra lại mã lượt chạy hoặc tải lại danh sách lượt chạy.",
            resolution_en="Check the run id or reload the run list.",
            scope="run", resource_id=run_id,
        )
    lifecycle_service.assert_run_cancellable(run, run_id)
    # Probe durability BEFORE mutating run status (prod outage must not leave a DB
    # row claiming "cancelled" for a still-running durable workflow).
    client = await _get_temporal_client()
    if client is None:
        lifecycle_service.refuse_or_warn_cancel_without_temporal(run_id)
    store.set_run_status(run_id, "cancelled", error="Cancelled by user")
    store.audit(actor=p.username, event_type="run.cancelled", payload={"run_id": run_id})
    if client is not None:
        await lifecycle_service.cancel_durable_workflow(client, run_id)
    return {"status": "cancelled", "run_id": run_id}


@router.post("/runs/{run_id}/skills/{skill_id}/rerun")
async def rerun_run_skill(
    run_id: str,
    skill_id: str,
    body: RerunWorkerBody,
    p: Principal = Depends(require_permission("runs.manage")),
    _gate: str = Depends(require_run_access),  # cross-tenant rerun → 403, no write
) -> dict:
    """Rerun a single skill within a run (failure recovery)."""
    store = _get_store()
    run = store.get_run(run_id)
    if not run:
        raise workflow_problem(
            "RUN_NOT_FOUND",
            detail="Không tìm thấy lượt chạy.",
            detail_en="Run not found.",
            resolution="Kiểm tra lại mã lượt chạy hoặc tải lại danh sách lượt chạy.",
            resolution_en="Check the run id or reload the run list.",
            scope="run", resource_id=run_id,
        )

    from .config import ff_rerun_skill_enabled
    from .auth import tenant_of

    # config-sot P3: honour a per-tenant ff.rerun_skill override (caller's tenant);
    # else env → default.
    if not ff_rerun_skill_enabled(tenant_id=tenant_of(p)):
        return {
            "status": "feature_disabled",
            "message": "Tính năng đang chuẩn bị",
            "skill_id": skill_id,
            "run_id": run_id,
        }

    invocation_id = f"inv_{uuid4().hex[:16]}"
    started_at = store._now()
    spec = _lookup_skill_spec(skill_id)
    display_name = spec.display_name if spec else skill_id

    task_id = lifecycle_service.record_skill_rerun(
        store,
        run,
        run_id=run_id,
        skill_id=skill_id,
        invocation_id=invocation_id,
        started_at=started_at,
        display_name=display_name,
        actor=p.username,
        reason=(body.reason or "").strip(),
        caller_tenant_id=getattr(p, "tenant_id", None),
    )

    lifecycle_service.publish_skill_rerun_event(
        run_id=run_id,
        task_id=task_id,
        skill_id=skill_id,
        display_name=display_name,
        started_at=started_at,
    )

    return {"invocation_id": invocation_id, "status": "queued", "skill_id": skill_id}
