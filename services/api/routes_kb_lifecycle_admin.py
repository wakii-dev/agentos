"""Cấu hình vòng đời KB: mã lý do huỷ, ngưỡng, SLA (spec kb-doc-faq-lifecycle D-7, D-15,
R-4) — the Portal admin screens' backend.

Mounted under ``routes_kb_faq_lifecycle.router`` (one KB router tree; ``app.py``
untouched), registered WITHOUT the ``/api`` prefix (rules §5.6).

=================================================  =========  ===========================
``GET  /kb/admin/cancel-reasons``                  kb.admin   shared defaults + own codes
``POST /kb/admin/cancel-reasons``                  kb.config  own code / override (by code)
``PATCH /kb/admin/cancel-reasons/{id}``            kb.config  label · flags · ord · status
``GET  /kb/admin/quality-thresholds``              kb.admin   §11.3 thresholds
``POST /kb/admin/quality-thresholds``              kb.config  own / override (by key)
``PATCH /kb/admin/quality-thresholds/{id}``        kb.config  ratio · min count · status
``GET  /kb/admin/lifecycle-settings``              kb.admin   SLA · notice · job · AI recipients
``PUT  /kb/admin/lifecycle-settings/{key}``        kb.config  own value (validated by key)
=================================================  =========  ===========================

Reads stay on ``kb.admin``; WRITES need ``kb.config`` (platform.admin only — D-15: a
platform admin who may not decide on an FAQ still configures, while Cấp 1 / Cấp 2 may
not reshape their own path). Same write key as the approval-chain configuration
(``/kb/approval/stages``). Department membership is NOT configured here: who is Cấp 1 /
Cấp 2 of which department comes from the identity provider (ADR-0097 — the former
``/kb/admin/department-members`` routes are removed; ``GET /kb/me/permissions`` shows a
person what the token grants). A shared default row is read-only here (409 ``ROW_IS_SHARED``
with the remedy: write the same key to create this unit's override). Every write is
committed, then audited in ``audit_events`` (``kb.<catalogue>.write``) like every KB
admin write. Envelope: ``{error, message_vi}``; 422 ``VALIDATION_ERROR``, 404 ``*_NOT_FOUND``,
409 ``ROW_IS_SHARED``.
"""
from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from . import _kb_lifecycle_admin_db as cfg
from ._kb_faq_http import unwrap_validation
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)
ADMIN = "kb.admin"
#: Writes = lifecycle configuration: platform.admin only (review pass 1 decision 1 —
#: kb.author / kb.lead hold kb.admin and must not shape their own approval path).
CONFIG = "kb.config"


class ReasonBody(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=200)
    counts_for_ai: bool = True
    ocr_only: bool = False
    requires_note: bool = False
    ord: int = Field(default=0, ge=0, le=100_000)
    status: str = Field(default="active", max_length=20)


class ReasonPatch(BaseModel):
    label: str | None = Field(default=None, max_length=200)
    counts_for_ai: bool | None = None
    ocr_only: bool | None = None
    requires_note: bool | None = None
    ord: int | None = Field(default=None, ge=0, le=100_000)
    status: str | None = Field(default=None, max_length=20)


class ThresholdBody(BaseModel):
    metric: str = Field(..., max_length=20)
    period: str = Field(..., max_length=20)
    max_ratio: float
    min_count: int = Field(default=0, ge=0)
    department_slug: str | None = Field(default=None, max_length=80)
    status: str = Field(default="active", max_length=20)


class ThresholdPatch(BaseModel):
    max_ratio: float | None = None
    min_count: int | None = Field(default=None, ge=0)
    status: str | None = Field(default=None, max_length=20)


class SettingBody(BaseModel):
    value: Any
    department_slug: str | None = Field(default=None, max_length=80)


def _not_found(what: str, row_id: Any) -> HTTPException:
    return HTTPException(404, {"error": f"{what.upper()}_NOT_FOUND",
                               "message_vi": f"Không tìm thấy mục #{row_id} trong đơn vị này."})


def _shared(row: dict[str, Any]) -> HTTPException:
    return HTTPException(409, {
        "error": "ROW_IS_SHARED",
        "message_vi": "Đây là giá trị mặc định dùng chung — không sửa trực tiếp. Hãy tạo "
                      "giá trị riêng của đơn vị (gửi lại cùng mã) để ghi đè.",
        "row": {k: row.get(k) for k in ("id", "code", "metric", "period", "key")
                if row.get(k) is not None}})


def _write(p: Principal, event: str, call: Callable[[Any, str], dict | None],
           *, missing: tuple[str, Any] | None = None) -> dict:
    """Run one config write in a transaction, then audit it (after the commit, the
    approval-chain write's order). ``None`` from ``call`` ⇒ 404."""
    from . import _kb_docs_db as kbdocs

    tenant_id = tenant_of(p)
    try:
        with kbdb.kb_connection() as conn:
            row = call(conn, tenant_id)
    except cfg.ConfigConflict as exc:
        raise HTTPException(409, {"error": exc.code, "message_vi": str(exc)})
    except ValueError as exc:
        raise unwrap_validation(exc)
    if row is None:
        raise _not_found(*(missing or ("row", "?")))
    kbdocs.audit_admin_write(tenant_id, p.username, event,
                             {k: (str(v) if k in ("created_at", "updated_at") else v)
                              for k, v in row.items()})
    return row


