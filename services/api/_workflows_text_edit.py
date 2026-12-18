"""``GET /workflows/{wf_id}/texts`` · ``POST /workflows/{wf_id}/text-edits`` (spec
``workflow-text-edit``).

Change the DISPLAY TEXT of a published workflow by publishing a new version. The
caller sends ``[{path, text}]``; the server builds the new definition from the
version that runs, so nothing but an allowlisted text field can change
(:mod:`services.runtime.workflow_text_edit` — harness **Validation**).

Mounted like ``_workflows_publish`` / ``_workflows_update``: ``include_router``-ed into
``routes_workflows.router`` (same ``/workflows`` prefix, no ``app.py`` line).

Which definition is edited. A published workflow runs the highest real published
version (``workflow_versions.resolve_pin`` — what ``ensure_pin`` pins a new shift to),
not ``workflows.definition_json``: the live row can drift from it (read-time heal in
``GET /workflows/{id}``, the schedule route re-stamping a grant). So both routes read
that version row, and ``base_version`` is compared with it.

Same gate as Publish (R-6): ``workflow.edit`` + ``workflow.publish``,
``workflow.publish_wide`` for a wide visibility, owner-or-admin (``load_for_write``),
an owning digital employee, then ``publish_version`` + ``set_published`` in ONE
transaction that first locks the workflow row.

The raw-dataset grant inside the definition (``_authorization_grants``) is carried
unchanged: a text edit does not change what the workflow reads, so the grant stays
attributed to the person who authorised it — it is neither dropped nor re-issued in
the editor's name. That holds for BOTH rows. The new version row keeps the base
version's grant; the live row keeps ITS OWN grant (``_keeping_live_grants``), because
a scheduled firing checks the grant on the live row (``workflow.py`` scheduled start)
and the schedule route re-stamps it there only. Copying the version's grant onto the
live row would hand scheduled runs back to an earlier authoriser, or drop the grant.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from services.runtime.workflow_text_edit import (
    MAX_EDITS, MAX_TEXT_LENGTH, TextEditError, apply_edits, list_texts,
)

from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from ._workflows_lifecycle_state import (
    WorkflowNotFound, can_write, load_for_write, needs_approver, owner_of,
)
from .auth import Principal, tenant_of
from .error_models import ValidationIssue
from .errors import AppException, canonical_errors, workflow_problem

router = APIRouter()

MAX_PATH_LENGTH = 300
MAX_CHANGELOG_LENGTH = 500


class TextEdit(BaseModel):
    """One sentence to replace. Length and content rules are checked by
    ``apply_edits`` so every problem of a request is reported together."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=MAX_PATH_LENGTH)
    # Twice the content limit: a slightly long text gets the per-path 422, a huge
    # body is cut off at the edge.
    text: str = Field(max_length=MAX_TEXT_LENGTH * 2)


class TextEditsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: str = Field(min_length=1, max_length=64)
    edits: list[TextEdit] = Field(min_length=1, max_length=MAX_EDITS)
    changelog: str = Field(default="", max_length=MAX_CHANGELOG_LENGTH)


def _store():
    """Resolve the store through ``routes_workflows`` at CALL time (the seam
    ``_workflows_update`` uses)."""
    from . import routes_workflows
    return routes_workflows._get_store()


def _not_found(wf_id: str) -> AppException:
    return workflow_problem(
        "WORKFLOW_NOT_FOUND",
        detail=f"Không tìm thấy quy trình {wf_id}",
        detail_en=f"Workflow {wf_id} not found",
        resolution="Kiểm tra lại mã quy trình hoặc tải lại danh sách quy trình.",
        resolution_en="Check the workflow ID or reload the workflow list.",
        scope="workflow", resource_id=wf_id)


def _conflict(wf_id: str, detail: str, detail_en: str, resolution: str,
              resolution_en: str, field: str | None = None) -> AppException:
    return workflow_problem(
        "RESOURCE_CONFLICT", detail=detail, detail_en=detail_en, resolution=resolution,
        resolution_en=resolution_en, scope="workflow", resource_id=wf_id, field=field)


def _not_published(wf_id: str, status: str | None) -> AppException:
    return _conflict(
        wf_id,
        f"Quy trình đang ở trạng thái {status or 'không rõ'}, chưa có bản xuất bản để sửa "
        "câu chữ.",
        f"The workflow is {status or 'unknown'}; it has no published version to edit.",
        "Bản nháp sửa tại chỗ bằng PUT /workflows/{wf_id}; sửa câu chữ theo version chỉ "
        "dùng cho quy trình đang xuất bản.",
        "Edit a draft in place with PUT /workflows/{wf_id}; text edits apply to a "
        "published workflow only.")


