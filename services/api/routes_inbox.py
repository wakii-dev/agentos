"""Work Inbox — /inbox/tasks/* routes.

Extracted from app.py: Phase 4B tasks + contributions.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .auth import Principal, require_permission, tenant_of
from .repos import tasks as tasks_repo

router = APIRouter(prefix="/inbox", tags=["inbox"])

# config-sot P4 (§3D): the inbox READ/WRITE role tuples moved into the DB-overridable
# RBAC matrix. ``inbox.read`` = finance read group; ``inbox.write`` = tax-lead +
# operator + approver + admin (NOT auditor). Code defaults (= the old tuples) live
# in ``permissions.PERMISSIONS``.


def _get_store():
    from .app import get_store
    return get_store()


class TaskCreateBody(BaseModel):
    title: str
    description: str = ""
    creator_role: str | None = None
    assigned_worker_id: str | None = None
    parent_task_id: str | None = None
    priority: int = 0
    due_at: str | None = None
    payload: dict[str, Any] | None = None


class TaskUpdateBody(BaseModel):
    title: str | None = None
    description: str | None = None
    status: str | None = None
    assigned_worker_id: str | None = None
    priority: int | None = None
    due_at: str | None = None
    payload: dict[str, Any] | None = None


class ClaimBody(BaseModel):
    worker_id: str


class ContributionPayloadBody(BaseModel):
    role: str = "contributor"
    action: str = "complete"
    evidence_uri: str | None = None
    payload: dict[str, Any] | None = None


class CompleteBody(BaseModel):
    contribution: ContributionPayloadBody
    worker_id: str | None = None


def _inbox_owner_role(p: Principal) -> str:
    # role-parameterization P1: shared priority lookup (one place infers owner
    # roles — the twin loop in routes_builder used to drift independently).
    from .authz_evaluator import first_matching_role
    priority = ("platform.admin", "finance.tax_lead", "finance.approver", "finance.operator")
    matched = first_matching_role(p, priority)
    if matched is not None:
        return matched
    return p.roles[0] if p.roles else ""


def _task_view(row: dict[str, Any]) -> dict[str, Any]:
    return {"id": row["id"], "parent_task_id": row.get("parent_task_id"), "title": row["title"],
            "description": row.get("description", ""), "status": row["status"],
            "assigned_worker_id": row.get("assigned_worker_id"), "creator_role": row.get("creator_role", ""),
            "priority": row.get("priority", 0), "due_at": row.get("due_at"),
            "payload": row.get("payload") or {}, "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"), "completed_at": row.get("completed_at")}


@router.post("/tasks", status_code=201)
async def create_inbox_task(body: TaskCreateBody, p: Principal = Depends(require_permission("inbox.write"))) -> dict:
    store = _get_store()
    if not body.title.strip():
        raise HTTPException(422, "title must not be blank")
    try:
        row = tasks_repo.create_task(store, title=body.title, description=body.description,
            creator_role=body.creator_role or _inbox_owner_role(p), assigned_worker_id=body.assigned_worker_id,
            parent_task_id=body.parent_task_id, priority=body.priority, due_at=body.due_at, payload=body.payload,
            tenant_id=tenant_of(p))
    except Exception as exc:
        msg = str(exc)
        if "foreign key" in msg.lower() or "FOREIGN KEY" in msg:
            raise HTTPException(422, f"foreign key violation: {msg}")
        raise
    store.audit(actor=p.username, event_type="inbox.task.created", payload={"task_id": row["id"], "title": row["title"]})
    return _task_view(row)


@router.get("/tasks")
async def list_inbox_tasks(
    status: str | None = Query(None), assigned_worker_id: str | None = Query(None),
    creator_role: str | None = Query(None), page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    p: Principal = Depends(require_permission("inbox.read")),
) -> dict:
    store = _get_store()
    result = tasks_repo.list_tasks(store, status=status, assigned_worker_id=assigned_worker_id,
                                    creator_role=creator_role, page=page, page_size=page_size,
                                    tenant_id=tenant_of(p))
    result["items"] = [_task_view(r) for r in result["items"]]
    return result


@router.get("/tasks/{task_id}")
async def get_inbox_task(task_id: str, p: Principal = Depends(require_permission("inbox.read"))) -> dict:
    row = tasks_repo.get_task(_get_store(), task_id, tenant_id=tenant_of(p))
    if row is None:
        raise HTTPException(404, "task not found")
    return _task_view(row)


@router.patch("/tasks/{task_id}")
async def patch_inbox_task(task_id: str, body: TaskUpdateBody, p: Principal = Depends(require_permission("inbox.write"))) -> dict:
    store = _get_store()
    existing = tasks_repo.get_task(store, task_id, tenant_id=tenant_of(p))
    if existing is None:
        raise HTTPException(404, "task not found")
    try:
        row = tasks_repo.update_task(store, task_id, title=body.title, description=body.description,
            status=body.status, assigned_worker_id=body.assigned_worker_id, priority=body.priority,
            due_at=body.due_at, payload=body.payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if row is None:
        raise HTTPException(404, "task not found")
    store.audit(actor=p.username, event_type="inbox.task.updated",
                payload={"task_id": task_id, "fields": list(body.model_dump(exclude_none=True).keys())})
    return _task_view(row)


@router.post("/tasks/{task_id}/claim")
async def claim_inbox_task(task_id: str, body: ClaimBody, p: Principal = Depends(require_permission("inbox.write"))) -> dict:
    store = _get_store()
    # Tenant gate before any write: a cross-tenant id 404s with no existence leak.
    if tasks_repo.get_task(store, task_id, tenant_id=tenant_of(p)) is None:
        raise HTTPException(404, "task not found")
    try:
        row = tasks_repo.claim_task(store, task_id, body.worker_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except Exception as exc:
        if "foreign key" in str(exc).lower():
            raise HTTPException(422, f"worker {body.worker_id} not found")
        raise
    if row is None:
        raise HTTPException(404, "task not found")
    store.audit(actor=p.username, event_type="inbox.task.claimed", payload={"task_id": task_id, "worker_id": body.worker_id})
    return _task_view(row)


@router.post("/tasks/{task_id}/complete")
async def complete_inbox_task(task_id: str, body: CompleteBody, p: Principal = Depends(require_permission("inbox.write"))) -> dict:
    store = _get_store()
    existing = tasks_repo.get_task(store, task_id, tenant_id=tenant_of(p))
    if existing is None:
        raise HTTPException(404, "task not found")
    worker_id = body.worker_id or existing.get("assigned_worker_id") or p.username
    try:
        row = tasks_repo.complete_task(store, task_id, worker_id=worker_id, role=body.contribution.role,
            action=body.contribution.action, evidence_uri=body.contribution.evidence_uri,
            contribution_payload=body.contribution.payload or {})
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    if row is None:
        raise HTTPException(404, "task not found")
    store.audit(actor=p.username, event_type="inbox.task.completed",
                payload={"task_id": task_id, "worker_id": worker_id, "role": body.contribution.role, "action": body.contribution.action})
    return _task_view(row)


@router.delete("/tasks/{task_id}")
async def delete_inbox_task(task_id: str, p: Principal = Depends(require_permission("inbox.write"))) -> dict:
    store = _get_store()
    existing = tasks_repo.get_task(store, task_id, tenant_id=tenant_of(p))
    if existing is None:
        raise HTTPException(404, "task not found")
    deleted = tasks_repo.delete_task(store, task_id)
    store.audit(actor=p.username, event_type="inbox.task.cancelled",
                payload={"task_id": task_id, "was_already_terminal": not deleted})
    return {"id": task_id, "status": "cancelled", "cancelled": deleted}
