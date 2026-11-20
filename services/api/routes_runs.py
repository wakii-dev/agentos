"""Runs management — ``/runs/*`` mutation + read routes.

Owner module for the run lifecycle: start, list, get, cancel, skill rerun. It also
owns the shared accessors every sibling run module resolves through (``_get_store`` /
``_get_executor`` / ``_get_temporal_client`` / ``_s3_client`` / ``_s3_presign_client`` /
``require_run_access``), which is why they stay defined HERE: tests monkeypatch them on
this module and the endpoints below must observe that patch at request time.

Split siblings (MR394 package 2A.1 — code-health 400-LOC route guardrail; no semantic
change, identical paths/dependencies/envelopes/ordering):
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
from .config import WORKSPACE_DIR
from .errors import canonical_errors, workflow_problem
from ._runs_helpers import _convert_timestamps_to_local, _lookup_skill_spec
from . import _run_dispatch_service as dispatch_service
from . import _run_lifecycle_service as lifecycle_service
from . import _run_start_service as start_service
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


class RerunWorkerBody(BaseModel):
    reason: str | None = None


# ── Endpoints ────────────────────────────────────────────────────────────────


@router.post("/runs")
@canonical_errors(
    "RUN_NOT_RUNNABLE", "INVALID_DATE_RANGE", "SESSION_EXPIRED", "SESSION_NOT_READY",
    "SESSION_REQUIRED", "DEPENDENCY_UNAVAILABLE", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
)
async def start_run(
    req: RunRequest,
    p: Principal = Depends(require_permission("runs.trigger")),
    creds: Any = Depends(bearer),  # the requester's bearer (MCP BYOT, below)
) -> dict:
    store = _get_store()
    # Tenant is the hard isolation boundary — resolve fail-closed up-front and
    # scope the workflow lookup so a user can only start a run against a workflow
    # their own tenant owns (see ``resolve_workflow_for_run``).
    from .auth import tenant_of

    _tid = tenant_of(p)
    wf_data = start_service.resolve_workflow_for_run(store, req.workflow_id, _tid, principal=p)

    # R-09 pre-flight: every login session must still be live (fail fast, owner alerted).
    _defn = start_service.parse_definition(wf_data)

    from ._dataset_read_access import assert_raw_dataset_access
    assert_raw_dataset_access(p, _defn)
    req.inputs = start_service.typed_inputs(_defn, req.inputs, store=store, tenant_id=_tid)
    # R-2 fail-loud gate: refuse to run a workflow that has NO executable steps.
    start_service.assert_workflow_runnable(_defn, req.workflow_id)
    start_service.assert_credentials_ready(store, wf_data, _defn, _tid, req.workflow_id,
                                           idp=p.identity_provider,
                                           inputs=req.inputs or {})

    start_service.assert_input_date_ranges(req.inputs or {}, req.workflow_id)
    _clock = start_service.assert_recording_params(store, _defn, req.inputs, _tid,
                                                   workflow_id=req.workflow_id)
    start_service.assert_input_object_keys_in_tenant(req.inputs or {}, _tid)

    from ..runtime.session_vault import SessionVault

    _vault = SessionVault()
    # Package 2B: the typed keyed session gate. Refuses with 409 problem+json
    # (SESSION_EXPIRED / SESSION_NOT_READY + top-level ``session_outcomes[]``) HERE —
    # before ``store.create_run``, before ``client.start_workflow`` and before the
    # in-process DAG dispatch further down, so a blocked submission leaves no run row.
    await start_service.assert_sessions_live(
        _vault,
        store,
        req.inputs,
        _defn,
        tenant_id=_tid,
        workflow_id=req.workflow_id,
        workflow_name=str(wf_data.get("name") or req.workflow_id), initiator=p.username,
    )

    # R-03 live_fetch cutover: bind referenced fetch sessions to their per-portal
    # skill (owner-authorized) and pass the key→skill map into the run so each
    # fetch activity reads its session via the service-principal endpoint.
    _bound_keys: list[str] = []
    _skill_map = start_service.bind_run_sessions(
        store,
        _vault,
        req.inputs,
        _defn,
        initiator=p.username,
        tenant_id=_tid,
        is_admin=p.is_admin,
        workflow_id=req.workflow_id,
        out_bound=_bound_keys,
    )

    # Issue #8 Defect B fail-fast: a required portal session with no bound, live
    # session for its portal must be refused BEFORE dispatch (guard-aware).
    start_service.assert_required_sessions_bound(
        _defn, req.inputs, _bound_keys, req.workflow_id, store=store,
        tenant_id=_tid, initiator=p.username)

    run_inputs, record_inputs = start_service.build_run_inputs(
        req.inputs,
        _tid,
        _skill_map,
        execution_options=req.execution_options.model_dump(mode="json"), param_clock=_clock,
    )

    # R-21/T-26: pin BEFORE dispatch — an unknown explicit version ⇒ 404 with NO run row;
    # the response names the exact version this shift runs (``Run.workflow_version_id``).
    from ..runtime.workflow_versions import PublishRefused
    from ..runtime.workflow_versions.store import VersionNotFound, pin_for_request
    try:
        with store._conn() as _c:
            version_id, _ = pin_for_request(_c.cursor(), req.workflow_id,
                                            req.workflow_version_id)
    except (VersionNotFound, PublishRefused) as exc:
        raise start_service.pin_problem(exc, req.workflow_id) from exc
    client = await _get_temporal_client()
    if client is not None:
        # ``create_run`` stamps BOTH version columns from the pinned row (no invented one).
        run_id = store.create_run(
            workflow_id=req.workflow_id,
            workflow_version="",
            inputs=record_inputs,
            workspace=str(WORKSPACE_DIR / "temporal"),
            initiator=p.username,
            workflow_version_id=version_id,
        )
        await dispatch_service.persist_sources_or_fail(store, run_id, run_inputs)
        try:  # a vault failure fails the run here, before Temporal starts it
            workflow_inputs = {**run_inputs, "initiator": p.username, "run_id": run_id,
                               **dispatch_service.vault_requester_token(
                                   _vault, _defn, wf_data, creds, _tid, run_id, p.username)}
            await client.start_workflow(
                "RunWorkflow",
                args=[run_id, req.workflow_id, workflow_inputs],
                id=run_id,
                task_queue="agentos-default",
            )
        except Exception as exc:
            store.set_run_status(run_id, "failed", error=str(exc))
            raise HTTPException(500, f"failed to start workflow: {exc}")
        return {"run_id": run_id, "workflow_version_id": version_id}

    # client is None — Temporal unavailable: fail loud in prod (raises), otherwise
    # warn and fall through to the NON-DURABLE in-process executor (dev only).
    dispatch_service.refuse_or_warn_temporal_unavailable(req.workflow_id)

    run_id = await dispatch_service.start_in_process_run(
        _get_executor(),
        wf_data,
        run_inputs,
        workflow_id=req.workflow_id,
        initiator=p.username,
    )
    # The dev lane mints its run inside the executor (which pins per policy); read the
    # pin back so BOTH lanes return the SAME response shape.
    return {"run_id": run_id,
            "workflow_version_id": (store.get_run(run_id) or {}).get("workflow_version_id")}


@router.get("/runs")
async def list_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    p: Principal = Depends(current_principal),
) -> dict:
    # Tenant isolation: a non-admin only sees runs of their own tenant (plus
    # legacy untenanted runs). Admins see all.
    #
    # Phase-1 pagination: the SQL tenant filter (``list_runs(tenant_id=...)``)
    # IS the scoping — and it is the SAME predicate ``_run_visible_to`` enforces
    # (admin → all; legacy NULL/'' chain → visible to all; else exact match). So
    # LIMIT/OFFSET and ``total`` are EXACT post-filter (no over-count) WITHOUT a
    # residual python filter: the SQL fully subsumes ``_run_visible_to`` because
    # ``store.create_run`` stamps ``runs.tenant_id`` from ``inputs["chain"]`` (the
    # authoritative chain) at write time, so the column never lags the chain.
    # Envelope: {items, page, page_size, total} (the shared list-page contract).
    # Isolation: admin (platform.admin) sees ALL runs (all tenants, all users) for
    # test/debug. A non-admin sees ONLY their OWN runs — scoped by tenant AND by
    # ``initiator`` (the user who started the run). Previously the list was
    # tenant-only, so a co-tenant user saw everyone's run history + could open/download
    # their result files (cross-user leak). Both filters are SQL (exact total/slice).
    from .auth import tenant_of

    tid = None if p.is_admin else tenant_of(p)
    initiator = None if p.is_admin else p.username
    items, total = _get_store().list_runs(
        page=page, page_size=page_size, tenant_id=tid, initiator=initiator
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
