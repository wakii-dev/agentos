"""Goal-setting & roadmap-tracking API — /goals/* (R-07..R-10; T-10, T-11).

Spec: ``docs/specs/flow-bottleneck-diagnosis-goals.html`` §4.5.

Thin, tenant-scoped HTTP adapter over
:class:`services.runtime.analytics.GoalsStore` + the value-tracking client. Every
route:

  * is auth-gated; READS open to finance roles + platform.admin, WRITES gated to
    finance.tax_lead / platform.admin;
  * derives the ``workspace`` (tenant/chain) from the verified identity via
    ``tenant_of(p)`` — NEVER from a request body. An objective is created/edited
    only within the caller's tenant; cross-tenant access returns 404.

Realized values are read from the value-tracking-roi layer via
:class:`ValueMetricsClient` (D3/D6) — this module never re-queries raw events.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .auth import Principal, require_permission, tenant_of
from .config import settings

logger = logging.getLogger("agentops.api.routes_goals")

router = APIRouter(prefix="/goals", tags=["goals"])

_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# config-sot P4 (§3D): READ/WRITE role tuples moved into the DB-overridable RBAC
# matrix. ``goals.read`` = finance read group; ``goals.write`` = tax-lead + admin.
# Code defaults (= the old tuples) live in ``permissions.PERMISSIONS``.

# Window over which "current realized" is measured for status (trailing N days).
_REALIZED_WINDOW_DAYS = 30


def _get_store():
    from .app import get_store
    return get_store()


def _goals_store():
    from services.runtime.analytics import GoalsStore
    return GoalsStore(_get_store())


def _value_client():
    """Build the value-tracking client over the same service the /metrics routes use."""
    from services.runtime.analytics.value_metrics_client import ValueMetricsClient
    from services.runtime.metrics import AssumptionsProvider, ValueMetricsService
    store = _get_store()
    provider = AssumptionsProvider(store, defaults={
        "manual_minutes_per_step": settings.roi_manual_minutes_per_step,
        "loaded_labor_rate_usd": settings.roi_loaded_labor_rate_usd,
        "token_price_per_1k": settings.roi_token_price_per_1k_usd,
    })
    return ValueMetricsClient(ValueMetricsService(store, provider))


def _tenant_tz(tenant_id: str | None) -> ZoneInfo:
    """The tenant's reporting TZ (config-sot P3 / B5) → Asia/Ho_Chi_Minh default."""
    from . import config as cfg
    return ZoneInfo(cfg.tenant_timezone(tenant_id))


def _trailing_window(days: int, tz: ZoneInfo = _TZ) -> tuple[str, str]:
    now = datetime.now(tz)
    return ((now - timedelta(days=days)).isoformat(), now.isoformat())


def _enrich(obj: dict, client) -> dict:
    """Attach current realized value + recomputed status to an objective (R-08).

    config-sot P3: the realized window + status-clock use the objective's tenant
    TZ, and the goal status tolerance is resolved per-tenant (``tenant_config`` →
    Settings default)."""
    workspace = obj.get("workspace") or None
    tz = _tenant_tz(workspace)
    window = _trailing_window(_REALIZED_WINDOW_DAYS, tz)
    realized = client.current(
        metric_key=obj["metric_key"], tenant_id=obj["workspace"],
        window=window, domain=obj["domain"] or None)
    out = dict(obj)
    out["realized_value"] = realized
    out["trackable"] = client.is_trackable(obj["metric_key"])
    if realized is not None:
        from services.runtime.analytics import compute_status
        from . import config as cfg
        gs = compute_status(
            baseline=obj["baseline_value"], target=obj["target_value"],
            realized=realized, direction=obj["direction"],
            baseline_at=obj["baseline_at"], horizon_date=obj["horizon_date"],
            at=datetime.now(tz).isoformat(),
            tolerance=cfg.goal_status_tolerance(workspace))
        out["status"] = gs.status
        out["progress_pct"] = gs.progress_pct
        out["expected_value"] = gs.expected_value
    else:
        out["progress_pct"] = None
        out["expected_value"] = None
    return out


