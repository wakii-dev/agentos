"""Admin per-tenant feature-flags API (admin-tenant-feature-flags R-4).

Lets a ``platform.admin`` list and toggle per-tenant boolean feature flags at
runtime, stored in ``tenant_config`` and resolved per-tenant by config.py. The
first flag is ``validation.strict_output_schema`` (Item B rollout).

  - ``GET  /admin/tenant-flags?tenant_id=<slug>`` — effective flags + source       [R-4]
  - ``PUT  /admin/tenant-flags``                  — set one flag for a tenant       [R-4]

SECURITY MODEL (spec §4.2): deny-by-default — both endpoints are gated to
``platform.admin``. The admin is cross-tenant, so the TARGET tenant comes from the
request (``?tenant_id=`` / body ``tenant_id``), NOT ``tenant_of(admin)``. Writes
are whitelisted to keys in the flag registry (unknown key → 400, never an
arbitrary ``tenant_config`` write) and each emits an ``admin.flag.set`` audit
event carrying actor + target tenant + key + value. All SQL is parameterised by
the shared ``tenant_config_store`` helper.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem
from ._admin_helpers import normalize_tenant_slug_or_problem
from ..runtime.admin_flags import FEATURE_FLAGS, get_flag, parse_bool
from ..runtime.tenant_config_store import get_value, set_value

router = APIRouter(tags=["admin-flags"])

# Platform-level SSO provider list (spec v3-sso-login R-8) — same admin-platform-config
# family and permission, own module (routes_admin_sso) to keep this one focused.
from .routes_admin_sso import router as _sso_router  # noqa: E402

router.include_router(_sso_router)

# Per-tenant notify recipient policy (teach-recorded-workflow-e2e R-15, round 6 F) — same
# admin-platform-config family and permission, own module (list-valued, not a boolean flag).
from .routes_admin_notify_policy import router as _notify_policy_router  # noqa: E402

router.include_router(_notify_policy_router)

# KB settings ("Kho văn bản" panel, spec kb-v2-port T-16) — same family + permission.
from .routes_admin_kb_settings import router as _kb_settings_router  # noqa: E402

router.include_router(_kb_settings_router)

# Per-tenant lesson budget (teach-compose-v2 OQ-RF1-1) — same family + permission.
from .routes_admin_teach_lesson_settings import router as _teach_lesson_router  # noqa: E402

router.include_router(_teach_lesson_router)

# Per-tenant intent routing (TD-1964 / capability-registry R2b) — same family + permission.
from .routes_admin_intent_settings import router as _intent_settings_router  # noqa: E402

router.include_router(_intent_settings_router)

# Workflow OCR page-image retention (factory S2b) — same family + permission.
from .routes_admin_workflow_ocr_settings import router as _workflow_ocr_router  # noqa: E402

router.include_router(_workflow_ocr_router)

# Pack tables / reference masterdata (factory S1e TD-1976) — same family + permission.
from .routes_admin_pack_tables import router as _pack_tables_router  # noqa: E402

router.include_router(_pack_tables_router)

# Platform-admin auto-approval policy + log (spec approval-policy-admin) — own permission
# ``auto_approval.admin``, mounted here beside the other admin-platform routes.
from .routes_admin_auto_approval import router as _auto_approval_router  # noqa: E402

router.include_router(_auto_approval_router)

# Named FPT Chat bots per tenant (spec hr-07b R-23) — own permission ``notify.bot.admin``.
from .routes_admin_notify_bots import router as _notify_bots_router  # noqa: E402

router.include_router(_notify_bots_router)
# config-sot P4 (§3D): the admin gate moved into the DB-overridable RBAC matrix as
# the admin-class permission ``admin_flags.manage`` (default = platform.admin, with
# platform.admin as an un-removable floor — an admin can never orphan admin access).
# Code default lives in ``permissions.PERMISSIONS``.


def _get_store():
    from .app import get_store
    return get_store()


class SetFlagBody(BaseModel):
    tenant_id: str
    flag_key: str
    enabled: bool


def _normalize_tenant(tenant_id: str) -> str:
    """Validate + normalise the target tenant slug (canonical 422 on a bad slug)."""
    return normalize_tenant_slug_or_problem(tenant_id)


def _resolve_flag(store, tenant_id: str, flag) -> dict:
    """Resolve one flag's effective value + source for ``tenant_id``.

    source ∈ {tenant|env|default}: a per-tenant ``tenant_config`` override wins;
    else the env global; else the Settings default — mirroring the precedence in
    ``config.strict_output_schema`` (§4.4)."""
    raw = get_value(store, tenant_id, flag.key)
    if raw is not None:
        enabled, source = parse_bool(raw), "tenant"
    else:
        # No per-tenant override → resolvers report the env/Settings value + which
        # non-tenant layer supplied it (the env read lives in config.py, §4.4).
        enabled = flag.default_resolver()
        source = flag.default_source_resolver()
    return {
        "key": flag.key,
        "label": flag.label_i18n_key,
        "description": flag.description_i18n_key,
        "enabled": enabled,
        "source": source,
        # config-sot P3: risk marker drives the FE warning/confirmation for
        # live-action flags; security_sensitive surfaces a redaction/PII caution.
        "risk": flag.risk,
        "security_sensitive": flag.security_sensitive,
    }


@router.get("/admin/tenant-flags")
async def list_tenant_flags(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    p: Principal = Depends(require_permission("admin_flags.manage")),
) -> dict:
    """List every registered flag with its effective value + source for the given
    tenant (platform admin only). ``tenant_id`` is required — admin is cross-tenant
    so the target is explicit, never inferred from the admin's own chain."""
    norm = _normalize_tenant(tenant_id)
    store = _get_store()
    flags = [_resolve_flag(store, norm, f) for f in FEATURE_FLAGS]
    return {"tenant_id": norm, "flags": flags}


@router.put("/admin/tenant-flags")
@canonical_errors("UNKNOWN_FLAG", "VALIDATION_ERROR")
async def set_tenant_flag(
    body: SetFlagBody,
    p: Principal = Depends(require_permission("admin_flags.manage")),
) -> dict:
    """Set one flag for one tenant (platform admin only)."""
    flag = get_flag(body.flag_key)
    if flag is None:
        raise workflow_problem(
            "UNKNOWN_FLAG",
            detail=f"Feature flag '{body.flag_key}' không tồn tại.",
            detail_en=f"Feature flag '{body.flag_key}' does not exist.",
            resolution=f"Chọn flag từ danh sách hợp lệ: {sorted(f.key for f in FEATURE_FLAGS)}.",
            resolution_en=f"Select a flag from the valid list: {sorted(f.key for f in FEATURE_FLAGS)}.",
            scope="admin_flags", phase="admin",
            phase_label="Quản lý feature flags", phase_label_en="Feature flag management",
            step_name="Đặt flag", step_name_en="Set flag",
            step_task="Chọn flag hợp lệ từ registry.",
            step_task_en="Select a valid flag from the registry.",
            field="flag_key",
        )
    norm = _normalize_tenant(body.tenant_id)
    store = _get_store()
    set_value(store, norm, flag.key, "true" if body.enabled else "false")
    store.audit(
        event_type="admin.flag.set", actor=p.username,
        payload={"tenant_id": norm, "flag_key": flag.key, "enabled": body.enabled,
                 "risk": flag.risk, "security_sensitive": flag.security_sensitive},
    )
    return _resolve_flag(store, norm, flag)
