"""Admin API for a tenant's intent-routing settings ("Định tuyến ý định" on
``/admin/settings``, TD-1964 / capability-registry R2b IR-R2b-1).

  - ``GET /admin/intent-settings?tenant_id=<slug>`` — each setting: effective value,
    ``source`` (db|default|invalid), default, bounds / choices
  - ``PUT /admin/intent-settings`` — ``{tenant_id, key, value}``; ``value: null`` removes
    the tenant's override (the code default applies again)

Settings: ``intent.card_language_mode`` (enum ``vi|en|bilingual``),
``intent.effectful_margin`` (float, bounded), ``intent.decision_enabled`` and
``intent.slot_model_fill`` (bool, default off — spec capability-registry T-21 / T-11), and one
``intent.derive_hosts.<name>`` row (str: host list, default none) per ``hosts_config`` name a
published workflow declares or a value is stored for (spec access-request-chat-self-service
T-17; any valid ``<name>`` is writable, e.g. before its workflow is published). Data lives in
``runtime.intent_admin_settings`` (per-tenant ``tenant_config`` rows); this module is only
auth + error mapping + audit — the same shape as ``routes_admin_teach_lesson_settings``.
Unknown key ⇒ 400 ``UNKNOWN_FLAG``; wrong type / out of range / not a mode ⇒ 422
``VALIDATION_ERROR``; nothing is written.

SECURITY: deny-by-default — both routes require ``admin_flags.manage`` (platform admin,
cross-tenant). Every write emits an ``admin.intent_setting.set`` audit event (actor,
tenant, key, before/after + sources). Mounted through ``routes_admin_flags.router``.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, StrictBool, StrictFloat, StrictInt, StrictStr

from ..runtime import intent_admin_settings as intent_settings
from ..runtime.admin_settings import SettingValueError
from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["admin-intent-settings"])

_PERM = "admin_flags.manage"
_SCOPE = dict(scope="admin_intent_settings", phase="admin",
              phase_label="Định tuyến ý định", phase_label_en="Intent routing")


def _get_store():
    from .app import get_store
    return get_store()


class IntentSettingWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str
    key: str
    # Strict: the registry decides what fits (a mode is a string, a margin a number, a
    # switch a boolean); pydantic must not coerce "0.05" → 0.05 nor true → 1. null = reset.
    value: Optional[StrictBool | StrictStr | StrictInt | StrictFloat]


def _view(store, tenant_id: str) -> dict:
    return {"tenant_id": tenant_id, "settings": intent_settings.list_settings(store, tenant_id)}


@router.get("/admin/intent-settings")
async def list_intent_settings(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """The tenant's intent-routing settings with their effective values and sources."""
    return _view(_get_store(), normalize_tenant_slug_or_problem(tenant_id))


@router.put("/admin/intent-settings")
@canonical_errors("UNKNOWN_FLAG", "VALIDATION_ERROR")
async def set_intent_setting(
    body: IntentSettingWrite, p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """Set (or with ``value: null`` remove) one tenant override, validated and audited."""
    tenant_id = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        before, after = intent_settings.set_setting(store, tenant_id, body.key, body.value)
    except KeyError:
        raise workflow_problem(
            "UNKNOWN_FLAG",
            detail=f"Không có cấu hình định tuyến ý định '{body.key}'.",
            detail_en=f"There is no intent routing setting '{body.key}'.",
            resolution="Tải lại trang rồi chọn một cấu hình trong danh sách.",
            resolution_en="Reload the page and pick a setting from the list.",
            step_name="Đặt cấu hình", step_name_en="Set setting",
            step_task="Chọn cấu hình có trong danh sách.",
            step_task_en="Pick a setting that is in the list.",
            field="key", **_SCOPE,
        ) from None
    except SettingValueError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Giá trị không hợp lệ: {exc}.", detail_en=f"Invalid value: {exc}.",
            resolution="Chọn một giá trị trong danh sách, nhập số trong khoảng cho phép, hoặc "
                       "nhập tên máy chủ dạng host hay host:port cách nhau bởi dấu phẩy, "
                       "rồi lưu lại. Chưa có gì được lưu.",
            resolution_en="Pick a listed value, enter a number within the allowed range, or "
                          "enter host names (host or host:port, comma separated), and save "
                          "again. Nothing was saved.",
            step_name="Đặt cấu hình", step_name_en="Set setting",
            step_task="Giá trị phải đúng kiểu và nằm trong khoảng cho phép.",
            step_task_en="The value must have the right type and be within range.",
            field="value", resource_id=body.key, **_SCOPE,
        ) from None
    store.audit(event_type="admin.intent_setting.set", actor=p.username,
                tenant_id=tenant_id,
                payload={"tenant_id": tenant_id, "key": body.key, "before": before["value"],
                         "before_source": before["source"], "after": after["value"],
                         "after_source": after["source"]})
    return _view(store, tenant_id)