def _keeping_live_grants(definition: dict, live: object) -> dict:
    """``definition`` for the live row: its grant block is the one the live row holds
    now (absent when the live row has none) — see the module docstring."""
    from services.runtime.dataset_read_access import AUTHORIZATION_GRANTS_KEY
    from services.runtime.workflow_versions._common import coerce_definition

    current = coerce_definition(live)
    kept = {k: v for k, v in definition.items() if k != AUTHORIZATION_GRANTS_KEY}
    if AUTHORIZATION_GRANTS_KEY in current:
        kept[AUTHORIZATION_GRANTS_KEY] = current[AUTHORIZATION_GRANTS_KEY]
    return kept


def _running_version(cur, wf_id: str) -> dict | None:
    """The version a new shift of this published workflow is pinned to, with its
    definition — ``None`` when no real publish exists."""
    from services.runtime.workflow_versions import resolve_pin
    from services.runtime.workflow_versions._common import coerce_definition, rowval

    version_id = resolve_pin(cur, wf_id)
    if not version_id:
        return None
    cur.execute("SELECT id, version, definition_json, skill_refs FROM workflow_versions "
                "WHERE id=%s", (version_id,))
    row = cur.fetchone()
    return {"id": rowval(row, "id", 0), "version": rowval(row, "version", 1),
            "definition": coerce_definition(rowval(row, "definition_json", 2)),
            "skill_refs": rowval(row, "skill_refs", 3)}


