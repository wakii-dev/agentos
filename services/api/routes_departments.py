"""Department catalog API (sot-closeout A1, §3 Part A).

Exposes the ``departments`` catalog that moved into Postgres as source of truth so
the FE reads departments from the DB (TeamCreation dropdown + Templates dept
filter) instead of a hardcoded list, with a ``domain`` (vertical) link so the FE
maps dept → domain from the DB instead of a substring heuristic.

  * ``GET  /departments``                 — enabled departments, any authed caller
  * ``GET  /admin/departments``           — all departments incl. disabled (admin)
  * ``POST /admin/departments``           — create a department (admin)
  * ``PUT  /admin/departments/{slug}``    — patch a department (admin)

SECURITY: ``GET /departments`` exposes catalog metadata only (any authenticated
caller). Writes are deny-by-default, gated to the ``departments.admin`` permission
(default = platform.admin, un-removable floor), and each emits an audit event from
the verified identity. Reads go through the unified sot_cache; writes invalidate it.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission
from .errors import canonical_errors, workflow_problem
from ..runtime import departments_store
from ..runtime.departments_store import (
    DepartmentConflictError, DepartmentNotFoundError, DepartmentValidationError,
)

router = APIRouter(tags=["departments"])


def _get_store():
    from .app import get_store
    return get_store()


# ── Request bodies ───────────────────────────────────────────────────────────

class CreateDepartmentBody(BaseModel):
    slug: str
    name: str
    domain: str | None = None
    domain_filters: list[str] | None = None
    icon: str | None = None
    display_order: int | None = None
    enabled: bool | None = None


class UpdateDepartmentBody(BaseModel):
    name: str | None = None
    domain: str | None = None
    domain_filters: list[str] | None = None
    icon: str | None = None
    display_order: int | None = None
    enabled: bool | None = None


# ── Public read (FE catalog) ─────────────────────────────────────────────────

@router.get("/departments")
async def list_departments(p: Principal = Depends(current_principal)) -> dict:
    """List ENABLED departments (catalog metadata) for the FE. Any authed caller."""
    items = departments_store.list_departments(enabled_only=True)
    return {"departments": items, "count": len(items)}


# ── Admin: department CRUD ───────────────────────────────────────────────────

@router.get("/admin/departments")
async def admin_list_departments(
    p: Principal = Depends(require_permission("departments.admin")),
) -> dict:
    """List ALL departments including disabled (platform admin only)."""
    items = departments_store.list_departments(enabled_only=False)
    return {"departments": items, "count": len(items)}


@router.post("/admin/departments", status_code=201)
@canonical_errors("VALIDATION_ERROR", "DEPARTMENT_EXISTS")
async def admin_create_department(
    body: CreateDepartmentBody,
    p: Principal = Depends(require_permission("departments.admin")),
) -> dict:
    """Create a department (admin). 409 on duplicate slug, 422 on a malformed
    slug / empty name."""
    try:
        created = departments_store.create_department(
            slug=body.slug, name=body.name,
            domain=body.domain or "general",
            domain_filters=body.domain_filters,
            icon=body.icon or "",
            display_order=body.display_order if body.display_order is not None else 100,
            enabled=body.enabled if body.enabled is not None else True,
        )
    except DepartmentValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR", detail=str(exc), detail_en=str(exc),
            resolution="Kiểm tra lại thông tin đơn vị rồi thử lại.",
            resolution_en="Check the department details and try again.",
            scope="departments",
        )
    except DepartmentConflictError as exc:
        raise workflow_problem(
            "DEPARTMENT_EXISTS", detail=str(exc), detail_en=str(exc),
            resolution="Chọn một mã đơn vị (slug) khác chưa được dùng.",
            resolution_en="Choose a different, unused department slug.",
            scope="departments",
        )
    _get_store().audit(
        event_type="admin.department.created", actor=p.username,
        payload={"slug": created["slug"], "domain": created["domain"]},
    )
    return created


@router.put("/admin/departments/{slug}")
@canonical_errors("VALIDATION_ERROR", "DEPARTMENT_NOT_FOUND")
async def admin_update_department(
    slug: str, body: UpdateDepartmentBody,
    p: Principal = Depends(require_permission("departments.admin")),
) -> dict:
    """Patch a department (admin). 404 if missing, 422 on bad input."""
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise workflow_problem(
            "VALIDATION_ERROR", detail="Không có trường nào để cập nhật",
            detail_en="No fields to update",
            resolution="Cung cấp ít nhất một trường để cập nhật.",
            resolution_en="Provide at least one field to update.",
            scope="departments",
        )
    try:
        updated = departments_store.update_department(slug, **fields)
    except DepartmentValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR", detail=str(exc), detail_en=str(exc),
            resolution="Kiểm tra lại thông tin đơn vị rồi thử lại.",
            resolution_en="Check the department details and try again.",
            scope="departments",
        )
    except DepartmentNotFoundError:
        raise workflow_problem(
            "DEPARTMENT_NOT_FOUND",
            detail=f"Không tìm thấy đơn vị {slug}",
            detail_en=f"Department {slug} not found",
            resolution="Kiểm tra lại mã đơn vị hoặc tải lại danh sách đơn vị.",
            resolution_en="Check the department slug or reload the department list.",
            scope="departments", resource_id=slug,
        )
    _get_store().audit(
        event_type="admin.department.updated", actor=p.username,
        payload={"slug": updated["slug"], "fields": sorted(fields.keys())},
    )
    return updated
