"""``PUT /workflows/{wf_id}`` — the workflow edit verb (TD-0555 split).

Moved out of ``routes_workflows`` (which sat at its legacy LOC ceiling) so the
owner assignment could be re-ordered without growing that file. Mounted the same
way as ``_workflows_lifecycle_routes``: ``include_router``-ed into
``routes_workflows.router`` (same ``/workflows`` prefix, zero ``app.py`` lines),
and ``update_workflow`` / ``WorkflowUpdateBody`` are re-exported from
``routes_workflows`` so existing callers and tests keep resolving.

Ordering (TD-0555). Before this split the owner was BOUND before the mutability
gate, so a PUT carrying ``worker_id`` + ``definition`` on a published (or
scheduled) workflow re-assigned the owner and only then answered 409 — a refused
request that still changed state. Now:

1. ownership of the row (``load_for_write``) — 404/403, no write;
2. ``worker_id`` is normalised + validated (``require_worker_id`` /
   ``assert_worker_assignable``) — 422, no write;
3. the field UPDATE runs in ONE transaction that first locks the row and runs
   the definition mutability gate — 409 rolls the whole transaction back;
4. only after that transaction committed is the owner bound through the ONE
   writer ``_workflow_owner.bind_workflow_owner`` (§13.1.3).

Residual (recorded in the handoff): step 4 is its own transaction because
``bind_workflow_owner`` opens its own pooled connection; joining step 3's
transaction needs a ``conn`` parameter on that writer (``_workflow_owner.py``,
outside this slice). Calling it INSIDE step 3 would block on step 3's own
``FOR UPDATE`` lock, so "after commit" is the safe order available here.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ._dataset_read_access import assert_workflow_definition_mutable, stamp_raw_dataset_grant
from ._lifecycle_permissions import require_lifecycle_permission
from ._workflow_owner import (
    WORKFLOW_SURFACE,
    assert_worker_assignable,
    bind_workflow_owner,
    require_worker_id,
)
from .auth import Principal, tenant_of
from .errors import workflow_problem

router = APIRouter()


def _store():
    """Resolve the store through ``routes_workflows`` at CALL time so
    ``monkeypatch.setattr(routes_workflows, "_get_store", …)`` stays observable —
    the same seam ``_workflows_lifecycle_routes`` uses."""
    from . import routes_workflows
    return routes_workflows._get_store()


class WorkflowUpdateBody(BaseModel):
    name: str | None = None
    description: str | None = None
    definition: dict | None = None
    # O-3 (``_workflow_owner``): the owner verb this surface lacked; "" ⇒ 422 at the edge.
    worker_id: str | None = Field(None, min_length=1, max_length=64)


@router.put("/{wf_id}")
async def update_workflow(wf_id: str, body: WorkflowUpdateBody, p: Principal = Depends(
        require_lifecycle_permission("workflow.edit"))) -> dict:
    store = _store()
    tenant_id = tenant_of(p)
    # IR-L7: PUT was permission-gated + tenant-scoped but NOT owner-scoped, so a
    # colleague could rename someone else's process. ``load_for_write`` is the same
    # check every other lifecycle verb uses (404 in your own tenant before any 403).
    from ._workflows_lifecycle_state import WorkflowNotFound, load_for_write
    try:
        load_for_write(store, tenant_id, wf_id, actor_sub=p.username, is_admin=p.is_admin)
    except (WorkflowNotFound, PermissionError) as exc:
        mine = not isinstance(exc, WorkflowNotFound)
        raise workflow_problem(
            "PERMISSION_DENIED" if mine else "WORKFLOW_NOT_FOUND",
            detail=str(exc) if mine else f"Không tìm thấy quy trình {wf_id}",
            scope="workflow", resource_id=wf_id) from None
    # O-3: validate the owner BEFORE any write (a rejected worker_id is a clean 422);
    # the bind itself happens only after the gated field write committed (TD-0555).
    worker_id = None
    if body.worker_id is not None:
        worker_id = require_worker_id(body.worker_id, wf_id, surface=WORKFLOW_SURFACE)
        assert_worker_assignable(worker_id, p, wf_id, surface=WORKFLOW_SURFACE)
    sets, params = [], []
    if body.name is not None:
        sets.append("name=%s")
        params.append(body.name)
    if body.description is not None:
        sets.append("description=%s")
        params.append(body.description)
    if body.definition is not None:
        sets.append("definition_json=%s")
        params.append(store._json(stamp_raw_dataset_grant(p, body.definition)))
    if not sets and worker_id is None:
        raise workflow_problem(
            "VALIDATION_ERROR", detail="Không có trường nào để cập nhật",
            detail_en="No fields to update", scope="workflow",
            resolution="Cung cấp ít nhất một trường để cập nhật.",
            resolution_en="Provide at least one field to update.")
    if sets:
        sets.append("updated_at=%s")
        params.append(datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")))
        params.append(wf_id)
        sql = f"UPDATE workflows SET {', '.join(sets)} WHERE id=%s"
        with store._conn() as c:
            if body.definition is not None:
                locked = store._fetchone(
                    c, "SELECT id, status, EXISTS (SELECT 1 FROM workflow_schedules s WHERE "
                    "s.workflow_id=workflows.id AND s.enabled=TRUE) AS has_enabled_schedule "
                    "FROM workflows WHERE id=%s AND tenant_id=%s FOR UPDATE",
                    (wf_id, tenant_id))
                assert_workflow_definition_mutable(store._row(locked), wf_id)
            store._exec(c, sql, tuple(params))
    if worker_id is not None:
        bind_workflow_owner(wf_id, worker_id, tenant_id)
    return {"id": wf_id, "updated": True}


__all__ = ["WorkflowUpdateBody", "router", "update_workflow"]
