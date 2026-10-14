"""Deterministic graph-operation endpoint, split from the directive router."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ._teams_helpers import (
    _emit_sse,
    _get_store,
    _get_tenant_id,
    _record_audit,
    _require_session,
    check_tenant_limit,
)
from .auth import Principal, current_principal
from .error_models import ValidationIssue
from .errors import canonical_errors, workflow_problem
from .teams_draft_mutations import DraftMutationError, build_graph_operations_patch, mutate_draft

router = APIRouter()


class GraphOperationsBody(BaseModel):
    operations: list[dict]


_STRUCTURAL_OPS = frozenset(
    {"add_edge", "remove_edge", "add_agent", "remove_agent", "add_branch", "reorder", "update_config"}
)
_GRAPHOPS_LIMIT = 2000
_GRAPHOPS_WINDOW_SECONDS = 86400


@router.post("/{session_id}/graph/operations")
@canonical_errors("WORKFLOW_CONTRACT_INVALID")
async def post_graph_operations(
    session_id: str,
    body: GraphOperationsBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Apply, validate, and persist explicit graph operations in one transaction."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    structural_count = sum(
        1 for operation in body.operations
        if isinstance(operation, dict) and operation.get("type") in _STRUCTURAL_OPS
    )
    if structural_count and not check_tenant_limit(
        tenant_id, f"graphops:{session_id}", _GRAPHOPS_LIMIT, _GRAPHOPS_WINDOW_SECONDS
    ):
        raise HTTPException(429, f"graph operation limit exceeded ({_GRAPHOPS_LIMIT}/session)")

    current_graph = sess.get("current_graph")
    if not current_graph:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail="Chưa có sơ đồ quy trình để chỉnh sửa.",
            detail_en="There is no workflow graph to edit.",
            resolution="Hoàn tất bước Đề xuất đội để tạo sơ đồ quy trình trước khi chỉnh sửa.",
            resolution_en="Complete the Propose team step to create a workflow graph before editing.",
            scope="team_graph", phase="orchestrate", phase_label="Điều phối", phase_label_en="Orchestrate",
            step_name="Bước 3", step_name_en="Step 3", step_task="Sắp xếp các tác nhân và luồng xử lý.",
            step_task_en="Arrange agents and workflow steps.", resource_id=session_id,
        )

    result_holder: dict = {}
    changes: list[dict] = []

    def build_patch(fresh: dict) -> tuple[dict, list[str]]:
        patch, fields, applied = build_graph_operations_patch(fresh, body.operations)
        result_holder.update(patch)
        changes.extend(applied)
        return patch, fields

    try:
        receipt = mutate_draft(
            store, session_id, tenant_id, action="graph_operations", target="team",
            build_patch=build_patch, invalidate_trial=True,
        )
    except DraftMutationError as exc:
        # Preserve the structured GRAPH_INVALID error list (mirrors the pre-write-door
        # 422 shape). A DraftGraphInvalidError carries the per-error strings; other
        # DraftMutationError subclasses degrade to a single-issue message.
        validation_errors = getattr(exc, "validation_errors", None) or [str(exc)]
        _record_audit(
            tenant_id, session_id, p, "graph_ops_rejected", "orchestrate",
            after_state={
                "validation_errors": validation_errors,
                "op_types": [o.get("type") for o in body.operations if isinstance(o, dict)],
            },
        )
        issues = [ValidationIssue(
            code="GRAPH_INVALID", detail=str(message), pointer="/graph",
            location={"scope": "team_graph", "phase": "orchestrate", "resource_id": session_id,
                      "field": "graph", "json_pointer": "/graph"},
        ) for message in validation_errors]
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail="Sơ đồ quy trình chưa hợp lệ.",
            detail_en="The workflow graph is invalid.",
            resolution="Sửa các ràng buộc sơ đồ được liệt kê rồi lưu lại.",
            resolution_en="Correct every listed graph constraint, then save again.",
            scope="team_graph", phase="orchestrate", phase_label="Điều phối", phase_label_en="Orchestrate",
            step_name="Bước 3", step_name_en="Step 3", step_task="Sắp xếp các tác nhân và luồng xử lý.",
            step_task_en="Arrange agents and workflow steps.", resource_id=session_id, field="graph", errors=issues,
        )

    after_graph = result_holder["current_graph"]
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id,
    })
    _emit_sse(session_id, "phase_complete", {"phase": "graph_ops", "session_id": session_id})
    _record_audit(
        tenant_id, session_id, p, "graph_ops", "orchestrate",
        before_state={"graph_node_count": len(current_graph.get("nodes", []))},
        after_state={
            "op_types": [o.get("type") for o in body.operations if isinstance(o, dict)],
            "change_count": len(changes), "action_id": receipt.action_id,
        },
    )
    return {"ok": True, "data": {"applied": changes, "current_graph": after_graph}}
