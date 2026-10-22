"""Admin API for the KB settings ("Kho văn bản" panel on ``/admin/settings``,
spec kb-v2-port T-16 / R-23).

  - ``GET /admin/kb-settings``        every registered KB setting: effective value,
                                       ``source`` (db|env|default|invalid), seed, bounds
  - ``PUT /admin/kb-settings/{key}``  set one override ``{"value": …}``

Data lives in ``runtime.kb_settings_store`` (platform-level ``tenant_config`` rows);
this module is only auth + error mapping + audit. Unknown key ⇒ 400 ``UNKNOWN_FLAG``
(the registry's canonical "not a registered config key"); read-only (deploy-time) key,
wrong type, out of range or a cross-field refusal ⇒ 422 ``VALIDATION_ERROR``.

SECURITY: deny-by-default — both routes require ``admin_flags.manage`` (platform config
permission, ``platform.admin`` floor), like the flags and SSO routes. Only registered
keys are ever written; secrets are not in the registry at all. Every write emits an
``admin.kb_setting.set`` audit event with actor + before/after.

Mounted through ``routes_admin_flags.router`` (same admin-platform-config family).
"""
from __future__ import annotations

from typing import Union

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StrictBool, StrictFloat, StrictInt, StrictStr

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem
from ..runtime import kb_settings_store as kb_store
from ..runtime.admin_settings import SettingValueError

router = APIRouter(tags=["admin-kb-settings"])

_PERM = "admin_flags.manage"
_SCOPE = dict(scope="admin_kb_settings", phase="admin",
              phase_label="Cấu hình kho văn bản", phase_label_en="Knowledge base settings")


def _get_store():
    from .app import get_store
    return get_store()


class KbSettingWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Strict types: the registry decides what fits; pydantic must not coerce "5" → 5.
    value: Union[StrictBool, StrictInt, StrictFloat, StrictStr]


@router.get("/admin/kb-settings")
async def list_kb_settings(p: Principal = Depends(require_permission(_PERM))) -> dict:
    """Every KB setting with its effective value and source."""
    return {"settings": kb_store.list_settings(_get_store())}


@router.put("/admin/kb-settings/{key}")
@canonical_errors("UNKNOWN_FLAG", "VALIDATION_ERROR")
async def set_kb_setting(
    key: str, body: KbSettingWrite, p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """Set one KB setting (validated against its typed definition) and audit it."""
    store = _get_store()
    try:
        before, after = kb_store.set_setting(store, key, body.value)
    except KeyError:
        raise workflow_problem(
            "UNKNOWN_FLAG",
            detail=f"Không có cấu hình kho văn bản '{key}'.",
            detail_en=f"There is no knowledge base setting '{key}'.",
            resolution="Tải lại trang rồi chọn một cấu hình trong danh sách.",
            resolution_en="Reload the page and pick a setting from the list.",
            step_name="Đặt cấu hình", step_name_en="Set setting",
            step_task="Chọn cấu hình có trong danh sách.",
            step_task_en="Pick a setting that is in the list.",
            field="key", **_SCOPE,
        ) from None
    except kb_store.SettingNotWritable:
        raise _invalid(key, "Cấu hình này chỉ đổi được khi triển khai (deploy), không sửa trên Portal.",
                       "This setting changes only with a deploy; it cannot be edited here.") from None
    except SettingValueError as exc:
        raise _invalid(key, f"Giá trị không hợp lệ: {exc}.", f"Invalid value: {exc}.") from None
    store.audit(event_type="admin.kb_setting.set", actor=p.username,
                payload={"key": key, "before": before["value"], "before_source": before["source"],
                         "after": after["value"]})
    return after


def _invalid(key: str, detail: str, detail_en: str):
    return workflow_problem(
        "VALIDATION_ERROR",
        detail=detail, detail_en=detail_en,
        resolution="Nhập giá trị trong khoảng cho phép rồi lưu lại. Chưa có gì được lưu.",
        resolution_en="Enter a value within the allowed range and save again. Nothing was saved.",
        step_name="Đặt cấu hình", step_name_en="Set setting",
        step_task="Giá trị phải đúng kiểu và nằm trong khoảng cho phép.",
        step_task_en="The value must have the right type and be within range.",
        field="value", resource_id=key, **_SCOPE,
    )
