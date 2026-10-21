"""Tenant registry API (tenant-management-db-sot R-3).

Exposes the ``tenants`` registry (source of truth for which tenants exist + their
admin metadata) so the FE switcher reads tenants from the DB instead of a
hardcoded enum, and platform admins can manage them.

  - ``GET  /tenants``               — active tenants, any authenticated caller   [R-3]
  - ``GET  /admin/tenants``         — all tenants incl. inactive (admin only)     [R-3]
  - ``POST /admin/tenants``         — create a tenant (admin only)                [R-3]
  - ``PUT  /admin/tenants/{slug}``  — patch metadata / status (admin only)        [R-3]

SECURITY MODEL (spec §4.1): this registry is NOT the security boundary.
Request→tenant binding stays the verified JWT ``chain`` claim via
``auth.tenant_of`` (unchanged). ``GET /tenants`` exposes metadata only (slug,
name, brand, status) — safe to list. Writes are deny-by-default, gated to
``platform.admin``, and each emits an audit event from the verified identity.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission
from .errors import canonical_errors, workflow_problem
from ..runtime import tenant_registry
from ..runtime.tenant_registry import (
    TenantConflictError, TenantNotFoundError, TenantValidationError,
)

router = APIRouter(tags=["tenants"])

# config-sot P4 (§3D): the admin gate moved into the DB-overridable RBAC matrix as
# the admin-class permission ``tenants.admin`` (default = platform.admin, with
# platform.admin as an un-removable floor). The public GET /tenants stays on
# ``current_principal`` (any authed caller). Code default lives in
# ``permissions.PERMISSIONS``.


def _get_store():
    from .app import get_store
    return get_store()


# ── Request bodies ───────────────────────────────────────────────────────────

class CreateTenantBody(BaseModel):
    slug: str
    display_name: str
    sub_label: str | None = None
    logo: str | None = None
    brand_color: str | None = None


class UpdateTenantBody(BaseModel):
    display_name: str | None = None
    sub_label: str | None = None
    logo: str | None = None
    brand_color: str | None = None
    status: str | None = None
    # kb-v2-port R-19: read-side parent (child reads the parent's KB documents).
    # ``""`` clears it; the registry refuses unknown/self/cyclic/too-deep parents (422).
    parent_slug: str | None = None


# ── Public read (switcher list) ──────────────────────────────────────────────

@router.get("/tenants")
async def list_tenants(p: Principal = Depends(current_principal)) -> dict:
    """List ACTIVE tenants (metadata only) for the FE switcher. Any authenticated
    caller — the list carries no tenant data, only name/brand/status."""
    items = tenant_registry.list_tenants(active_only=True)
    return {"tenants": items, "count": len(items)}


# ── Admin CRUD ───────────────────────────────────────────────────────────────

@router.get("/admin/tenants")
async def admin_list_tenants(
    p: Principal = Depends(require_permission("tenants.admin")),
) -> dict:
    """List ALL tenants including inactive (platform admin only)."""
    items = tenant_registry.list_tenants(active_only=False)
    return {"tenants": items, "count": len(items)}


@router.post("/admin/tenants", status_code=201)
@canonical_errors("VALIDATION_ERROR", "TENANT_EXISTS")
async def admin_create_tenant(
    body: CreateTenantBody, p: Principal = Depends(require_permission("tenants.admin")),
) -> dict:
    """Create a tenant (platform admin only). 409 on duplicate slug, 422 on a
    malformed slug / empty display_name."""
    try:
        created = tenant_registry.create_tenant(
            slug=body.slug,
            display_name=body.display_name,
            sub_label=body.sub_label or "",
            logo=body.logo or "",
            brand_color=body.brand_color or "",
        )
    except TenantValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra slug (chỉ chứa chữ thường, số, dấu gạch dưới) và tên hiển thị.",
            resolution_en="Check the slug (lowercase letters, numbers, underscores only) and display name.",
            scope="admin_tenants", phase="admin",
            phase_label="Quản lý tenant", phase_label_en="Tenant management",
            step_name="Tạo tenant", step_name_en="Create tenant",
            step_task="Điền thông tin tenant hợp lệ.",
            step_task_en="Fill in valid tenant information.",
        )
    except TenantConflictError as exc:
        raise workflow_problem(
            "TENANT_EXISTS",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Chọn slug khác cho tenant mới.",
            resolution_en="Choose a different slug for the new tenant.",
            scope="admin_tenants", phase="admin",
            phase_label="Quản lý tenant", phase_label_en="Tenant management",
            step_name="Tạo tenant", step_name_en="Create tenant",
            step_task="Đặt slug duy nhất cho tenant.",
            step_task_en="Set a unique slug for the tenant.",
            field="slug",
        )
    _get_store().audit(
        event_type="admin.tenant.created", actor=p.username,
        payload={"slug": created["slug"], "display_name": created["display_name"]},
    )
    return created


@router.put("/admin/tenants/{slug}")
@canonical_errors("VALIDATION_ERROR", "TENANT_NOT_FOUND")
async def admin_update_tenant(
    slug: str, body: UpdateTenantBody,
    p: Principal = Depends(require_permission("tenants.admin")),
) -> dict:
    """Patch a tenant's metadata and/or status (platform admin only). 404 if the
    slug does not exist, 422 on a malformed slug / status / empty patch."""
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Không có trường nào để cập nhật.",
            detail_en="No fields to update.",
            resolution="Cung cấp ít nhất một trường để cập nhật.",
            resolution_en="Provide at least one field to update.",
            scope="admin_tenants", phase="admin",
            phase_label="Quản lý tenant", phase_label_en="Tenant management",
            step_name="Cập nhật tenant", step_name_en="Update tenant",
            step_task="Điền thông tin cần thay đổi.",
            step_task_en="Fill in the fields to change.",
        )
    before = None
    if "parent_slug" in fields:
        try:
            before = (tenant_registry.get_tenant(slug) or {}).get("parent_slug")
        except TenantValidationError:
            before = None  # malformed slug — update_tenant below reports it (422)
    try:
        updated = tenant_registry.update_tenant(slug, **fields)
    except TenantValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra giá trị các trường: slug, status, display_name và chuỗi cha.",
            resolution_en="Check the field values: slug, status, display_name and parent.",
            scope="admin_tenants", phase="admin",
            phase_label="Quản lý tenant", phase_label_en="Tenant management",
            step_name="Cập nhật tenant", step_name_en="Update tenant",
            step_task="Nhập giá trị hợp lệ.",
            step_task_en="Enter valid values.",
            resource_id=slug,
        )
    except TenantNotFoundError:
        raise workflow_problem(
            "TENANT_NOT_FOUND",
            detail=f"Tenant '{slug}' không tìm thấy.",
            detail_en=f"Tenant '{slug}' was not found.",
            resolution="Kiểm tra lại slug tenant.",
            resolution_en="Check the tenant slug.",
            scope="admin_tenants", phase="admin",
            phase_label="Quản lý tenant", phase_label_en="Tenant management",
            step_name="Cập nhật tenant", step_name_en="Update tenant",
            step_task="Tìm tenant cần cập nhật.",
            step_task_en="Find the tenant to update.",
            resource_id=slug,
        )
    payload: dict = {"slug": updated["slug"], "fields": sorted(fields.keys())}
    if "parent_slug" in fields:
        # Who may read whose KB changed — record the edge itself, not just the key.
        payload["parent_slug"] = {"before": before, "after": updated.get("parent_slug")}
    _get_store().audit(event_type="admin.tenant.updated", actor=p.username, payload=payload)
    return updated
