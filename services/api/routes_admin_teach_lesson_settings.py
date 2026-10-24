"""Admin API for a tenant's lesson budget ("Ngân sách bài dạy" on ``/admin/settings``,
spec teach-compose-v2 OQ-RF1-1).

  - ``GET /admin/teach-lesson-settings?tenant_id=<slug>`` — each setting: effective value,
    ``source`` (db|env|default|invalid), seed, bounds
  - ``PUT /admin/teach-lesson-settings`` — ``{tenant_id, key, value}``; ``value: null``
    removes the tenant's override (the seed applies again)

Data lives in ``runtime.teach_lesson_settings`` (per-tenant ``tenant_config`` rows); this
module is only auth + error mapping + audit, like ``routes_admin_kb_settings`` (typed value)
and ``routes_admin_notify_policy`` (target tenant from the request). Unknown key ⇒ 400
``UNKNOWN_FLAG``; wrong type / out of range ⇒ 422 ``VALIDATION_ERROR``; nothing is written.

SECURITY: deny-by-default — both routes require ``admin_flags.manage`` (platform admin,
cross-tenant). Every write emits an ``admin.teach_lesson_setting.set`` audit event (actor,
tenant, key, before/after). Mounted through ``routes_admin_flags.router``.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, StrictInt

from ..runtime import teach_lesson_settings as lesson_settings
from ..runtime.admin_settings import SettingValueError
from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["admin-teach-lesson"])

_PERM = "admin_flags.manage"
_SCOPE = dict(scope="admin_teach_lesson_settings", phase="admin",
              phase_label="Ngân sách bài dạy", phase_label_en="Lesson budget")


def _get_store():
    from .app import get_store
    return get_store()


class TeachLessonSettingWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str
    key: str
    # Strict: the registry decides what fits; pydantic must not coerce "5" → 5. null = reset.
    value: Optional[StrictInt]


def _view(store, tenant_id: str) -> dict:
    return {"tenant_id": tenant_id, "settings": lesson_settings.list_settings(store, tenant_id)}


@router.get("/admin/teach-lesson-settings")
async def list_teach_lesson_settings(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """The tenant's lesson budget settings with their effective values and sources."""
    return _view(_get_store(), normalize_tenant_slug_or_problem(tenant_id))


@router.put("/admin/teach-lesson-settings")
@canonical_errors("UNKNOWN_FLAG", "VALIDATION_ERROR")
async def set_teach_lesson_setting(
    body: TeachLessonSettingWrite, p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """Set (or with ``value: null`` remove) one tenant override, validated and audited."""
    tenant_id = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        before, after = lesson_settings.set_setting(store, tenant_id, body.key, body.value)
    except KeyError:
        raise workflow_problem(
            "UNKNOWN_FLAG",
            detail=f"Không có cấu hình ngân sách bài dạy '{body.key}'.",
            detail_en=f"There is no lesson budget setting '{body.key}'.",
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
            resolution="Nhập giá trị trong khoảng cho phép rồi lưu lại. Chưa có gì được lưu.",
            resolution_en="Enter a value within the allowed range and save again. Nothing was saved.",
            step_name="Đặt cấu hình", step_name_en="Set setting",
            step_task="Giá trị phải là số nguyên trong khoảng cho phép.",
            step_task_en="The value must be a whole number within range.",
            field="value", resource_id=body.key, **_SCOPE,
        ) from None
    store.audit(event_type="admin.teach_lesson_setting.set", actor=p.username,
                tenant_id=tenant_id,
                payload={"tenant_id": tenant_id, "key": body.key, "before": before["value"],
                         "before_source": before["source"], "after": after["value"],
                         "after_source": after["source"]})
    return _view(store, tenant_id)