def _read(p: Principal, call: Callable[[Any, str], Any]) -> Any:
    with kbdb.kb_connection() as conn:
        return call(conn, tenant_of(p))


def _own_or_shared(getter, p: Principal, row_id: int, what: str) -> None:
    """404 when invisible, 409 when it is a shared default (read-only here)."""
    row = _read(p, lambda conn, t: getter(conn, t, row_id))
    if row is None:
        raise _not_found(what, row_id)
    if row["shared"]:
        raise _shared(row)


# ── cancel reasons (R-7, D-7) ────────────────────────────────────────────────


@router.get("/kb/admin/cancel-reasons")
async def list_reasons(include_archived: bool = False,
                       p: Principal = Depends(require_permission(ADMIN))) -> dict:
    rows = _read(p, lambda conn, t: cfg.list_reasons(conn, t,
                                                     include_archived=include_archived))
    return {"reasons": rows, "total": len(rows), "statuses": list(cfg.ROW_STATUSES),
            "seeded_codes": list(cfg.SEEDED_REASON_CODES), "always_active": cfg.OTHER_REASON}


@router.post("/kb/admin/cancel-reasons")
async def put_reason(body: ReasonBody,
                     p: Principal = Depends(require_permission(CONFIG))) -> dict:
    """This unit's code — or its override of a shared default with the same ``code``
    (disable a default for this unit = ``status: archived``; ``KHAC`` never)."""
    return _write(p, "kb.cancel_reason.write", lambda conn, t: cfg.upsert_reason(
        conn, t, code=body.code, label=body.label, actor=p.username,
        counts_for_ai=body.counts_for_ai, ocr_only=body.ocr_only,
        requires_note=body.requires_note, ord_=body.ord, status=body.status))


@router.patch("/kb/admin/cancel-reasons/{reason_id}")
async def patch_reason(reason_id: int, body: ReasonPatch,
                       p: Principal = Depends(require_permission(CONFIG))) -> dict:
    """Patch an own row; the ``code`` is immutable (cancelled FAQ already carry it)."""
    _own_or_shared(cfg.get_reason, p, reason_id, "reason")
    return _write(p, "kb.cancel_reason.write", lambda conn, t: cfg.update_reason(
        conn, t, reason_id, actor=p.username, **body.model_dump()),
        missing=("reason", reason_id))


# ── quality thresholds (R-19) ────────────────────────────────────────────────


@router.get("/kb/admin/quality-thresholds")
async def list_thresholds(include_archived: bool = False,
                          p: Principal = Depends(require_permission(ADMIN))) -> dict:
    rows = _read(p, lambda conn, t: cfg.list_thresholds(conn, t,
                                                        include_archived=include_archived))
    return {"thresholds": rows, "total": len(rows),
            "periods": list(cfg.THRESHOLD_PERIODS), "metric_pattern": cfg.METRIC_PATTERN}


@router.post("/kb/admin/quality-thresholds")
async def put_threshold(body: ThresholdBody,
                        p: Principal = Depends(require_permission(CONFIG))) -> dict:
    return _write(p, "kb.quality_threshold.write", lambda conn, t: cfg.upsert_threshold(
        conn, t, metric=body.metric, period=body.period, max_ratio=body.max_ratio,
        min_count=body.min_count, actor=p.username,
        department_slug_value=body.department_slug, status=body.status))


@router.patch("/kb/admin/quality-thresholds/{threshold_id}")
async def patch_threshold(threshold_id: int, body: ThresholdPatch,
                          p: Principal = Depends(require_permission(CONFIG))) -> dict:
    _own_or_shared(cfg.get_threshold, p, threshold_id, "threshold")
    return _write(p, "kb.quality_threshold.write", lambda conn, t: cfg.update_threshold(
        conn, t, threshold_id, actor=p.username, **body.model_dump()),
        missing=("threshold", threshold_id))


# ── lifecycle settings (R-14, D-8) ───────────────────────────────────────────


@router.get("/kb/admin/lifecycle-settings")
async def list_settings(p: Principal = Depends(require_permission(ADMIN))) -> dict:
    rows = _read(p, cfg.list_settings)
    return {"settings": rows, "total": len(rows), "keys": list(cfg.SETTING_KEYS),
            "tenant_wide_keys": list(cfg.TENANT_WIDE_SETTINGS)}


@router.put("/kb/admin/lifecycle-settings/{key}")
async def put_setting(key: str, body: SettingBody,
                      p: Principal = Depends(require_permission(CONFIG))) -> dict:
    """This unit's value of one setting (validated by key: integers in range, a 5-field
    cron, an IANA time zone, a list of ≤ 50 usernames for ``ai_quality_recipients``);
    ``department_slug`` = that department only."""
    return _write(p, "kb.lifecycle_setting.write", lambda conn, t: cfg.put_setting(
        conn, t, key=key, value=body.value, actor=p.username,
        department_slug_value=body.department_slug))


__all__ = ["router"]
