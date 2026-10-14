"""Value / ROI metrics API — /metrics/value/* (R-06..R-09).

Read endpoints (summary / trend / breakdown / definitions) + an owner-gated
assumptions write endpoint. Every route:

  * is auth-gated (finance roles + platform.admin) — never public (R-08);
  * derives the tenant from the verified identity via ``tenant_of(p)`` — NEVER
    from a request field (R-06 hard isolation);
  * opens cross-tenant aggregation ONLY to platform.admin via an explicit
    ``?scope=all`` param; a non-admin sending it gets 403.

The compute lives in :mod:`services.runtime.metrics`; this module is a thin,
parameterized, tenant-scoped HTTP adapter.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .auth import Principal, require_permission, tenant_of
from .config import settings

logger = logging.getLogger("agentops.api.routes_metrics")

router = APIRouter(prefix="/metrics/value", tags=["metrics"])

_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# config-sot P4 (§3D): the READ / WRITE role tuples moved into the DB-overridable
# RBAC matrix. ``metrics.read`` defaults to the finance read group (R-08);
# ``metrics.write`` defaults to tax-lead + admin (owner-gated ROI assumptions,
# R-09). The code defaults live in ``permissions.PERMISSIONS`` (fail-safe fallback
# + seed) — gating is identical to the old tuples unless an admin overrides.

# Sentinel tenant marker for an admin cross-tenant (?scope=all) aggregation.
_ALL_TENANTS = "__all__"


def _get_store():
    from .app import get_store
    return get_store()


def _service():
    """Construct a tenant-agnostic ValueMetricsService over the live store.

    Defaults for the AssumptionsProvider come from central Settings (no scattered
    os.environ); a tenant's own configured values always win.
    """
    from services.runtime.metrics import AssumptionsProvider, ValueMetricsService
    store = _get_store()
    provider = AssumptionsProvider(store, defaults={
        "manual_minutes_per_step": settings.roi_manual_minutes_per_step,
        "loaded_labor_rate_usd": settings.roi_loaded_labor_rate_usd,
        "token_price_per_1k": settings.roi_token_price_per_1k_usd,
    })
    return ValueMetricsService(store, provider)


def _resolve_tenant(p: Principal, scope: str | None) -> str | None:
    """Resolve the tenant filter for this request (R-06).

    Normal path: bind to ``tenant_of(p)`` (fail-closed 403 NO_TENANT for a human
    token with no chain). ``?scope=all`` opens a cross-tenant view but ONLY for
    platform.admin; a non-admin sending it is rejected 403 (no silent downgrade).

    Returns the tenant id, or the ``_ALL_TENANTS`` sentinel for an admin all-scope
    request (callers translate that to None / no tenant predicate).
    """
    if scope == "all":
        if not p.is_admin:
            raise HTTPException(403, {"error": "FORBIDDEN_SCOPE",
                                      "message": "scope=all requires platform.admin"})
        return _ALL_TENANTS
    return tenant_of(p)


def _resolve_tz(tenant_id: str | None) -> ZoneInfo:
    """The reporting TZ for ``tenant_id`` (config-sot P3 / B5): ``tenants.timezone``
    → Asia/Ho_Chi_Minh default. The admin ``_ALL_TENANTS`` sentinel → default TZ."""
    if not tenant_id or tenant_id == _ALL_TENANTS:
        return _TZ
    from . import config as cfg
    return ZoneInfo(cfg.tenant_timezone(tenant_id))


def _parse_window(from_: str | None, to: str | None, *, default_days: int,
                  tenant_id: str | None = None) -> tuple[str, str]:
    """Validate/normalize a ``[from, to)`` window (tenant-TZ aware).

    Both bounds optional: default is the trailing ``default_days``. Raises 400 on
    an unparseable timestamp or an inverted range. config-sot P3: the implicit
    "now" + naive-timestamp tz use the tenant's reporting TZ (Asia/Ho_Chi_Minh
    default) when ``tenant_id`` is given.
    """
    tz = _resolve_tz(tenant_id)
    now = datetime.now(tz)
    try:
        end = _parse_iso(to, tz) if to else now
        start = _parse_iso(from_, tz) if from_ else (end - timedelta(days=default_days))
    except ValueError as exc:
        raise HTTPException(400, {"error": "BAD_WINDOW", "message": str(exc)})
    if start >= end:
        raise HTTPException(400, {"error": "BAD_WINDOW", "message": "from must precede to"})
    return start.isoformat(), end.isoformat()


def _parse_iso(value: str, tz: ZoneInfo = _TZ) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt


def _scoped_tenant_or_400(tenant: str | None) -> str:
    """Reject cross-tenant scope for endpoints that don't aggregate it."""
    if tenant == _ALL_TENANTS:
        raise HTTPException(400, {"error": "SCOPE_UNSUPPORTED",
                                  "message": "scope=all is not supported here"})
    return tenant  # type: ignore[return-value]