# ── read (R-08, R-09) ────────────────────────────────────────────────────────
@router.get("")
async def list_goals(
    domain: str | None = Query(None),
    p: Principal = Depends(require_permission("goals.read")),
) -> dict:
    """Objectives for the caller's tenant + latest realized + status (R-08, R-09)."""
    workspace = tenant_of(p)
    client = _value_client()
    objectives = [
        _enrich(o, client)
        for o in _goals_store().list(workspace=workspace, domain=domain)
    ]
    return {"workspace": workspace, "domain": domain, "objectives": objectives}


@router.get("/metrics")
async def trackable_metrics(
    p: Principal = Depends(require_permission("goals.read")),
) -> dict:
    """Metric_keys an objective can track (for the create-form picker, R-07)."""
    from services.runtime.metrics import metric_meta
    client = _value_client()
    keys = client.trackable_keys()
    metrics = []
    for k in keys:
        try:
            m = metric_meta(k)
            metrics.append({"key": k, "unit": m.unit, "direction": m.direction.value,
                            "description": m.description})
        except KeyError:  # pragma: no cover - keys come from the catalog
            metrics.append({"key": k})
    return {"metrics": metrics}


@router.get("/{objective_id}/series")
async def get_series(
    objective_id: str,
    p: Principal = Depends(require_permission("goals.read")),
) -> dict:
    """Realized-vs-expected series for one objective (R-09 trajectory chart)."""
    workspace = tenant_of(p)
    store = _goals_store()
    obj = store.get(objective_id=objective_id, workspace=workspace)
    if obj is None:
        raise HTTPException(404, {"error": "NOT_FOUND", "message": "objective not found"})
    return {"objective": obj, "series": store.series(
        objective_id=objective_id, workspace=workspace)}


# ── write (R-07) ─────────────────────────────────────────────────────────────
@router.post("")
async def create_goal(
    body: dict = Body(...),
    p: Principal = Depends(require_permission("goals.write")),
) -> dict:
    """Create an objective within the caller's tenant (R-07, validated)."""
    from services.runtime.analytics import ObjectiveValidationError
    workspace = tenant_of(p)
    try:
        obj = _goals_store().create(
            workspace=workspace, created_by=p.username, payload=body)
    except ObjectiveValidationError as exc:
        raise HTTPException(400, {"error": "VALIDATION", "field": exc.field,
                                  "message": exc.message})
    return _enrich(obj, _value_client())


@router.patch("/{objective_id}")
async def update_goal(
    objective_id: str,
    body: dict = Body(...),
    p: Principal = Depends(require_permission("goals.write")),
) -> dict:
    """Edit a mutable objective in the caller's tenant (R-07)."""
    from services.runtime.analytics import ObjectiveValidationError
    workspace = tenant_of(p)
    try:
        obj = _goals_store().update(
            objective_id=objective_id, workspace=workspace, payload=body)
    except ObjectiveValidationError as exc:
        raise HTTPException(400, {"error": "VALIDATION", "field": exc.field,
                                  "message": exc.message})
    if obj is None:
        raise HTTPException(404, {"error": "NOT_FOUND", "message": "objective not found"})
    return _enrich(obj, _value_client())


@router.post("/from-bottleneck")
async def create_from_bottleneck(
    body: dict = Body(...),
    p: Principal = Depends(require_permission("goals.write")),
) -> dict:
    """Create an objective pre-filled from a diagnosed bottleneck (R-10).

    The request carries the bottleneck ``ref`` (+ kind/label) and the metric to
    improve; the resulting objective records ``bottleneck_ref`` so progress is
    narrated against the diagnosed constraint. Validation still applies.
    """
    from services.runtime.analytics import ObjectiveValidationError
    workspace = tenant_of(p)
    bottleneck_ref = body.get("bottleneck_ref")
    if not isinstance(bottleneck_ref, dict) or not bottleneck_ref.get("ref"):
        raise HTTPException(400, {"error": "VALIDATION", "field": "bottleneck_ref",
                                  "message": "bottleneck_ref with a ref is required"})
    payload = {**body, "bottleneck_ref": bottleneck_ref}
    try:
        obj = _goals_store().create(
            workspace=workspace, created_by=p.username, payload=payload)
    except ObjectiveValidationError as exc:
        raise HTTPException(400, {"error": "VALIDATION", "field": exc.field,
                                  "message": exc.message})
    return _enrich(obj, _value_client())
