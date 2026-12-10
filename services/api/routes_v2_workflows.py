"""Portal v2 BFF — workflows facade (``/v2/workflows*``).

Tầng D of ``docs/specs/portal_v2/`` (spec ``portal-v2-bff-facade`` §(b)/§(d)).
COMPOSE-ONLY: handlers compose engine results and the tenant-scoped workflow
presentation read model, then reshape outcome-first via ``_v2_shapes``. Routes
register WITHOUT the ``/api/`` prefix (ingress strips ``/api(/|$)`` —
rules.md §5.6); the FE calls ``/api/v2/...``.

Auth: each route declares the SAME auth dependency as the engine endpoint it composes
(default-DENY — spec CR-5), and forwards the resolved ``Principal`` so the engine's
own tenant isolation runs unchanged.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from .auth import Principal, bearer, current_principal, tenant_of
from . import _v2_shapes as shapes

router = APIRouter(prefix="/v2", tags=["portal-v2"])


def _get_store():
    from .app import get_store
    return get_store()


class V2RunBody(BaseModel):
    """Run form values keyed by input name — forwarded verbatim to the engine."""
    inputs: dict = Field(default_factory=dict)
    # spec run-rerun D-1: the finished run this one re-runs (forwarded to ``POST /runs``).
    rerun_of: str | None = None


@router.get("/workflows")
async def v2_list_workflows(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    q: str | None = Query(None),
    domains: str | None = Query(None, description="CSV of domain substrings (department filter)"),
    created_after: str | None = Query(None, description="ISO cutoff; only workflows created on/after"),
    trigger: str | None = Query(None, description="'manual' | 'scheduled' — filter by run trigger"),
    sort: str | None = Query(None, description="name_asc | name_desc (else recency)"),
    p: Principal = Depends(current_principal),
) -> dict:
    """List the caller's workflows (outcome-first) + join each with its most-recent run.

    Every filter/sort is forwarded verbatim to the engine ``GET /workflows`` (same names,
    same semantics), which applies it server-side to the query that also yields ``total``
    (#1679). Omitting them is the engine default (no filter, recency order).

    Composes ``GET /workflows`` (paginated, tenant-scoped) and joins the last run from a
    recent slice of ``GET /runs`` (the same per-user scoping the engine enforces). The
    join covers workflows whose latest run is within the recent window; older last-runs
    are surfaced on the detail view. Envelope mirrors the engine: {items,page,page_size,total}."""
    from .routes_workflows import list_workflows
    from .routes_runs import list_runs

    # NOTE: calling the engine handler DIRECTLY (not via FastAPI) means Query(...)
    # defaults are NOT resolved — every param it declares must be passed explicitly,
    # else the unpassed ones are FieldInfo objects (truthy) and break the handler body.
    wf = await list_workflows(
        page=page, page_size=page_size, q=q,
        domains=domains, created_after=created_after, trigger=trigger, sort=sort, p=p,
    )
    # Build a workflow_id -> latest run map from a recent slice (newest-first order).
    runs_env = await list_runs(page=1, page_size=200, p=p)
    latest: dict[str, dict] = {}
    for r in runs_env.get("items", []):
        wid = r.get("workflow_id")
        if wid and wid not in latest:  # items are newest-first → first seen is latest
            latest[wid] = shapes.run_brief(r)
    items = [shapes.workflow_list_item(w, latest.get(w.get("id"))) for w in wf.get("items", [])]
    return {
        "items": items,
        "page": wf.get("page", page),
        "page_size": wf.get("page_size", page_size),
        "total": wf.get("total", len(items)),
    }


@router.get("/workflows/{wf_id}")
async def v2_get_workflow(wf_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Workflow detail (outcome-first) — composes ``GET /workflows/{id}`` +
    ``GET /workflows/{id}/schedule``."""
    from .routes_workflows import get_workflow
    from .routes_workflows_schedule import get_schedule
    from ._v2_workflow_presentation import legacy_presentation, stored_presentation
    from ._teams_helpers import _get_tenant_id

    wf = await get_workflow(wf_id, p)
    sched_env = await get_schedule(wf_id, p)
    # Sub-resources belong to the AUTHORIZED workflow's tenant (equal to the caller's for a
    # non-admin; differs only for a platform.admin cross-tenant read — #1643).
    tenant_id = wf.get("tenant_id") or _get_tenant_id(p)
    presentation = stored_presentation(wf_id, tenant_id) or legacy_presentation(wf, tenant_id)
    return shapes.workflow_detail(wf, (sched_env or {}).get("schedule"), presentation)


@router.get("/workflows/{wf_id}/input-options")
async def v2_workflow_input_options(
    wf_id: str,
    p: Principal = Depends(current_principal),
    creds: Any = Depends(bearer),
) -> dict:
    """Choices of the run-form inputs that declare ``x-agentos-options-from``, read from
    the source tool AS THE CALLER (spec run-form-options-datepicker R-1 / R-3).

    ``{"options": {<input>: {"choices": [{value,label,hint}], "error": str|None}}}`` —
    an input without a source is absent; a source that cannot be loaded gives that
    input ``choices: []`` + the reason, the others keep theirs (never a 500). Composes
    ``GET /workflows/{id}`` so the inputs are the SAME enriched list the form renders
    (and an unknown / cross-tenant workflow is the same 404)."""
    from .routes_workflows import get_workflow
    from ._run_form_options import input_options

    workflow = await get_workflow(wf_id, p)
    return await input_options(
        _get_store(), workflow, wf_id=wf_id, tenant_id=tenant_of(p),
        token=getattr(creds, "credentials", None), sub=str(p.username))


@router.post("/workflows/{wf_id}/run")
async def v2_run_workflow(
    wf_id: str,
    body: V2RunBody,
    p: Principal = Depends(current_principal),
    creds: Any = Depends(bearer),
) -> dict:
    """Trigger a run — composes ``POST /runs`` with the workflow id from the path.

    Who may run is decided on the row by the SAME gate ``POST /runs`` uses (the composed
    ``start_run`` → ``resolve_workflow_for_run`` → ``membership_access.may_trigger``, spec
    kb-chat-intent-access R-9); a workflow the caller may not SEE is already 404 (R-7).

    The requester's bearer is forwarded as ``POST /runs`` receives it: a direct call
    does not resolve ``start_run``'s own ``Depends(bearer)``, so without it a Portal run
    never vaults the requester's token nor stamps the workflow's ``worker_id`` — every
    ``user`` / ``runner_pat`` / ``approver_pat`` tool of that run then fails (spec
    mcp-aegis-jira-confluence stage 3, found on kind).

    Opts the run into BOTH engine trust capabilities, because the v2 experience layer
    exposes both as first-class surfaces (spec §(d)): ``reconciliation_projection`` backs
    ``GET /v2/runs/{id}/reconciliation`` (ER-2 — "v2 caller chủ động bật") and
    ``unverified_resolution`` backs ``GET /v2/runs/{id}/questions`` +
    ``POST /v2/runs/{id}/answers`` (ER-3 R-1 requires BOTH flags on the run snapshot,
    enforced by ``routes_runs_questions._authoritative_tenant``; without it every v2 run
    would answer ``not_available/not_requested`` and the surface would be dead).
    Engine defaults stay false, so v1 callers keep the zero-impact path.

    Inputs declared ``x-agentos-derive`` and left blank are derived first
    (``_run_form_derive``, spec run-form-inputs-image-preview R-3)."""
    from .routes_runs import RunExecutionOptions, RunRequest, start_run
    from .routes_workflows import get_workflow
    from ._v2_upload_access import require_owned_uploads

    from ._run_form_derive import derive_run_inputs

    workflow = await get_workflow(wf_id, p)
    from ..runtime.workers import membership as mb

    if not mb.has_permission(p, mb.PERMISSION_RUN_TRIGGER):
        # R-9: a non-holder is judged on the row BEFORE the caller-side reads below
        # (derive calls MCP read tools as the caller) — the old decorator's order.
        from ._run_start_service import resolve_workflow_for_run

        resolve_workflow_for_run(_get_store(), wf_id, tenant_of(p), principal=p)
    owned = body.inputs or {}
    if body.rerun_of:  # the source run's own files were authorized when it started (D-2)
        from . import _run_rerun_service as rerun

        source = rerun.load_rerun_source(_get_store(), body.rerun_of, p, workflow_id=wf_id)
        owned = rerun.without_source_files(owned, source)
    require_owned_uploads(owned, workflow.get("inputs") or [], p)
    # R-3 (spec run-form-inputs-image-preview): blank `x-agentos-derive` inputs are read
    # as the caller by the chat path's deriver; a required one still blank ⇒ 422 on it.
    inputs = await derive_run_inputs(_get_store, workflow, body.inputs or {}, wf_id=wf_id,
                                     principal=p, token=getattr(creds, "credentials", None))

    return await start_run(
        RunRequest(
            workflow_id=wf_id,
            inputs=inputs,
            execution_options=RunExecutionOptions(
                reconciliation_projection=True,
                unverified_resolution=True,
            ),
            rerun_of=body.rerun_of,
        ),
        p,
        creds=creds,
    )