# ── R-08 read endpoints ──────────────────────────────────────────────────────
@router.get("/summary")
async def get_summary(
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
    workflow_id: str | None = Query(None),
    scope: str | None = Query(None),
    p: Principal = Depends(require_permission("metrics.read")),
) -> dict:
    """4-metric ROI summary for the window/scope (R-08)."""
    tenant = _resolve_tenant(p, scope)
    window = _parse_window(from_, to, default_days=30, tenant_id=tenant)
    svc = _service()
    if tenant == _ALL_TENANTS:
        return _all_tenants_summary(svc, window, workflow_id)
    return svc.summary(tenant_id=tenant, window=window, workflow_id=workflow_id)


@router.get("/trend")
async def get_trend(
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
    bucket: str = Query("day"),
    metric: str = Query("automation_rate"),
    workflow_id: str | None = Query(None),
    scope: str | None = Query(None),
    p: Principal = Depends(require_permission("metrics.read")),
) -> dict:
    """Time-bucketed series for one metric (R-05)."""
    tenant = _scoped_tenant_or_400(_resolve_tenant(p, scope))
    window = _parse_window(from_, to, default_days=90, tenant_id=tenant)
    try:
        return _service().trend(tenant_id=tenant, window=window, bucket=bucket,
                                metric=metric, workflow_id=workflow_id)
    except ValueError as exc:
        raise HTTPException(400, {"error": "BAD_PARAM", "message": str(exc)})


@router.get("/breakdown")
async def get_breakdown(
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
    group_by: str = Query("workflow_id"),
    scope: str | None = Query(None),
    p: Principal = Depends(require_permission("metrics.read")),
) -> dict:
    """Per-flow / per-domain breakdown sorted by net_value (R-07)."""
    tenant = _scoped_tenant_or_400(_resolve_tenant(p, scope))
    window = _parse_window(from_, to, default_days=30, tenant_id=tenant)
    try:
        return _service().breakdown(tenant_id=tenant, window=window, group_by=group_by)
    except ValueError as exc:
        raise HTTPException(400, {"error": "BAD_PARAM", "message": str(exc)})


@router.get("/definitions")
async def get_definitions(
    _p: Principal = Depends(require_permission("metrics.read")),
) -> dict:
    """Machine-readable metric definitions + catalog (R-08)."""
    return _service().definitions()


# ── R-09 assumptions write (owner-gated) ─────────────────────────────────────
class AssumptionsBody(BaseModel):
    """Tenant ROI assumptions to upsert. All fields optional — only the provided
    ones are written. ``workflow_id`` scopes ``manual_minutes_per_step`` to a
    single flow (key suffix); the others are tenant-wide."""

    manual_minutes_per_step: float | None = Field(None, ge=0)
    loaded_labor_rate_usd: float | None = Field(None, ge=0)
    token_price_per_1k: float | None = Field(None, ge=0)
    manual_cycle_time_ms: float | None = Field(None, ge=0)
    workflow_id: str | None = None


