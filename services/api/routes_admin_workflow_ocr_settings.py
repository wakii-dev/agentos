"""Admin API for a tenant's workflow-OCR retention ("Ảnh OCR chứng từ" on ``/admin/settings``,
factory S2b — page images the ``read_ref`` OCR writes under ``tenants/<t>/workflow-ocr/``).

  - ``GET /admin/workflow-ocr-settings?tenant_id=<slug>`` — effective value, ``source``
    (db|default|invalid), default, bounds
  - ``PUT /admin/workflow-ocr-settings`` — ``{tenant_id, key, value}``; ``value: null`` removes
    the tenant's override (the default of 30 days applies again)

Settings: ``workflow.ocr.retention_days`` (int 1–365, default 30) and, since factory GOV2,
``workflow.artifacts.retention_days.<category>`` (int 1–3650, seed from
``config_tunables.get_artifact_retention_days``) for uploads and run outputs per retention
category of the workflow's data classes — all read by the ONE daily sweep
(``runtime.artifact_retention.expire_all``). Data in per-tenant ``tenant_config`` rows
(``runtime.artifact_retention``); this module is auth + error mapping + audit, the same
shape as ``routes_admin_intent_settings``. Unknown key ⇒ 400 ``UNKNOWN_FLAG``; wrong type /
out of range ⇒ 422 ``VALIDATION_ERROR``; nothing is written.

SECURITY: deny-by-default — both routes require ``admin_flags.manage``. Every write emits an
``admin.workflow_ocr_setting.set`` audit event (actor, tenant, key, before/after + sources).
Mounted through ``routes_admin_flags.router``.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, StrictInt

from ..runtime import artifact_retention as ocr_settings  # OCR + artifact retention (GOV2)
from ..runtime.admin_settings import SettingValueError
from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["admin-workflow-ocr-settings"])

_PERM = "admin_flags.manage"
_SCOPE = dict(scope="admin_workflow_ocr_settings", phase="admin",
              phase_label="Ảnh OCR chứng từ", phase_label_en="Workflow OCR images")


def _get_store():
    from .app import get_store
    return get_store()


class WorkflowOcrSettingWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str
    key: str
    # Strict int day count: pydantic must not coerce "30" → 30 nor true → 1. null = reset.
    value: Optional[StrictInt]


def _view(store, tenant_id: str) -> dict:
    return {"tenant_id": tenant_id, "settings": ocr_settings.list_settings(store, tenant_id)}


@router.get("/admin/workflow-ocr-settings")
async def list_workflow_ocr_settings(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """The tenant's workflow-OCR settings with their effective values and sources."""
    return _view(_get_store(), normalize_tenant_slug_or_problem(tenant_id))


@router.put("/admin/workflow-ocr-settings")
@canonical_errors("UNKNOWN_FLAG", "VALIDATION_ERROR")
async def set_workflow_ocr_setting(
    body: WorkflowOcrSettingWrite, p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """Set (or with ``value: null`` remove) one tenant override, validated and audited."""
    tenant_id = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        before, after = ocr_settings.set_setting(store, tenant_id, body.key, body.value)
    except KeyError:
        raise workflow_problem(
            "UNKNOWN_FLAG",
            detail=f"Không có cấu hình lưu giữ tệp quy trình '{body.key}'.",
            detail_en=f"There is no workflow file retention setting '{body.key}'.",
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
            resolution="Nhập số ngày nguyên trong khoảng cho phép rồi lưu lại. "
                       "Chưa có gì được lưu.",
            resolution_en="Enter a whole number of days within the allowed range and save "
                          "again. Nothing was saved.",
            step_name="Đặt cấu hình", step_name_en="Set setting",
            step_task="Giá trị phải đúng kiểu và nằm trong khoảng cho phép.",
            step_task_en="The value must have the right type and be within range.",
            field="value", resource_id=body.key, **_SCOPE,
        ) from None
    store.audit(event_type="admin.workflow_ocr_setting.set", actor=p.username,
                tenant_id=tenant_id,
                payload={"tenant_id": tenant_id, "key": body.key, "before": before["value"],
                         "before_source": before["source"], "after": after["value"],
                         "after_source": after["source"]})
    return _view(store, tenant_id)