@router.get("/{wf_id}/texts")
@canonical_errors("WORKFLOW_NOT_FOUND", "RESOURCE_CONFLICT")
async def list_workflow_texts(
    wf_id: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict:
    """The editable display texts of the version that runs, as ``[{path, text}]``.

    Visibility is the one policy of ``GET /workflows/{wf_id}``
    (``_load_owned_workflow``: tenant, R-7 visibility, platform admin reads any)."""
    from . import routes_workflows
    store = _store()
    wf = routes_workflows._load_owned_workflow(
        store, wf_id, tenant_of(p), is_admin=p.is_admin, principal=p)
    if not wf:
        raise _not_found(wf_id)
    if wf.get("status") != "published":
        raise _not_published(wf_id, wf.get("status"))
    with store._conn() as c:
        with c.cursor() as cur:
            base = _running_version(cur, wf_id)
    if base is None:
        raise _not_published(wf_id, wf.get("status"))
    return {"workflow_id": wf_id, "version": base["version"],
            "texts": list_texts(base["definition"])}


def _issues(wf_id: str, exc: TextEditError) -> list[ValidationIssue]:
    return [ValidationIssue(
        code=str(problem["code"]).upper(), detail=str(problem["message"]),
        pointer=problem["path"] or None,
        location={"scope": "workflow", "resource_id": wf_id,
                  "field": problem["path"] or "edits"},
    ) for problem in exc.problems]


@router.post("/{wf_id}/text-edits", dependencies=[
    Depends(require_lifecycle_permission("workflow.publish"))])
@canonical_errors("WORKFLOW_NOT_FOUND", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
                  "VALIDATION_ERROR")
async def edit_workflow_texts(
    wf_id: str, body: TextEditsBody,
    p: Principal = Depends(require_lifecycle_permission("workflow.edit")),
) -> dict:
    """Apply text edits to the running version and publish the result as the next
    MINOR version. 409 when ``base_version`` is no longer the running one, when
    nothing changes, or when the publish gate refuses; 422 lists every bad edit.
    Nothing is written unless the whole request passes."""
    from services.runtime.migrations.workflow_owner_backfill import missing_owner_reason
    from services.runtime.workflow_versions import (
        PublishRefused, publish_version, refresh_published_examples, set_published)
    store = _store()
    actor = p.username
    try:
        row = load_for_write(store, tenant_of(p), wf_id, actor_sub=actor,
                             is_admin=p.is_admin)
    except WorkflowNotFound:
        raise _not_found(wf_id) from None
    except PermissionError as exc:
        raise workflow_problem("PERMISSION_DENIED", detail=str(exc), scope="workflow",
                               resource_id=wf_id) from None
    tenant_id = row["tenant_id"]
    if needs_approver(row.get("visibility")) and \
            not has_lifecycle_permission(p, "workflow.publish_wide"):
        raise workflow_problem("PERMISSION_DENIED", scope="workflow", resource_id=wf_id, detail=(
            f"Publish ở phạm vi {row.get('visibility')} cần người duyệt "
            "(quyền workflow.publish_wide)"))
    if no_owner := missing_owner_reason(row):
        raise _conflict(wf_id, f"Publish bị từ chối: {no_owner}",
                        "Publish refused: the workflow has no owning digital employee.",
                        "Chọn nhân viên số phụ trách quy trình rồi thử lại.",
                        "Assign an owning digital employee, then retry.")
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    try:
        with store._conn() as c:
            with c.cursor() as cur:
                # Lock the row: two edits (or an edit and a transfer) of one workflow
                # run one after the other, and the second sees the first's version.
                cur.execute("SELECT status, owner_sub, created_by, definition_json "
                            "FROM workflows "
                            "WHERE id=%s AND tenant_id IS NOT DISTINCT FROM %s FOR UPDATE",
                            (wf_id, tenant_id))
                locked = cur.fetchone()
                if locked is None:
                    raise _not_found(wf_id)
                locked = dict(locked)
                if not can_write(locked, actor, is_admin=p.is_admin):
                    raise workflow_problem(
                        "PERMISSION_DENIED", scope="workflow", resource_id=wf_id,
                        detail=f"quy trình {wf_id} thuộc {owner_of(locked) or 'không rõ'} — "
                               "chỉ chủ sở hữu hoặc quản trị viên sửa được")
                base = _running_version(cur, wf_id) \
                    if locked.get("status") == "published" else None
                if base is None:
                    raise _not_published(wf_id, locked.get("status"))
                if body.base_version != base["version"]:
                    raise _conflict(
                        wf_id,
                        f"Quy trình đang chạy version {base['version']}, không phải "
                        f"{body.base_version}.",
                        f"The workflow runs version {base['version']}, not "
                        f"{body.base_version}.",
                        "Đọc lại GET /workflows/{wf_id}/texts rồi gửi lại với base_version "
                        "mới.",
                        "Read GET /workflows/{wf_id}/texts again and resend with the new "
                        "base_version.", field="base_version")
                try:
                    definition, changes = apply_edits(
                        base["definition"], [e.model_dump() for e in body.edits])
                except TextEditError as exc:
                    raise workflow_problem(
                        "VALIDATION_ERROR", scope="workflow", resource_id=wf_id,
                        field="edits", errors=_issues(wf_id, exc),
                        detail=f"Có {len(exc.problems)} câu sửa không hợp lệ.",
                        detail_en=f"{len(exc.problems)} edit(s) are invalid.",
                        resolution="Sửa từng mục được liệt kê rồi gửi lại.",
                        resolution_en="Fix every listed item, then resend.") from None
                if not changes:
                    raise _conflict(
                        wf_id, "Không có gì thay đổi: mọi câu sửa giống hệt câu đang chạy.",
                        "Nothing changed: every edit equals the current text.",
                        "Chỉ gửi những câu thực sự khác.", "Send only texts that differ.",
                        field="edits")
                changelog = body.changelog.strip() or f"sửa câu chữ: {len(changes)} chỗ"
                out = publish_version(
                    cur, wf_id, definition, published_by=actor, changelog=changelog,
                    tenant_id=tenant_id, skill_refs=base["skill_refs"])
                published = set_published(  # registry R-2: the ONE door to 'published'
                    cur, wf_id, tenant_id=tenant_id, version_id=out["version_id"],
                    version=out["version"], actor=actor, source="text_edit",
                    definition=_keeping_live_grants(definition, locked["definition_json"]),
                    published_at=now)
    except PublishRefused as exc:
        raise _conflict(wf_id, f"Publish bị từ chối ({exc.reason}): {exc}",
                        f"Publish refused ({exc.reason}).",
                        "Xử lý lý do nêu trên rồi thử lại; quy trình giữ nguyên version cũ.",
                        "Resolve the stated reason and retry; the workflow keeps its "
                        "version.") from exc
    refresh_published_examples(published, store._conn)
    store.audit(event_type="workflow.text_edited", actor=actor, tenant_id=tenant_id or "",
                payload={"workflow_id": wf_id, "base_version_id": base["id"],
                         "base_version": base["version"],
                         "new_version_id": out["version_id"], "new_version": out["version"],
                         "changes": changes})
    return {"workflow_id": wf_id, "status": "published", "version": out["version"],
            "version_id": out["version_id"], "definition_hash": out["definition_hash"],
            "changed": changes}


__all__ = ["TextEdit", "TextEditsBody", "edit_workflow_texts", "list_workflow_texts", "router"]
