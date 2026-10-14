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
