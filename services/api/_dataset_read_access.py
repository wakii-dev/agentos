"""HTTP authorization adapter for runtime-pure dataset-read detection."""
from __future__ import annotations

from typing import Any
from services.runtime.dataset_read_access import (
    AUTHORIZATION_GRANTS_KEY,
    RAW_DATASET_GRANT_ISSUER,
    RAW_DATASET_GRANT_VERSION,
    RAW_DATASET_READ_PERMISSION,
    parse_workflow_definition,
    requires_raw_dataset_read,
    strip_authorization_grants,
)
from .auth import Principal, tenant_of
from .authz_evaluator import authorize
from .errors import AppException, workflow_problem


def _raw_read_denied(detail: str, detail_en: str) -> AppException:
    return workflow_problem(
        "PERMISSION_DENIED",
        detail=detail,
        detail_en=detail_en,
        resolution="Yêu cầu quản trị viên cấp quyền datasets.raw_read cho vai trò của bạn.",
        resolution_en="Ask an administrator to grant datasets.raw_read to your role.",
        scope="dataset",
    )


def assert_raw_dataset_access(p: Principal, definition: Any) -> None:
    if requires_raw_dataset_read(definition) and not authorize(p, "datasets.raw_read").allow:
        raise _raw_read_denied(
            "Bạn không có quyền đọc dữ liệu dataset thô.",
            "You do not have permission to read raw dataset data.",
        )


def raw_dataset_grant(p: Principal, definition: Any) -> dict[str, Any] | None:
    if not requires_raw_dataset_read(definition):
        return None
    decision = authorize(p, "datasets.raw_read")
    if not decision.allow or not decision.matched_role:
        raise _raw_read_denied(
            "Không thể lưu bằng chứng cấp quyền đọc dataset thô cho vai trò hiện tại.",
            "A raw-dataset-read authorization grant cannot be persisted for the current role.",
        )
    return {
        "version": RAW_DATASET_GRANT_VERSION,
        "issuer": RAW_DATASET_GRANT_ISSUER,
        "permission": RAW_DATASET_READ_PERMISSION,
        "actor": p.username,
        "role": decision.matched_role,
        "tenant_id": tenant_of(p),
    }


def stamp_raw_dataset_grant(p: Principal, definition: dict) -> dict:
    """Replace untrusted metadata with one server-owned authorization stamp."""
    sanitized = strip_authorization_grants(definition)
    grant = raw_dataset_grant(p, sanitized)
    if grant is None:
        return sanitized
    return {**sanitized, AUTHORIZATION_GRANTS_KEY: {RAW_DATASET_READ_PERMISSION: grant}}


def assert_workflow_definition_mutable(workflow: dict, workflow_id: str) -> None:
    """Fail loudly instead of changing the semantics of a live workflow in place."""
    if workflow.get("status") != "published" and not workflow.get("has_enabled_schedule"):
        return
    raise workflow_problem(
        "RESOURCE_CONFLICT",
        detail="Không thể sửa định nghĩa của quy trình đang hoạt động hoặc đã lên lịch.",
        detail_en="An active or scheduled workflow definition cannot be edited in place.",
        resolution="Tạo hoặc sao chép bản nháp, sửa rồi xuất bản thành phiên bản mới.",
        resolution_en="Create or clone a draft, edit it, then publish a new version.",
        scope="workflow", resource_id=workflow_id, field="definition",
    )


def authorize_stored_workflow_schedule(store, workflow_id: str, p: Principal) -> dict:
    """Require a published workflow and re-stamp raw-read access before scheduling."""
    tenant_id = tenant_of(p)
    with store._conn() as connection:
        row = store._fetchone(
            connection,
            "SELECT status, definition_json FROM workflows "
            "WHERE id=%s AND tenant_id=%s FOR UPDATE",
            (workflow_id, tenant_id),
        )
        if row is None:
            raise _raw_read_denied(
                "Không thể xác minh quyền đọc dataset thô của quy trình.",
                "The workflow raw-dataset-read authorization could not be verified.",
            )
        record = store._row(row, json_cols=["definition_json"])
        # enum_values.workflows.status: v2 'active' is v3 'published' (the message
        # below already said "published" — only the literal was stale).
        if record.get("status") != "published":
            raise workflow_problem(
                "SCHEDULE_CONFLICT",
                detail="Chỉ có thể bật lịch cho quy trình đã được xuất bản.",
                detail_en="A schedule can only be enabled for a published workflow.",
                resolution="Xuất bản quy trình trước, sau đó bật lịch chạy.",
                resolution_en="Publish the workflow before enabling its schedule.",
                scope="workflow_schedule", resource_id=workflow_id,
            )
        definition = parse_workflow_definition(
            record.get("definition", record.get("definition_json")))
        stamped = stamp_raw_dataset_grant(p, definition)
        store._exec(
            connection,
            "UPDATE workflows SET definition_json=%s WHERE id=%s AND tenant_id=%s",
            (store._json(stamped), workflow_id, tenant_id),
        )
    return stamped


def assert_team_trial_raw_dataset_access(p: Principal, session: dict, graph: dict) -> None:
    assert_raw_dataset_access(p, {"current_graph": graph,
        "team_proposal": session.get("team_proposal") or {},
        "skill_specs": session.get("skill_specs") or []})