@router.put("/assumptions")
async def put_assumptions(
    body: AssumptionsBody,
    p: Principal = Depends(require_permission("metrics.write")),
) -> dict:
    """Upsert ROI assumptions for the caller's tenant (R-09).

    Writes scalar assumptions into ``tenant_config`` and an optional explicit
    ``manual_cycle_time_ms`` baseline into ``business_outcomes``. Every change
    emits an ``roi.assumptions.updated`` audit event (who changed which ROI
    assumption — required for auditability).
    """
    tenant = tenant_of(p)  # write is always single-tenant (no scope=all)
    store = _get_store()
    written: dict[str, Any] = {}

    if body.manual_minutes_per_step is not None:
        key = ("roi.manual_minutes_per_step"
               + (f".{body.workflow_id}" if body.workflow_id else ""))
        _upsert_config(store, tenant, key, body.manual_minutes_per_step)
        written[key] = body.manual_minutes_per_step
    if body.loaded_labor_rate_usd is not None:
        _upsert_config(store, tenant, "roi.loaded_labor_rate_usd", body.loaded_labor_rate_usd)
        written["roi.loaded_labor_rate_usd"] = body.loaded_labor_rate_usd
    if body.token_price_per_1k is not None:
        _upsert_config(store, tenant, "roi.token_price_per_1k", body.token_price_per_1k)
        written["roi.token_price_per_1k"] = body.token_price_per_1k
    if body.manual_cycle_time_ms is not None:
        _write_baseline(store, tenant, body.manual_cycle_time_ms, body.workflow_id)
        written["manual_cycle_time_ms"] = body.manual_cycle_time_ms

    if not written:
        raise HTTPException(400, {"error": "NO_FIELDS",
                                  "message": "provide at least one assumption to set"})

    store.audit(event_type="roi.assumptions.updated", actor=p.username,
                payload={"tenant_id": tenant, "workflow_id": body.workflow_id,
                         "changed": sorted(written.keys())})
    return {"tenant_id": tenant, "updated": written}


def _upsert_config(store: Any, tenant: str, key: str, value: float) -> None:
    """Idempotent upsert into ``tenant_config`` (parameterized; dialect-aware).

    Thin shim over the shared ``tenant_config_store.set_value`` helper so the
    upsert SQL lives in exactly one place (admin-tenant-feature-flags R-2 / DRY).
    """
    from ..runtime.tenant_config_store import set_value
    set_value(store, tenant, key, value)


def _write_baseline(store: Any, tenant: str, value_ms: float, workflow_id: str | None) -> None:
    """Append a ``manual_cycle_time_ms`` baseline row into ``business_outcomes``.

    The query layer reads the most-recent row per (tenant, workflow), so an
    append gives an audit trail of baseline edits while the latest one wins.
    """
    import json as _json
    now = _now_iso()
    meta = _json.dumps({"workflow_id": workflow_id} if workflow_id else {})
    sql = ("INSERT INTO business_outcomes "
           "(tenant_id, domain_pack, metric_name, metric_value, unit, "
           "period_start, period_end, captured_at, metadata) "
           "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)")
    with store._conn() as c:
        store._exec(c, sql, (tenant, "", "manual_cycle_time_ms", value_ms, "ms",
                             now, now, now, meta))


def _all_tenants_summary(svc: Any, window: tuple[str, str], workflow_id: str | None) -> dict:
    """Cross-tenant rollup (platform.admin, ?scope=all). Aggregates per-tenant
    summaries discovered from the runs table — never leaks one tenant into
    another's single-tenant view (that path always binds tenant_of)."""
    store = _get_store()
    tenants = _list_tenants(store, window)
    per = [svc.summary(tenant_id=t, window=window, workflow_id=workflow_id) for t in tenants]
    return {"scope": "all", "window": {"from": window[0], "to": window[1]},
            "tenant_count": len(per), "tenants": per}


def _list_tenants(store: Any, window: tuple[str, str]) -> list[str]:
    """Distinct tenant ids active in the window (admin scope=all only)."""
    texpr = "COALESCE(r.tenant_id, r.inputs_json->>'chain')"
    sql = (f"SELECT DISTINCT {texpr} AS t FROM runs r "
           "WHERE r.started_at >= %s AND r.started_at < %s")
    with store._conn() as c:
        rows = store._fetchall(c, sql, (window[0], window[1]))
    return sorted({(dict(r).get("t") or "") for r in rows} - {""})


def _now_iso() -> str:
    return datetime.now(_TZ).isoformat()
