"""Portal v2 BFF — the inputs of a finished run, for re-running it (spec run-rerun D-2).

``GET /v2/runs/{run_id}/inputs`` → ``{workflow_id, has_clock, inputs, files,
dropped_inputs}``: what of the run comes back on the run form / the "Chạy lại" button,
filtered by the CURRENT workflow's declared inputs in ONE place
(``_run_rerun_service.rerun_inputs_of``) — a ``_*`` key, ``chain`` or a server-owned stamp
never leaves the server. Own file because ``routes_v2_runs`` composes the run frame only.
Registers WITHOUT ``/api/`` (ingress strips it — rules P3.3).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from .auth import Principal, current_principal, tenant_of
from .errors import canonical_errors

router = APIRouter(prefix="/v2", tags=["portal-v2"])


@router.get("/runs/{run_id}/inputs")
@canonical_errors("RESOURCE_CONFLICT", "WORKFLOW_NOT_FOUND", "PERMISSION_DENIED")
async def v2_run_inputs(
    run_id: str,
    p: Principal = Depends(current_principal),
) -> dict:
    """The re-runnable inputs of ``run_id``. Gates: the run access gate
    (``require_run_access``: 404 unknown / 403 not the caller's) + the caller may START the
    workflow (``resolve_workflow_for_run`` → ``membership_access.may_trigger``, the SAME
    rule as ``POST /runs``: no ``runs.trigger`` gate up here, so an explicit roster member
    reads what it may re-run — spec kb-chat-intent-access OQ-7); a run not yet ended ⇒ 409."""
    from . import _run_rerun_service as rerun
    from . import _run_start_service as start_service
    from .routes_runs import _get_store
    from .routes_runs_views import require_run_access

    require_run_access(run_id, p)
    store = _get_store()
    run = store.get_run(run_id)
    if not run:  # an admin passes the gate without a lookup
        from fastapi import HTTPException

        raise HTTPException(404, "run not found")
    rerun.assert_terminal(run)
    workflow_id = str(run.get("workflow_id") or "")
    # tenant + worker-assignment gate first; then filter by the inputs the run form shows
    start_service.resolve_workflow_for_run(store, workflow_id, tenant_of(p), principal=p)
    body = rerun.rerun_inputs_of(run, await rerun.served_definition(workflow_id, p))
    return {"workflow_id": workflow_id, "has_clock": rerun.has_clock(run), **body}
