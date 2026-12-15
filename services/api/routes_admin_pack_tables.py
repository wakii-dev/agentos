"""Admin API for pack tables — "Bảng tra cứu" on ``/admin/reference-tables`` (factory S1e
TD-1976).

  - ``GET  /admin/pack-tables?tenant_id=<slug>`` — editable tables of the target tenant
    (newest version, owning pack, row count); delegated editors default to their own tenant
  - ``GET  /admin/pack-tables/{name}?tenant_id=<slug>`` — the newest version (columns +
    rows), its version history and the workflows whose current version binds it
    (``stale`` = bound to an older version)
  - ``POST /admin/pack-tables/{name}/versions`` — ``{tenant_id, base_version, rows}`` ⇒ a
    NEW version (patch bump), validated by the one table rule, audited
    (``pack_table.version_created``); every stale bound workflow is flagged for
    re-publish (an upgrade proposal). Never an in-place edit.

Data + rules live in ``runtime.workforce_seed.pack_tables_admin``; this module is only
auth + error mapping (the shape of ``routes_admin_intent_settings``). Unknown table or
refused rows ⇒ 422 ``VALIDATION_ERROR``; a stale ``base_version`` or unchanged rows ⇒
409 ``RESOURCE_CONFLICT``; nothing is written in either case.

SECURITY: deny-by-default — ``admin_flags.manage`` allows cross-tenant access.
Other callers must hold an edit role on the table in their own tenant. Rows are checked
for person-like cells. Mounted through ``routes_admin_flags.router``.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ._admin_helpers import normalize_tenant_slug_or_problem
from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from .auth import Principal, current_principal, tenant_of
from .authz_evaluator import authorize
from .errors import canonical_errors, permission_denied, workflow_problem

router = APIRouter(tags=["admin-pack-tables"])

_PERM = "admin_flags.manage"
PACK_TABLE_EDIT_CAPABILITY = "pack_tables.edit"
_SCOPE = dict(scope="admin_pack_tables", phase="admin",
              phase_label="Bảng tra cứu", phase_label_en="Reference tables")


def _get_store():
    from .app import get_store
    return get_store()


def _admin():
    from ..runtime.workforce_seed import pack_tables_admin
    return pack_tables_admin


def _table_scope(p: Principal, tenant_id: str | None) -> tuple[str, frozenset[str] | None]:
    if authorize(p, _PERM).allow:
        return normalize_tenant_slug_or_problem(tenant_id or ""), None
    if p.is_service or not p.roles:
        raise permission_denied(PACK_TABLE_EDIT_CAPABILITY)
    own = tenant_of(p)
    if tenant_id is not None and tenant_id != own:
        raise permission_denied(PACK_TABLE_EDIT_CAPABILITY)
    return own, frozenset(p.roles)


def can_edit_pack_tables(p: Principal) -> bool:
    """Profile capability for holders of an edit role in their own tenant."""
    return bool(
        not p.is_service and p.tenant_id and p.roles
        and _admin().has_editable_tables(_get_store(), p.tenant_id, frozenset(p.roles))
    )


class PackTableVersionWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str
    base_version: str = Field(min_length=5, max_length=32)
    rows: list[dict[str, Any]] = Field(min_length=1, max_length=500)


def _unknown(name: str):
    return workflow_problem(
        "VALIDATION_ERROR",
        detail=f"Không có bảng tra cứu '{name}' trong chuỗi này.",
        detail_en=f"There is no reference table '{name}' in this tenant.",
        resolution="Tải lại trang rồi chọn một bảng trong danh sách.",
        resolution_en="Reload the page and pick a table from the list.",
        step_name="Mở bảng", step_name_en="Open table",
        step_task="Chọn bảng có trong danh sách.", step_task_en="Pick a listed table.",
        field="name", resource_id=name, **_SCOPE)


def _not_owner(exc):
    return workflow_problem(
        "RESOURCE_CONFLICT",
        detail=f"Bảng '{exc.name}' do chuỗi {exc.owner_tenant} quản lý; chuỗi này giữ bản chép.",
        detail_en=f"Table '{exc.name}' is managed by tenant {exc.owner_tenant}; this tenant "
                  "holds a copy.",
        resolution=f"Sửa bảng ở chuỗi {exc.owner_tenant}; bản chép ở đây tự cập nhật. "
                   "Chưa có gì được lưu.",
        resolution_en=f"Edit the table in tenant {exc.owner_tenant}; the copy here follows. "
                      "Nothing was saved.",
        step_name="Lưu phiên bản", step_name_en="Save version",
        step_task="Sửa ở chuỗi quản lý bảng.", step_task_en="Edit in the owning tenant.",
        field="tenant_id", resource_id=exc.name, **_SCOPE)

@router.get("/admin/pack-tables")
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED")
async def list_pack_tables(
    tenant_id: str | None = Query(None, description="Target tenant slug (required for admins)"),
    p: Principal = Depends(current_principal),
) -> dict:
    """Active reference tables the principal can edit."""
    tenant, roles = _table_scope(p, tenant_id)
    tables = _admin().list_tables(_get_store(), tenant, roles=roles)
    if roles is not None and not tables:
        raise permission_denied(PACK_TABLE_EDIT_CAPABILITY)
    return {"tenant_id": tenant, "tables": tables}


@router.get("/admin/pack-tables/{name}")
@canonical_errors("VALIDATION_ERROR", "RESOURCE_CONFLICT", "PERMISSION_DENIED")
async def get_pack_table(
    name: str,
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    p: Principal = Depends(current_principal),
) -> dict:
    """The newest version, its history and the workflows bound to the table."""
    tenant, roles = _table_scope(p, tenant_id)
    admin = _admin()
    try:
        return admin.table_view(_get_store(), tenant, name, roles=roles)
    except admin.PackTableAccessDenied:
        raise permission_denied(PACK_TABLE_EDIT_CAPABILITY) from None
    except admin.PackTableNotOwner as exc:
        raise _not_owner(exc) from None
    except admin.PackTableNotFound:
        raise _unknown(name) from None


@router.post("/admin/pack-tables/{name}/versions")
@canonical_errors("VALIDATION_ERROR", "RESOURCE_CONFLICT", "PERMISSION_DENIED")
async def create_pack_table_version(
    name: str, body: PackTableVersionWrite,
    p: Principal = Depends(current_principal),
) -> dict:
    """Save the edited rows as the next version (audited; stale workflows flagged)."""
    from ..runtime.workforce_seed.pack_tables import PackTableError

    tenant, roles = _table_scope(p, body.tenant_id)
    admin = _admin()
    try:
        return admin.save_version(_get_store(), tenant, name, base_version=body.base_version,
                                  rows=body.rows, actor_sub=p.username, roles=roles)
    except admin.PackTableAccessDenied:
        raise permission_denied(PACK_TABLE_EDIT_CAPABILITY) from None
    except admin.PackTableNotOwner as exc:
        raise _not_owner(exc) from None
    except admin.PackTableNotFound:
        raise _unknown(name) from None
    except admin.PackTableConflict as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT", detail=f"Chưa lưu: {exc}.", detail_en=f"Not saved: {exc}.",
            resolution="Tải lại bảng để thấy phiên bản mới nhất rồi sửa lại. Chưa có gì được lưu.",
            resolution_en="Reload the table to see the newest version and edit again. "
                          "Nothing was saved.",
            step_name="Lưu phiên bản", step_name_en="Save version",
            step_task="Sửa trên phiên bản mới nhất và có ít nhất một thay đổi.",
            step_task_en="Edit the newest version and change at least one cell.",
            field="base_version", resource_id=name, **_SCOPE) from None
    except PackTableError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR", detail=f"Dữ liệu bảng không hợp lệ: {exc}.",
            detail_en=f"Invalid table rows: {exc}.",
            resolution="Sửa các ô được nêu (đúng kiểu cột, không ghi tên/liên hệ cá nhân) "
                       "rồi lưu lại. Chưa có gì được lưu.",
            resolution_en="Fix the cells named (right column type, no personal names or "
                          "contacts) and save again. Nothing was saved.",
            step_name="Lưu phiên bản", step_name_en="Save version",
            step_task="Mỗi ô đúng kiểu cột; bảng chỉ ghi vai trò / nhóm.",
            step_task_en="Every cell matches its column type; roles / groups only.",
            field="rows", resource_id=name, **_SCOPE) from None


@router.post("/workflows/{wf_id}/republish-latest-tables")
@canonical_errors("WORKFLOW_NOT_FOUND", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
                  "VALIDATION_ERROR")
async def republish_latest_tables(
    wf_id: str, p: Principal = Depends(require_lifecycle_permission("workflow.publish")),
) -> dict:
    """"Phát hành lại với bảng mới nhất": a NEW version of ``wf_id`` bound to the newest
    version of every pack table it uses, published through the ONE door.

    Who: exactly who may publish the workflow (``POST /workflows/{id}/publish``):
    ``workflow.publish``, the caller's OWN tenant, ``workflow.publish_wide`` for a
    department-or-wider scope, an owner stamped. A pre-publish gate refusal (e.g. a
    missing owner credential) ⇒ 409 naming the reason; nothing changed. Idempotent: a
    second call finds nothing to move (``status: unchanged``)."""
    from ..runtime.migrations.workflow_owner_backfill import missing_owner_reason
    from ..runtime.workflow_versions import PublishRefused
    from ..runtime.workforce_seed import pack_tables_republish as rp
    from ..runtime.workforce_seed.pack_tables import PackTableError
    from ._workflows_lifecycle_state import needs_approver

    store, tenant = _get_store(), tenant_of(p)
    with store._conn() as c:
        wf = store._fetchone(c, "SELECT * FROM workflows WHERE id=%s AND tenant_id=%s",
                             (wf_id, tenant))
    wf = dict(wf) if wf else None
    if not wf:
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND", detail=f"Không tìm thấy quy trình {wf_id} trong chuỗi của bạn",
            detail_en=f"Workflow {wf_id} not found in your tenant",
            resolution="Đăng nhập bằng tài khoản của chuỗi sở hữu quy trình rồi thử lại.",
            resolution_en="Sign in with an account of the workflow's tenant and retry.",
            scope="workflow", resource_id=wf_id)
    if needs_approver(wf.get("visibility")) and \
            not has_lifecycle_permission(p, "workflow.publish_wide"):
        raise workflow_problem(
            "PERMISSION_DENIED", scope="workflow", resource_id=wf_id,
            detail=f"Phát hành ở phạm vi {wf.get('visibility')} cần người duyệt "
                   "(quyền workflow.publish_wide)")
    if no_owner := missing_owner_reason(wf):
        raise workflow_problem("VALIDATION_ERROR", scope="workflow", resource_id=wf_id,
                               detail=no_owner)
    try:
        return rp.republish(store, tenant, wf_id, actor_sub=p.username)
    except rp.RepublishNotFound:
        raise workflow_problem("WORKFLOW_NOT_FOUND", detail=f"Không tìm thấy quy trình {wf_id}",
                               scope="workflow", resource_id=wf_id) from None
    except PublishRefused as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT", scope="workflow", resource_id=wf_id,
            detail=f"Chưa phát hành lại ({exc.reason}): {exc}",
            detail_en=f"Not re-published ({exc.reason}): {exc}",
            resolution="Xử lý nguyên nhân được nêu (vd gắn mã truy cập cho bước gọi hệ thống) "
                       "rồi bấm lại. Quy trình giữ nguyên trạng thái cũ.",
            resolution_en="Fix the cause named (e.g. bind the owner credential) and retry. "
                          "The workflow keeps its previous state.") from exc
    except PackTableError as exc:
        raise workflow_problem("VALIDATION_ERROR", scope="workflow", resource_id=wf_id,
                               detail=f"Không gắn lại được bảng tra cứu: {exc}") from exc
