"""Human inbox tasks — /tasks/* routes.

Split out of routes_sessions.py (code-health 400-LOC guardrail). Shared helpers
(_get_store/_vault_tenant) are imported from routes_sessions.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem
from .routes_sessions import _get_store, _vault_tenant

router = APIRouter(tags=["tasks"])


class TaskCompleteBody(BaseModel):
    response_data: dict = {}


def pending_task_rows(store, tid: str) -> list[dict]:
    """The tenant's tasks a person can still act on (pending, TTL not passed —
    ``human_inbox.ACTIONABLE_SQL``, #1655): the ONE read behind ``GET /tasks/pending`` and the
    "Việc chờ tôi" count of ``GET /insights/overview``."""
    from ..runtime.human_inbox import ACTIONABLE_SQL
    with store._conn() as c:
        rows = store._fetchall(c,
            "SELECT id, task_type, title, description, input_fields, status, "
            "skill_id, recording_id, step_seq, source_system, created_at, expires_at "
            f"FROM human_tasks WHERE tenant_id=%s AND {ACTIONABLE_SQL} "
            "ORDER BY created_at DESC", (tid,))
    return [store._row(r, json_cols=["input_fields"]) for r in rows]


@router.get("/tasks/pending")
async def list_pending_tasks(
    p: Principal = Depends(require_permission("tasks.manage")),
) -> list[dict]:
    """List the current tenant's tasks a person can still act on (``pending_task_rows``)."""
    return pending_task_rows(_get_store(), _vault_tenant(p))


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str,
    p: Principal = Depends(require_permission("tasks.manage")),
) -> dict:
    """Get a single human task."""
    store = _get_store()
    tid = _vault_tenant(p)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT * FROM human_tasks WHERE id=%s AND tenant_id=%s", (task_id, tid))
    if not row:
        raise HTTPException(404, "task not found")
    return store._row(row, json_cols=["input_fields", "response_data"])


@router.post("/tasks/{task_id}/complete")
@canonical_errors("TASK_EXPIRED")
async def complete_task_endpoint(
    task_id: str, body: TaskCompleteBody,
    p: Principal = Depends(require_permission("tasks.manage")),
) -> dict:
    """Complete a pending human task (409 once its TTL has passed — #1655)."""
    store = _get_store()
    tid = _vault_tenant(p)
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT id, status, expires_at IS NOT NULL AND expires_at <= NOW() AS expired "
            "FROM human_tasks WHERE id=%s AND tenant_id=%s", (task_id, tid))
    if not row:
        raise HTTPException(404, "task not found")
    if dict(row)["status"] != "pending":
        raise HTTPException(400, "task is not pending")
    if dict(row)["expired"]:
        # Canonical problem (code TASK_EXPIRED) so the portal shows WHY, not "try again".
        raise workflow_problem(
            "TASK_EXPIRED",
            detail="Việc này đã hết hạn nên không gửi được nữa.",
            detail_en="This task has expired and can no longer be submitted.",
            resolution="Chờ hệ thống tạo lại yêu cầu, hoặc bắt đầu lại từ nơi đã tạo ra việc này.",
            resolution_en="Wait for the system to raise it again, or start over from where it came from.",
            scope="human_task", phase="complete", resource_id=task_id,
            phase_label="Gửi việc", phase_label_en="Submit task",
            step_name="Kiểm tra hạn", step_name_en="Expiry check",
            step_task="Chỉ gửi được việc còn hạn.", step_task_en="Only a live task can be submitted.",
        )
    from ..runtime.human_inbox import complete_task
    await complete_task(task_id, body.response_data, p.username, store=store)
    return {"ok": True, "task_id": task_id}
