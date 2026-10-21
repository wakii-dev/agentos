"""RBAC permission-matrix admin API (config-sot P4, §3D).

Lets a ``platform.admin`` view and edit the per-permission allowed-role set that
backs ``auth.require_permission`` (and the inline SSE gates). The ~20 scattered
endpoint role tuples are now DB-overridable rows; the role IDENTITIES stay in code
(``auth.VALID_ROLES``).

  * ``GET  /admin/rbac-permissions``        — list every permission: current roles
                                              (DB override or code default), default
                                              roles, label, source, version.
  * ``GET  /admin/rbac-permissions/{key}``  — one permission + its version history.
  * ``PUT  /admin/rbac-permissions/{key}``  — set the allowed roles (validate ⊆
                                              VALID_ROLES + admin-floor guard;
                                              audited + versioned).
  * ``GET  /admin/roles``                   — the closed VALID_ROLES set (for the FE
                                              role picker).

SECURITY (spec §4.1 + P4 invariants): every endpoint is gated to the admin-class
permission ``rbac.admin`` (deny-by-default; ``platform.admin`` is an un-removable
floor on it so an admin can never lock all admins out — enforced by the store).
A write that names an unknown role (∉ VALID_ROLES) is rejected (422) — a typo role
that never matches could silently lock an endpoint out, and an unknown role must
not be storable. A write that would orphan ``platform.admin`` on an admin-class
permission is refused (422). Each write emits an ``admin.rbac.set`` audit event
from the verified identity + a history row (versioned by the store). All SQL is
parameterised; ``roles`` is JSONB via psycopg ``Json`` (no boolean type-mismatch
class). The matrix is NOT a tenant boundary — it maps platform-wide
permission→roles; the tenant boundary stays the verified JWT chain claim.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import VALID_ROLES, Principal, require_permission
from .errors import canonical_errors, workflow_problem
from .permissions import PERMISSIONS
from ..runtime import rbac_permissions_store as rbac_store
from ..runtime.rbac_permissions_store import RbacNotFoundError, RbacValidationError

logger = logging.getLogger("agentos.api.routes_rbac")

router = APIRouter(tags=["rbac"])


def _get_store():
    from .app import get_store
    return get_store()


class SetRolesBody(BaseModel):
    roles: list[str]


# ── Roles catalog (FE picker) ─────────────────────────────────────────────────

@router.get("/admin/roles")
async def list_roles(p: Principal = Depends(require_permission("rbac.admin"))) -> dict:
    """The closed VALID_ROLES set (sorted), for the admin role picker. Role
    identities are code-defined (never runtime-editable) — this just exposes them."""
    return {"roles": sorted(VALID_ROLES), "count": len(VALID_ROLES)}


# ── Permission matrix ─────────────────────────────────────────────────────────

@router.get("/admin/rbac-permissions")
async def list_rbac_permissions(
    p: Principal = Depends(require_permission("rbac.admin")),
) -> dict:
    """List the full matrix: per permission the current roles (DB override or code
    default), the code default, label, source ('db' | 'default') and version."""
    items = rbac_store.list_permissions()
    return {"permissions": items, "count": len(items)}


@router.get("/admin/rbac-permissions/{permission_key}")
@canonical_errors("PERMISSION_NOT_FOUND")
async def get_rbac_permission(
    permission_key: str, p: Principal = Depends(require_permission("rbac.admin")),
) -> dict:
    """One permission's current resolution + its version history (admin)."""
    if permission_key not in PERMISSIONS:
        raise workflow_problem(
            "PERMISSION_NOT_FOUND",
            detail=f"Permission '{permission_key}' không tìm thấy.",
            detail_en=f"Permission '{permission_key}' was not found.",
            resolution="Kiểm tra lại tên permission trong danh sách quyền hệ thống.",
            resolution_en="Check the permission name in the system permission list.",
            scope="admin_rbac", phase="admin",
            phase_label="Quản lý quyền", phase_label_en="Permission management",
            step_name="Xem permission", step_name_en="View permission",
            step_task="Tìm permission cần xem.",
            step_task_en="Find the permission to view.",
            resource_id=permission_key,
        )
    current = next((r for r in rbac_store.list_permissions()
                    if r["permission_key"] == permission_key), None)
    return {"permission": current, "history": rbac_store.list_history(permission_key)}


