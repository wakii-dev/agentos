"""Admin API for the SSO identity-provider list (spec v3-sso-login R-8 / T-8).

The panel "Đăng nhập SSO" on ``/admin/settings`` edits which company IdPs get a button
on ``/login``. Data lives in ``runtime.sso_provider_store`` (platform-level
``tenant_config`` row); this module is only auth + validation + audit.

  - ``GET   /admin/sso-providers``          list (enabled AND disabled) + ``source``
  - ``POST  /admin/sso-providers``          add one; the alias must exist on the realm
  - ``PATCH /admin/sso-providers/{alias}``  change label / order / enabled / tenant_hint
                                            (disable = ``{"enabled": false}``;
                                            ``{"tenant_hint": null}`` clears the code)

No delete: a provider is retired by disabling it (soft-delete, rules §5.3), which also
keeps its audit history readable.

SECURITY: deny-by-default — every route requires ``admin_flags.manage`` (the platform
config permission, ``platform.admin`` floor). The alias is pinned to
``config_infra.IDP_ALIAS_PATTERN`` before it reaches a URL. Every write emits an
``admin.sso_provider.{create,update}`` audit event with actor + before/after.

Mounted through ``routes_admin_flags.router`` (same admin-platform-config family).
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from .auth import Principal, require_permission
from .config_infra import IDP_ALIAS_PATTERN
from .errors import canonical_errors, workflow_problem
from .sso_idp_verify import IdpAliasNotOnRealm, IdpVerifyUnavailable, verify_alias_on_realm
from ..runtime import sso_provider_store as sso_store

router = APIRouter(tags=["admin-sso"])

_PERM = "admin_flags.manage"
_SCOPE = dict(scope="admin_sso", phase="admin",
              phase_label="Cấu hình đăng nhập SSO", phase_label_en="SSO sign-in settings")


def _get_store():
    from .app import get_store
    return get_store()


class SsoProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alias: str = Field(pattern=IDP_ALIAS_PATTERN)
    label: str = Field(min_length=1, max_length=sso_store.LABEL_MAX)
    enabled: bool = True
    order: int | None = Field(default=None, ge=0, le=sso_store.ORDER_MAX)
    tenant_hint: str | None = Field(default=None, pattern=sso_store.TENANT_HINT_PATTERN)


class SsoProviderPatch(BaseModel):
    """Omitted field = keep. ``tenant_hint`` is the one field where an explicit ``null``
    means something (clear the code), told apart by ``model_fields_set``."""
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, min_length=1, max_length=sso_store.LABEL_MAX)
    enabled: bool | None = None
    order: int | None = Field(default=None, ge=0, le=sso_store.ORDER_MAX)
    tenant_hint: str | None = Field(default=None, pattern=sso_store.TENANT_HINT_PATTERN)


def _verify_or_problem(alias: str) -> None:
    """Map the realm check onto canonical problems (422 not on realm · 503 unreachable)."""
    try:
        verify_alias_on_realm(alias)
    except IdpAliasNotOnRealm:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Realm Keycloak không có identity provider '{alias}'.",
            detail_en=f"The Keycloak realm has no identity provider '{alias}'.",
            resolution="Kiểm tra alias trên realm (Identity providers) rồi nhập lại.",
            resolution_en="Check the alias under the realm's Identity providers and retry.",
            step_name="Kiểm tra alias", step_name_en="Verify alias",
            step_task="Alias phải có trên realm mới lưu được.",
            step_task_en="The alias must exist on the realm before it can be saved.",
            field="alias", **_SCOPE,
        ) from None
    except IdpVerifyUnavailable:
        raise workflow_problem(
            "KEYCLOAK_UNAVAILABLE",
            detail="Không kiểm tra được alias vì Keycloak không phản hồi.",
            detail_en="The alias could not be verified: Keycloak did not respond.",
            resolution="Thử lại sau ít phút. Chưa có gì được lưu.",
            resolution_en="Try again shortly. Nothing was saved.",
            step_name="Kiểm tra alias", step_name_en="Verify alias",
            step_task="Hỏi realm Keycloak xem alias có tồn tại.",
            step_task_en="Ask the Keycloak realm whether the alias exists.",
            **_SCOPE,
        ) from None


def _audit(store, p: Principal, event: str, alias: str, before, after) -> None:
    store.audit(event_type=f"admin.sso_provider.{event}", actor=p.username,
                payload={"alias": alias, "before": before, "after": after})


@router.get("/admin/sso-providers")
async def list_sso_providers(p: Principal = Depends(require_permission(_PERM))) -> dict:
    """Every provider, ordered, with ``source`` = ``db`` (saved) or ``env`` (seed)."""
    providers, source = sso_store.list_providers(_get_store())
    return {"providers": providers, "source": source}


@router.post("/admin/sso-providers", status_code=201)
@canonical_errors("VALIDATION_ERROR", "RESOURCE_CONFLICT", "KEYCLOAK_UNAVAILABLE")
async def create_sso_provider(
    body: SsoProviderCreate, p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """Add a provider after checking its alias exists on the realm."""
    store = _get_store()
    if sso_store.get_provider(store, body.alias) is not None:
        raise _conflict(body.alias)
    await asyncio.to_thread(_verify_or_problem, body.alias)
    try:
        entry = sso_store.create_provider(store, alias=body.alias, label=body.label,
                                          enabled=body.enabled, order=body.order,
                                          tenant_hint=body.tenant_hint, actor=p.username)
    except sso_store.SsoProviderExists:
        raise _conflict(body.alias) from None
    _audit(store, p, "create", body.alias, None, entry)
    return entry


@router.patch("/admin/sso-providers/{alias}")
@canonical_errors("SSO_PROVIDER_NOT_FOUND", "VALIDATION_ERROR", "KEYCLOAK_UNAVAILABLE")
async def update_sso_provider(
    alias: str, body: SsoProviderPatch, p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """Change label / order / enabled / tenant_hint (``null`` clears it). Re-enabling
    re-checks the alias on the realm."""
    store = _get_store()
    before = sso_store.get_provider(store, alias)
    if before is None:
        raise workflow_problem(
            "SSO_PROVIDER_NOT_FOUND",
            detail=f"Không có nhà cung cấp SSO '{alias}' trong danh sách.",
            detail_en=f"No SSO provider '{alias}' in the list.",
            resolution="Tải lại danh sách rồi chọn một mục có sẵn.",
            resolution_en="Reload the list and pick an existing entry.",
            step_name="Sửa nhà cung cấp", step_name_en="Edit provider",
            step_task="Chọn nhà cung cấp có trong danh sách.",
            step_task_en="Pick a provider that is in the list.",
            resource_id=alias, **_SCOPE,
        )
    if body.enabled is True and before["enabled"] is not True:
        await asyncio.to_thread(_verify_or_problem, alias)
    tenant_hint = (body.tenant_hint if "tenant_hint" in body.model_fields_set
                   else sso_store.KEEP)
    after = sso_store.update_provider(store, alias, actor=p.username, label=body.label,
                                      enabled=body.enabled, order=body.order,
                                      tenant_hint=tenant_hint)
    _audit(store, p, "update", alias, before, after)
    return after


def _conflict(alias: str):
    return workflow_problem(
        "RESOURCE_CONFLICT",
        detail=f"Nhà cung cấp SSO '{alias}' đã có trong danh sách.",
        detail_en=f"SSO provider '{alias}' is already in the list.",
        resolution="Sửa mục có sẵn thay vì thêm mới.",
        resolution_en="Edit the existing entry instead of adding it again.",
        step_name="Thêm nhà cung cấp", step_name_en="Add provider",
        step_task="Mỗi alias chỉ xuất hiện một lần.",
        step_task_en="Each alias appears once.",
        field="alias", **_SCOPE,
    )
