"""Flow bottleneck-diagnosis API — /diagnosis/* (R-05, R-06; T-06).

Spec: ``docs/specs/flow-bottleneck-diagnosis-goals.html`` §4.5.

Thin, parameterized, tenant-scoped HTTP adapter over
:class:`services.runtime.analytics.BottleneckService`. Every route:

  * is auth-gated (finance roles + platform.admin) — never public;
  * derives the tenant from the verified identity via ``tenant_of(p)`` — NEVER
    from a request field (hard isolation); a cross-tenant read returns 0 rows,
    not a 403 existence-leak;
  * opens cross-tenant aggregation ONLY to platform.admin via ``?scope=all``.

The diagnosis compute lives in :mod:`services.runtime.analytics`; this module
only adapts identity → scope and serializes the result.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query

from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentops.api.routes_diagnosis")

router = APIRouter(prefix="/diagnosis", tags=["diagnosis"])

_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# config-sot P4 (§3D): READ/WRITE role tuples moved into the DB-overridable RBAC
# matrix. ``diagnosis.read`` = finance read group (mirror metrics.read);
# ``diagnosis.write`` = tax-lead + admin (snapshot refresh is a heavier, writing
# op). Code defaults (= the old tuples) live in ``permissions.PERMISSIONS``.

# Sentinel marker for an admin cross-tenant (?scope=all) aggregation.
_ALL_TENANTS = "__all__"

# Allowed diagnosis windows (days) — bounded so a request can't scan unboundedly.
_ALLOWED_WINDOW_DAYS = (7, 30, 90)


def _get_store():
    from .app import get_store
    return get_store()


def _service(tenant_id: str | None = None):
    """Construct a BottleneckService over the live store with central config.

    config-sot P3: the signal weights / min_sample / SLA are resolved per-tenant
    (``tenant_config`` → Settings default) so a tenant can tune its bottleneck
    diagnosis without a redeploy. ``tenant_id=None`` (admin scope=all) uses the
    Settings defaults."""
    from services.runtime.analytics import BottleneckService, SignalWeights
    from . import config as cfg
    return BottleneckService(
        _get_store(),
        weights=SignalWeights(
            wait=cfg.bottleneck_weight_wait(tenant_id),
            escalation=cfg.bottleneck_weight_escalation(tenant_id),
            retry=cfg.bottleneck_weight_retry(tenant_id),
            blocked=cfg.bottleneck_weight_blocked(tenant_id),
        ),
        min_sample=cfg.bottleneck_min_sample(tenant_id),
        pending_sla_hours=cfg.bottleneck_pending_sla_hours(tenant_id),
    )


def _resolve_tenant(p: Principal, scope: str | None) -> str | None:
    """Resolve the tenant filter (mirror routes_metrics._resolve_tenant).

    Returns the chain id, or None for an admin ``scope=all`` cross-tenant view.
    Non-admin sending ``scope=all`` is rejected 403 (no silent downgrade).
    """
    if scope == "all":
        if not p.is_admin:
            raise HTTPException(403, {"error": "FORBIDDEN_SCOPE",
                                      "message": "scope=all requires platform.admin"})
        return None
    return tenant_of(p)


def _window_for(window_days: int, tenant_id: str | None = None) -> tuple[str, str]:
    """A trailing ``[now - window_days, now)`` window (tenant-TZ aware).

    config-sot P3 / B5: the boundary is computed in the tenant's reporting TZ
    (``config.tenant_timezone`` → Asia/Ho_Chi_Minh default). ``tenant_id=None``
    (admin scope=all) uses the default TZ."""
    if window_days not in _ALLOWED_WINDOW_DAYS:
        raise HTTPException(400, {"error": "BAD_WINDOW",
                                  "message": f"window_days must be one of {_ALLOWED_WINDOW_DAYS}"})
    from . import config as cfg
    tz = ZoneInfo(cfg.tenant_timezone(tenant_id))
    now = datetime.now(tz)
    start = now - timedelta(days=window_days)
    return start.isoformat(), now.isoformat()


@router.get("/bottlenecks")
async def get_bottlenecks(
    domain: str | None = Query(None),
    window_days: int = Query(30),
    limit: int | None = Query(None, ge=1, le=100),
    scope: str | None = Query(None),
    p: Principal = Depends(require_permission("diagnosis.read")),
) -> dict:
    """Ranked bottleneck list + sample sizes for the scope (R-01..R-05)."""
    tenant = _resolve_tenant(p, scope)
    window = _window_for(window_days, tenant)
    return _service(tenant).diagnose(tenant_id=tenant, window=window, domain=domain, limit=limit)


@router.get("/bottlenecks/{ref:path}/evidence")
async def get_bottleneck_evidence(
    ref: str,
    domain: str | None = Query(None),
    window_days: int = Query(30),
    scope: str | None = Query(None),
    p: Principal = Depends(require_permission("diagnosis.read")),
) -> dict:
    """Concrete run/step/approval refs behind one bottleneck (R-05).

    404 when no bottleneck with that ref exists in scope — never leak existence
    of another tenant's bottleneck.
    """
    tenant = _resolve_tenant(p, scope)
    window = _window_for(window_days, tenant)
    result = _service(tenant).evidence_for(
        ref=ref, tenant_id=tenant, window=window, domain=domain)
    if result is None:
        raise HTTPException(404, {"error": "NOT_FOUND",
                                  "message": "no bottleneck with that ref in scope"})
    return result


@router.post("/refresh")
async def refresh_snapshot(
    domain: str | None = Query(None),
    window_days: int = Query(30),
    p: Principal = Depends(require_permission("diagnosis.write")),
) -> dict:
    """Recompute + persist the ranked snapshot for the caller's tenant (R-01).

    Snapshot refresh is always tenant-scoped to the caller's chain — there is no
    cross-tenant refresh (a cache is per-tenant). Role-gated to leads + admin.
    """
    if window_days not in _ALLOWED_WINDOW_DAYS:
        raise HTTPException(400, {"error": "BAD_WINDOW",
                                  "message": f"window_days must be one of {_ALLOWED_WINDOW_DAYS}"})
    workspace = tenant_of(p)
    return _service(workspace).refresh_snapshot(
        workspace=workspace, window_days=window_days, domain=domain)