@router.put("/admin/rbac-permissions/{permission_key}")
@canonical_errors("PERMISSION_NOT_FOUND", "VALIDATION_ERROR")
async def set_rbac_permission(
    permission_key: str, body: SetRolesBody,
    p: Principal = Depends(require_permission("rbac.admin")),
) -> dict:
    """Set the allowed roles for a permission (admin). Validates roles ⊆ VALID_ROLES
    (non-empty) + the admin-floor guard, then writes (audited + versioned)."""
    try:
        updated = rbac_store.set_roles(
            permission_key, body.roles, updated_by=p.username)
    except RbacNotFoundError:
        raise workflow_problem(
            "PERMISSION_NOT_FOUND",
            detail=f"Permission '{permission_key}' không tìm thấy.",
            detail_en=f"Permission '{permission_key}' was not found.",
            resolution="Kiểm tra lại tên permission trong danh sách.",
            resolution_en="Check the permission name in the list.",
            scope="admin_rbac", phase="admin",
            phase_label="Quản lý quyền", phase_label_en="Permission management",
            step_name="Cập nhật permission", step_name_en="Update permission",
            step_task="Tìm permission cần cập nhật.",
            step_task_en="Find the permission to update.",
            resource_id=permission_key,
        )
    except RbacValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Chọn vai trò hợp lệ từ danh sách và đảm bảo platform.admin không bị xóa khỏi permission admin.",
            resolution_en="Select valid roles from the list and ensure platform.admin is not removed from admin permissions.",
            scope="admin_rbac", phase="admin",
            phase_label="Quản lý quyền", phase_label_en="Permission management",
            step_name="Cập nhật permission", step_name_en="Update permission",
            step_task="Chọn vai trò hợp lệ.",
            step_task_en="Select valid roles.",
            resource_id=permission_key, field="roles",
        )
    _get_store().audit(
        event_type="admin.rbac.set", actor=p.username,
        payload={"permission_key": permission_key, "roles": updated["roles"],
                 "version": updated.get("version")},
    )
    _warn_if_approval_chain_broken(permission_key, updated)
    return updated


def _warn_if_approval_chain_broken(permission_key: str, updated: dict) -> None:
    """R-12 (v2 port): a watched RBAC write that leaves an approval stage nobody can
    decide answers 422 WITH ``applied: true`` — the write already stands and is audited.

    A hard refusal would deadlock an admin who must fix the stage first, so the change
    stays and the response is loud. Scoped to ``approval_consistency.WATCHED_PERMISSIONS``.
    A failure of the CHECK never turns a saved write into a 500: it is logged and the
    boot pass, the next write and the gauges keep reporting.
    """
    from ..runtime.knowledge import approval_consistency as consistency

    if permission_key not in consistency.WATCHED_PERMISSIONS:
        return
    try:
        from ._kb_db import kb_connection

        with kb_connection() as conn:
            found = consistency.warnings(conn)
    except Exception as exc:  # noqa: BLE001 — the write succeeded; never 500 over the check
        logger.warning("kb approval consistency check after rbac write on %s "
                       "skipped (%s): %s", permission_key, type(exc).__name__, exc)
        return
    if not found:
        return
    logger.warning("rbac write on %s left %d approval stage(s) unactionable: %s",
                   permission_key, len(found),
                   "; ".join(f"{w['stage_key']}→{w['role']}" for w in found))
    raise workflow_problem(
        "VALIDATION_ERROR",
        detail="Đã LƯU thay đổi quyền, nhưng chuỗi phê duyệt KB hiện có bước không "
               "ai quyết được: " + " ".join(w["message_vi"] for w in found),
        detail_en="The permission change WAS SAVED, but the KB approval chain now "
                  "has a stage no role can act on: "
                  + " ".join(f"stage {w['stage_key']} needs role {w['role']} "
                             f"({w['pending']} FAQ waiting)" for w in found),
        resolution="Cấp lại quyền cho vai của bước, đổi vai của bước, hoặc gỡ bước "
                   "đó khỏi chuỗi duyệt.",
        resolution_en="Re-grant the permission to the stage's role, re-point the "
                      "stage, or retire the stage from the chain.",
        scope="admin_rbac", phase="admin",
        phase_label="Quản lý quyền", phase_label_en="Permission management",
        step_name="Cập nhật permission", step_name_en="Update permission",
        step_task="Giữ chuỗi phê duyệt KB có người quyết ở mọi bước.",
        step_task_en="Keep every KB approval stage decidable.",
        resource_id=permission_key, field="roles",
        extensions={"applied": True, "permission": updated, "warnings": found},
    )
