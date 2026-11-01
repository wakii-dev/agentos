"""Human inbox tasks — /tasks/* routes.

Split out of routes_sessions.py (code-health 400-LOC guardrail). Shared helpers
(_get_store/_vault_tenant) are imported from routes_sessions.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, require_permission
from .routes_sessions import _get_store, _vault_tenant

router = APIRouter(tags=["tasks"])


class TaskCompleteBody(BaseModel):
    response_data: dict = {}


@router.get("/tasks/pending")
async def list_pending_tasks(
    p: Principal = Depends(require_permission("tasks.manage")),
) -> list[dict]:
    """List the current tenant's tasks a person can still act on (pending, TTL not
    passed — ``human_inbox.ACTIONABLE_SQL``, #1655)."""
    from ..runtime.human_inbox import ACTIONABLE_SQL
    store = _get_store()
    tid = _vault_tenant(p)
    with store._conn() as c:
        rows = store._fetchall(c,
            "SELECT id, task_type, title, description, input_fields, status, "
            "skill_id, recording_id, step_seq, source_system, created_at, expires_at "
            f"FROM human_tasks WHERE tenant_id=%s AND {ACTIONABLE_SQL} "
            "ORDER BY created_at DESC", (tid,))
    return [store._row(r, json_cols=["input_fields"]) for r in rows]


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
        raise HTTPException(409, "task has expired")
    from ..runtime.human_inbox import complete_task
    await complete_task(task_id, body.response_data, p.username, store=store)
    return {"ok": True, "task_id": task_id}
