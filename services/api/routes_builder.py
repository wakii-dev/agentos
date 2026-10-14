"""Workflow Builder Drafts — /templates/*/drafts/* + validate + dry-run.

Extracted from app.py: Sprint 14 T5 builder persistence + DSL validation.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission
from .errors import canonical_errors, workflow_problem
from .repos import workflow_drafts as workflow_drafts_repo
from ..runtime.builder_dsl import dry_run as builder_dry_run
from ..runtime.builder_dsl import validate_dsl as builder_validate_dsl

router = APIRouter(prefix="/templates", tags=["builder"])

# config-sot P4 (§3D): the publish/dry-run role tuple moved into the DB-overridable
# RBAC matrix as ``builder.publish`` (default = workflow.publish + builders + admin).
# Draft CRUD below stays on ``current_principal`` (ownership-scoped, not a fixed
# role-group gate). Code default lives in ``permissions.PERMISSIONS``.


def _get_store():
    from .app import get_store
    return get_store()


def _infer_owner_role(p: Principal) -> str:
    # role-parameterization P1: shared priority lookup (see routes_inbox twin).
    from .authz_evaluator import first_matching_role
    priority = ("builder.finance", "builder.tax", "workflow.publish", "platform.admin")
    matched = first_matching_role(p, priority)
    if matched is not None:
        return matched
    return p.roles[0] if p.roles else ""


def _validate_dsl_or_422(definition: dict[str, Any]) -> None:
    result = builder_validate_dsl(definition)
    if not result.ok:
        from .error_models import ValidationIssue
        issues = [
            ValidationIssue(
                code="DRAFT_DSL_INVALID",
                detail=str(msg),
                pointer="/definition",
                location={"scope": "builder_draft", "phase": "build"},
            )
            for msg in (result.errors or [])
        ]
        raise workflow_problem(
            "DRAFT_DSL_INVALID",
            detail="Định nghĩa quy trình chưa hợp lệ.",
            detail_en="The workflow definition is invalid.",
            resolution="Kiểm tra cấu trúc node/edge và sửa các lỗi được liệt kê.",
            resolution_en="Review the node/edge structure and correct the listed errors.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Kiểm tra định nghĩa", step_name_en="Validate definition",
            step_task="Xác minh cấu trúc quy trình hợp lệ.",
            step_task_en="Verify the workflow structure is valid.",
            errors=issues or None,
        )


def _public_draft_view(d: dict[str, Any]) -> dict[str, Any]:
    return {"id": d["id"], "owner": d["owner"], "name": d["name"],
            "definition_json": d.get("definition_json") or {}, "status": d["status"],
            "created_at": d["created_at"], "updated_at": d["updated_at"],
            "owner_role": d.get("owner_role", ""), "created_by": d.get("created_by", ""),
            "published_at": d.get("published_at")}


class CreateDraftRequest(BaseModel):
    name: str | None = None
    nodes: list[dict[str, Any]] | None = None
    edges: list[dict[str, Any]] | None = None
    metadata: dict[str, Any] | None = None


class UpdateDraftRequest(BaseModel):
    name: str | None = None
    nodes: list[dict[str, Any]] | None = None
    edges: list[dict[str, Any]] | None = None
    metadata: dict[str, Any] | None = None


class ValidateBody(BaseModel):
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    metadata: dict[str, Any] | None = None


class DryRunBody(BaseModel):
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    sample_input: dict[str, Any] | None = None
    fixtures: dict[str, Any] | None = None


@router.post("/{tid}/drafts")
async def create_draft(tid: str, body: CreateDraftRequest, p: Principal = Depends(current_principal)) -> dict:
    store = _get_store()
    definition = {"template_id": tid, "nodes": body.nodes or [], "edges": body.edges or [], "metadata": body.metadata or {}}
    _validate_dsl_or_422(definition)
    row = workflow_drafts_repo.create(store, owner=p.username, name=body.name or "Draft",
                                      definition=definition, owner_role=_infer_owner_role(p), created_by=p.username)
    store.audit(actor=p.username, event_type="workflow_draft.created", payload={"draft_id": row["id"], "template_id": tid})
    return _public_draft_view(row)


@router.get("/{tid}/drafts")
async def list_drafts(tid: str, p: Principal = Depends(current_principal),
                      limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)) -> list[dict]:
    rows = workflow_drafts_repo.list_paginated(_get_store(), owner=p.username, template_id=tid, limit=limit, offset=offset)
    return [{"id": d["id"], "owner": d["owner"], "name": d["name"], "status": d["status"],
             "created_at": d["created_at"], "updated_at": d["updated_at"],
             "owner_role": d.get("owner_role", ""), "published_at": d.get("published_at")} for d in rows]


@router.get("/{tid}/drafts/{did}")
async def get_draft(tid: str, did: str, p: Principal = Depends(current_principal)) -> dict:
    row = workflow_drafts_repo.get(_get_store(), did)
    if row is None:
        raise workflow_problem(
            "DRAFT_NOT_FOUND",
            detail=f"Bản thảo '{did}' không tìm thấy.",
            detail_en=f"Draft '{did}' was not found.",
            resolution="Kiểm tra lại ID bản thảo.",
            resolution_en="Check the draft ID.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Tìm bản thảo", step_name_en="Find draft",
            step_task="Xác minh ID bản thảo tồn tại.",
            step_task_en="Verify the draft ID exists.",
            resource_id=did,
        )
    return _public_draft_view(row)


@router.put("/{tid}/drafts/{did}")
@canonical_errors("DRAFT_NOT_FOUND", "DRAFT_ALREADY_PUBLISHED", "DRAFT_DSL_INVALID")
async def update_draft(tid: str, did: str, body: UpdateDraftRequest, p: Principal = Depends(current_principal)) -> dict:
    store = _get_store()
    existing = workflow_drafts_repo.get(store, did)
    if existing is None:
        raise workflow_problem(
            "DRAFT_NOT_FOUND",
            detail=f"Bản thảo '{did}' không tìm thấy.",
            detail_en=f"Draft '{did}' was not found.",
            resolution="Kiểm tra lại ID bản thảo.",
            resolution_en="Check the draft ID.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Cập nhật bản thảo", step_name_en="Update draft",
            step_task="Tìm bản thảo cần cập nhật.",
            step_task_en="Find the draft to update.",
            resource_id=did,
        )
    if existing["status"] == "published":
        raise workflow_problem(
            "DRAFT_ALREADY_PUBLISHED",
            detail="Không thể sửa bản thảo đã xuất bản.",
            detail_en="Cannot modify a published draft.",
            resolution="Tạo bản thảo mới nếu cần thay đổi quy trình đã xuất bản.",
            resolution_en="Create a new draft if you need to change a published workflow.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Cập nhật bản thảo", step_name_en="Update draft",
            step_task="Kiểm tra trạng thái bản thảo.",
            step_task_en="Check the draft status.",
            resource_id=did,
        )
    defn = dict(existing["definition_json"] or {})
    if body.nodes is not None:
        defn["nodes"] = body.nodes
    if body.edges is not None:
        defn["edges"] = body.edges
    if body.metadata is not None:
        defn["metadata"] = body.metadata
    defn["template_id"] = tid
    _validate_dsl_or_422(defn)
    name = body.name if body.name is not None else existing["name"]
    row = workflow_drafts_repo.update(store, did, name=name, definition=defn)
    if row is None:
        raise workflow_problem(
            "DRAFT_NOT_FOUND",
            detail=f"Bản thảo '{did}' không tìm thấy sau khi cập nhật.",
            detail_en=f"Draft '{did}' was not found after update.",
            resolution="Kiểm tra lại ID bản thảo.",
            resolution_en="Check the draft ID.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Cập nhật bản thảo", step_name_en="Update draft",
            step_task="Xác minh bản thảo tồn tại.",
            step_task_en="Verify the draft exists.",
            resource_id=did,
        )
    store.audit(actor=p.username, event_type="workflow_draft.updated", payload={"draft_id": did, "template_id": tid})
    return _public_draft_view(row)


@router.delete("/{tid}/drafts/{did}")
@canonical_errors("DRAFT_NOT_FOUND")
async def delete_draft(tid: str, did: str, p: Principal = Depends(current_principal)) -> dict:
    store = _get_store()
    if not workflow_drafts_repo.delete(store, did):
        raise workflow_problem(
            "DRAFT_NOT_FOUND",
            detail=f"Bản thảo '{did}' không tìm thấy.",
            detail_en=f"Draft '{did}' was not found.",
            resolution="Kiểm tra lại ID bản thảo.",
            resolution_en="Check the draft ID.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Xóa bản thảo", step_name_en="Delete draft",
            step_task="Tìm bản thảo cần xóa.",
            step_task_en="Find the draft to delete.",
            resource_id=did,
        )
    store.audit(actor=p.username, event_type="workflow_draft.deleted", payload={"draft_id": did, "template_id": tid})
    return {"status": "deleted", "id": did}


@router.post("/{tid}/drafts/{did}/publish")
@canonical_errors("DRAFT_NOT_FOUND", "DRAFT_ALREADY_PUBLISHED", "DRAFT_DSL_INVALID", "PERMISSION_DENIED")
async def publish_draft(tid: str, did: str, p: Principal = Depends(require_permission("builder.publish"))) -> dict:
    store = _get_store()
    existing = workflow_drafts_repo.get(store, did)
    if existing is None:
        raise workflow_problem(
            "DRAFT_NOT_FOUND",
            detail=f"Bản thảo '{did}' không tìm thấy.",
            detail_en=f"Draft '{did}' was not found.",
            resolution="Kiểm tra lại ID bản thảo.",
            resolution_en="Check the draft ID.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Xuất bản bản thảo", step_name_en="Publish draft",
            step_task="Tìm bản thảo cần xuất bản.",
            step_task_en="Find the draft to publish.",
            resource_id=did,
        )
    if existing["status"] == "published":
        raise workflow_problem(
            "DRAFT_ALREADY_PUBLISHED",
            detail="Bản thảo này đã được xuất bản rồi.",
            detail_en="This draft has already been published.",
            resolution="Không cần xuất bản lại. Nếu cần thay đổi, hãy tạo bản thảo mới.",
            resolution_en="No need to publish again. If changes are needed, create a new draft.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Xuất bản bản thảo", step_name_en="Publish draft",
            step_task="Kiểm tra trạng thái bản thảo.",
            step_task_en="Check the draft status.",
            resource_id=did,
        )
    definition = existing["definition_json"] or {}
    _validate_dsl_or_422(definition)
    from ._dataset_read_access import assert_raw_dataset_access
    assert_raw_dataset_access(p, definition)
    row = workflow_drafts_repo.mark_published(store, did)
    if row is None:
        raise workflow_problem(
            "DRAFT_NOT_FOUND",
            detail=f"Bản thảo '{did}' không tìm thấy sau khi xuất bản.",
            detail_en=f"Draft '{did}' was not found after publishing.",
            resolution="Kiểm tra lại ID bản thảo.",
            resolution_en="Check the draft ID.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Xuất bản bản thảo", step_name_en="Publish draft",
            step_task="Xác minh bản thảo tồn tại.",
            step_task_en="Verify the draft exists.",
            resource_id=did,
        )
    store.audit(actor=p.username, event_type="workflow_draft.published", payload={"draft_id": did, "template_id": tid})
    return {"id": did, "status": "published", "published_at": row.get("published_at"), "published_by": p.username}


@router.post("/{tid}/validate")
async def validate_graph_endpoint(tid: str, body: ValidateBody, p: Any = Depends(current_principal)) -> dict:
    definition = {"template_id": tid, "nodes": body.nodes, "edges": body.edges, "metadata": body.metadata or {}}
    result = builder_validate_dsl(definition)
    return {"valid": result.ok, "errors": result.errors, "details": result.error_details,
            "node_count": len(body.nodes), "edge_count": len(body.edges)}


@router.post("/{tid}/dry-run")
async def dry_run_endpoint(tid: str, body: DryRunBody, p: Principal = Depends(require_permission("builder.publish"))) -> dict:
    sample = dict(body.sample_input or {})
    if body.fixtures:
        sample.setdefault("fixtures", body.fixtures)
    definition = {"template_id": tid, "nodes": body.nodes, "edges": body.edges}
    result = builder_dry_run(definition, sample_input=sample)
    payload = result.to_dict()
    payload["traces"] = payload["outputs_per_step"]
    payload["total_steps"] = payload["steps_executed"]
    return payload
