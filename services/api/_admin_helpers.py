"""Shared admin-route helpers.

Small, dependency-light utilities reused by more than one admin router so that
canonical error handling is not copy-pasted per route (DRY). Keep this module
free of router/store state — pure functions only.
"""

from __future__ import annotations

from ..runtime.tenant_registry import TenantValidationError, normalize_slug
from .errors import workflow_problem


def normalize_tenant_slug_or_problem(tenant_id: str) -> str:
    """Validate + normalise a target tenant slug, raising a canonical 422 problem.

    Shared by ``routes_admin_flags`` and ``routes_admin_analyzer`` (and any future
    admin route taking a ``tenant_id``) so a malformed slug always produces the same
    ``VALIDATION_ERROR`` problem+json shape instead of a legacy raw body.
    """
    try:
        return normalize_slug(tenant_id)
    except TenantValidationError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Mã tenant không hợp lệ.",
            detail_en="The tenant identifier is invalid.",
            resolution="Kiểm tra lại mã tenant và nhập một giá trị hợp lệ.",
            resolution_en="Check the tenant identifier and provide a valid value.",
            scope="admin_tenant_config", phase="admin",
            phase_label="Quản trị hệ thống", phase_label_en="System administration",
            step_name="Chọn tenant", step_name_en="Select tenant",
            step_task="Xác định tenant hợp lệ cho cấu hình này.",
            step_task_en="Identify a valid tenant for this configuration.",
            field="tenant_id",
        ) from exc


def keycloak_create_unavailable_problem():
    """503 for a Keycloak failure while creating a user (admin-users)."""
    return workflow_problem(
        "KEYCLOAK_UNAVAILABLE",
        detail="Dịch vụ quản lý người dùng không phản hồi khi tạo người dùng.",
        detail_en="The identity service did not respond while creating the user.",
        resolution="Thử lại sau. Nếu lỗi tiếp diễn, liên hệ quản trị viên hệ thống.",
        resolution_en="Try again later. If the problem continues, contact a system administrator.",
        scope="admin_users", phase="admin",
        phase_label="Quản lý người dùng", phase_label_en="User management",
        step_name="Tạo người dùng", step_name_en="Create user",
        step_task="Tạo tài khoản người dùng mới.",
        step_task_en="Create the new user account.",
    )


def chain_group_missing_problem(chain: str):
    """The realm has no ``/chains/<chain>`` group: realm drift, fail loud — never
    auto-create a tenant boundary from an admin form (provisioning owns it)."""
    return workflow_problem(
        "CONFIGURATION_REQUIRED",
        detail=f"Realm chưa có nhóm tenant /chains/{chain}; không thể gán tenant cho người dùng.",
        detail_en=f"The realm has no tenant group /chains/{chain}; the user's tenant cannot be set.",
        resolution="Chạy lại provisioning realm (infra/keycloak) để tạo nhóm tenant, rồi thử lại.",
        resolution_en="Re-run the realm provisioning (infra/keycloak) to create the tenant group, then retry.",
        scope="admin_users", phase="admin",
        phase_label="Quản lý người dùng", phase_label_en="User management",
        step_name="Tạo người dùng", step_name_en="Create user",
        step_task="Gán tenant cho người dùng mới.",
        step_task_en="Assign the new user's tenant.",
        field="chain",
    )
