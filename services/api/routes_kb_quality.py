"""Chỉ số chất lượng FAQ M1–M9 (spec kb-doc-faq-lifecycle T-7, R-19, D-11).

Mounted under `routes_kb_faq_lifecycle.router` (one KB router tree; `app.py` untouched),
registered WITHOUT the ``/api`` prefix (rules §5.6). Read-only.

=====================================  ========  ======================================
``GET /kb/quality/metrics``            kb.admin  M1..M9 + exclusions, sliced
``GET /kb/quality/metrics/documents``  kb.admin  M8 (+ M9) per document, worst first, paged
``GET /kb/quality/breaches``           kb.admin  thresholds §11.3 checked now (week|document)
``GET /kb/quality/facets``             kb.admin  filter vocab: models, prompts, sources, depts
``GET /kb/quality/health``             kb.admin  reranker/embedding endpoint health (R-6)
=====================================  ========  ======================================

Department scope (v2 R-38, D-23): ``platform.admin`` reads every department and may
filter on one (``?department=``); Cấp 1 / Cấp 2 aggregate only the departments their token
gives a level in (plus categories without an owner department), via the ONE read-tab rule
``knowledge.read_scope`` (``_kb_read_scope``). Asking for a department outside that set
answers 403 ``FORBIDDEN_DEPARTMENT`` — never an empty "0 %". Gated ``kb.admin`` (the KB
admin surface): a plain ``kb.read`` user gets 403 ``PERMISSION_DENIED``.

OQ-16: a request that names no department leaves ``eval`` (golden data) out of every
total (``read_scope.DEFAULT_EXCLUDED``, echoed as ``excluded_departments``); the admin
reads it with ``?department=eval``. The "Vượt cổng" tile reads ``gate_overridden`` (R-52).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from . import _kb_db as kbdb
from . import _kb_read_scope as read_scope_http
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

#: The KB admin surface (author / lead / admin) — not every chat user (review pass 1).
READ = "kb.admin"

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)

#: Window when the caller gives none: the last 30 days.
DEFAULT_WINDOW_DAYS = 30


def _instant(value: datetime | None, fallback: datetime) -> datetime:
    if value is None:
        return fallback
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _window(since: datetime | None, until: datetime | None) -> tuple[datetime, datetime]:
    end = _instant(until, datetime.now(timezone.utc))
    start = _instant(since, end - timedelta(days=DEFAULT_WINDOW_DAYS))
    if start >= end:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "message_vi": "Khoảng thời gian không hợp lệ (since ≥ until)."})
    return start, end


def _scope(conn: Any, p: Principal, department: str | None) -> frozenset[str] | None:
    """Visible departments (``None`` = all); 403 on a department outside them."""
    return read_scope_http.scope(conn, p, department)


def _excluded(department: str | None) -> frozenset[str] | None:
    """OQ-16: no department named ⇒ ``eval`` stays out of the totals."""
    from services.runtime.knowledge.read_scope import DEFAULT_EXCLUDED

    return None if department else DEFAULT_EXCLUDED


def _filters(since: datetime | None, until: datetime | None, model_version: str | None,
             prompt_version: str | None, source_kind: str | None,
             department: str | None) -> dict[str, Any]:
    start, end = _window(since, until)
    return {"since": start, "until": end, "model_version": model_version,
            "prompt_version": prompt_version, "source_kind": source_kind,
            "department_slug": department}


_SOURCE_PATTERN = "^(TEXT|OCR|text|ocr)$"
_DEPT_PATTERN = "^[a-z0-9]+(-[a-z0-9]+)*$"


@router.get("/kb/quality/metrics")
async def quality_metrics(
    since: datetime | None = None, until: datetime | None = None,
    model_version: str | None = Query(default=None, max_length=200),
    prompt_version: str | None = Query(default=None, max_length=200),
    source_kind: str | None = Query(default=None, pattern=_SOURCE_PATTERN),
    department: str | None = Query(default=None, pattern=_DEPT_PATTERN, max_length=64),
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """M1..M9 over FAQ first decided in ``[since, until)`` (default: last 30 days)."""
    from services.runtime.knowledge import faq_quality_metrics as fqm

    filters = _filters(since, until, model_version, prompt_version, source_kind, department)
    with kbdb.kb_connection() as conn:
        visible = _scope(conn, p, department)
        excluded = _excluded(department)
        body = fqm.compute(conn, tenant_of(p), departments=visible,
                           exclude_departments=excluded, **filters)
    return {**body, "excluded_departments": sorted(excluded or ())}


@router.get("/kb/quality/metrics/documents")
async def quality_documents(
    since: datetime | None = None, until: datetime | None = None,
    model_version: str | None = Query(default=None, max_length=200),
    prompt_version: str | None = Query(default=None, max_length=200),
    source_kind: str | None = Query(default=None, pattern=_SOURCE_PATTERN),
    department: str | None = Query(default=None, pattern=_DEPT_PATTERN, max_length=64),
    min_decided: int = Query(default=0, ge=0, le=100000),
    limit: int = Query(default=50, ge=1, le=500), offset: int = Query(default=0, ge=0),
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """M8 (+ M9) per document, worst M8 first: ``{total, items, limit, offset}``."""
    from services.runtime.knowledge import faq_quality_metrics as fqm

    filters = _filters(since, until, model_version, prompt_version, source_kind, department)
    with kbdb.kb_connection() as conn:
        visible = _scope(conn, p, department)
        excluded = _excluded(department)
        page = fqm.documents(conn, tenant_of(p), departments=visible, limit=limit,
                             offset=offset, min_decided=min_decided,
                             exclude_departments=excluded, **filters)
    return {**page, "limit": limit, "offset": offset,
            "excluded_departments": sorted(excluded or ())}


@router.get("/kb/quality/breaches")
async def quality_breaches(
    period: Literal["week", "document"] = "week", today: date | None = None,
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """§11.3 thresholds checked now (read-only). ``items[].kind``: ``breach`` |
    ``not_configured`` | ``not_supported``."""
    from services.runtime.knowledge import faq_quality_metrics as fqm

    from services.runtime.knowledge.business_date import business_today

    with kbdb.kb_connection() as conn:
        day = today or business_today(conn)  # BR-08: the lifecycle's business date
        visible = _scope(conn, p, None)
        excluded = _excluded(None)
        items = fqm.check_thresholds(conn, tenant_of(p), period=period, today=day,
                                     departments=visible, exclude_departments=excluded)
    return {"period": period, "today": day.isoformat(), "items": items,
            "excluded_departments": sorted(excluded or ())}


@router.get("/kb/quality/facets")
async def quality_facets(p: Principal = Depends(require_permission(READ))) -> dict:
    """Filter dropdown values within the caller's department scope (R-20)."""
    from services.runtime.knowledge.faq_quality_facets import facets

    with kbdb.kb_connection() as conn:
        return facets(conn, tenant_of(p), departments=_scope(conn, p, None))


@router.get("/kb/quality/health")
async def quality_health(refresh: bool = False,
                         _p: Principal = Depends(require_permission(READ))) -> dict:
    """KB model-endpoint health for the Dashboard AI card (kb-learning-loop R-6).

    ``{status: ok|degraded|off|unknown, ttl_s, components: [{component, status, reason,
    http_status, backend, model, source, checked_at, last_ok_at, consecutive_failures}]}``.
    Platform state, not tenant data (no URL/host is ever included). A stale component
    is probed with one tiny fixed call; ``refresh=true`` forces it. The probe blocks on
    the network, so it runs on a worker thread, never on the event loop."""
    import asyncio

    from services.runtime.knowledge import component_health

    return await asyncio.to_thread(component_health.snapshot, refresh=refresh)


__all__ = ["router"]
