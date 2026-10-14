"""Durable trend rollup (D2) — materialize a period's metrics into business_outcomes.

The trend API live-computes the CURRENT period on read; this module writes a
DURABLE snapshot of a CLOSED period (e.g. yesterday) into ``business_outcomes``
so long-range history survives data retention/aggregation and stays cheap to
read. It also SNAPSHOTS the ROI assumptions used (D1) into each row's metadata,
so a historical value_usd never silently shifts when a rate changes later.

Entrypoints:
  * :func:`rollup_period` — compute + persist one tenant's snapshot for a window.
  * :func:`rollup_all_tenants` — discover active tenants and roll each up.
  * :func:`main` — CLI/cron/worker entrypoint; also importable + callable
    manually (``python -m services.runtime.metrics.rollup --period day``).

Idempotent: re-running the same (tenant, metric, period_start) DELETEs the prior
snapshot rows for that key before inserting, so a re-run overwrites rather than
duplicating.
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .catalog import MetricKey, metric_meta

logger = logging.getLogger("agentops.runtime.metrics.rollup")

_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# Which catalog metrics get a durable snapshot row per period. Scalars only
# (the percentiles + the value chain) — counts are re-derivable cheaply.
_SNAPSHOT_METRICS: dict[str, str] = {
    MetricKey.AUTOMATION_RATE.value: "automation.rate",
    MetricKey.ESCALATION_RATE.value: "escalation.rate",
    MetricKey.CYCLE_TIME_P50_SECONDS.value: "cycle_time.p50_seconds",
    MetricKey.CYCLE_TIME_P90_SECONDS.value: "cycle_time.p90_seconds",
    MetricKey.CYCLE_TIME_P95_SECONDS.value: "cycle_time.p95_seconds",
    MetricKey.CYCLE_TIME_MEAN_SECONDS.value: "cycle_time.mean_seconds",
    MetricKey.CYCLE_TIME_REDUCTION.value: "cycle_time.reduction",
    MetricKey.COST_USD.value: "cost_value.cost_usd",
    MetricKey.VALUE_USD.value: "cost_value.value_usd",
    MetricKey.NET_VALUE_USD.value: "cost_value.net_value_usd",
    MetricKey.ROI_RATIO.value: "cost_value.roi_ratio",
    MetricKey.HOURS_SAVED.value: "cost_value.hours_saved",
}


def _service(store: Any):
    from .value_service import AssumptionsProvider, ValueMetricsService
    # Defaults intentionally omitted: the rollup persists whatever the tenant has
    # configured (or marks unconfigured); the API layer supplies display defaults.
    return ValueMetricsService(store, AssumptionsProvider(store))


def _dig(summary: dict, dotted: str) -> Any:
    cur: Any = summary
    for part in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def rollup_period(store: Any, *, tenant_id: str, period_start: datetime,
                  period_end: datetime, domain_pack: str = "") -> int:
    """Compute + persist one tenant's metric snapshot for ``[start, end)``.

    Returns the number of snapshot rows written. Idempotent per
    (tenant, metric, period_start).
    """
    window = (period_start.isoformat(), period_end.isoformat())
    svc = _service(store)
    summary = svc.summary(tenant_id=tenant_id, window=window)
    assumptions = summary.get("assumptions", {})
    written = 0
    for metric_key, dotted in _SNAPSHOT_METRICS.items():
        value = _dig(summary, dotted)
        if value is None:
            continue  # don't fabricate a snapshot for an unavailable metric
        meta = metric_meta(metric_key)
        _upsert_snapshot(
            store, tenant_id=tenant_id, metric_name=metric_key,
            metric_value=float(value), unit=meta.unit,
            period_start=period_start, period_end=period_end,
            domain_pack=domain_pack, assumptions=assumptions)
        written += 1
    logger.info("rollup tenant=%s window=%s..%s rows=%d",
                tenant_id, window[0], window[1], written)
    return written


def _upsert_snapshot(store: Any, *, tenant_id: str, metric_name: str,
                     metric_value: float, unit: str, period_start: datetime,
                     period_end: datetime, domain_pack: str, assumptions: dict) -> None:
    """Delete-then-insert a snapshot row (idempotent per tenant/metric/period)."""
    now = datetime.now(_TZ).isoformat()
    metadata = json.dumps({"assumptions": assumptions, "rollup": True})
    del_sql = ("DELETE FROM business_outcomes WHERE tenant_id = %s "
               "AND metric_name = %s AND period_start = %s")
    ins_sql = ("INSERT INTO business_outcomes "
               "(tenant_id, domain_pack, metric_name, metric_value, unit, "
               "period_start, period_end, captured_at, metadata) "
               "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)")
    with store._conn() as c:
        store._exec(c, del_sql, (tenant_id, metric_name, period_start.isoformat()))
        store._exec(c, ins_sql, (tenant_id, domain_pack, metric_name, metric_value,
                                 unit, period_start.isoformat(), period_end.isoformat(),
                                 now, metadata))


def _list_active_tenants(store: Any, window: tuple[str, str]) -> list[str]:
    texpr = "COALESCE(r.tenant_id, r.inputs_json->>'chain')"
    sql = (f"SELECT DISTINCT {texpr} AS t FROM runs r "
           "WHERE r.started_at >= %s AND r.started_at < %s")
    with store._conn() as c:
        rows = store._fetchall(c, sql, (window[0], window[1]))
    return sorted({(dict(r).get("t") or "") for r in rows} - {""})


def rollup_all_tenants(store: Any, *, period_start: datetime,
                       period_end: datetime) -> dict[str, int]:
    """Roll up every tenant active in the window. Returns {tenant: rows_written}."""
    window = (period_start.isoformat(), period_end.isoformat())
    tenants = _list_active_tenants(store, window)
    out: dict[str, int] = {}
    for t in tenants:
        out[t] = rollup_period(store, tenant_id=t, period_start=period_start,
                               period_end=period_end)
    return out


def _closed_period(period: str, *, now: datetime | None = None,
                   tz: ZoneInfo = _TZ) -> tuple[datetime, datetime]:
    """Compute the most recent CLOSED period boundary in ``tz``
    (default Asia/Ho_Chi_Minh).

    ``day`` → yesterday; ``week`` → previous ISO week; ``month`` → previous month.

    config-sot P3 / B5: ``tz`` is injectable so a per-tenant reporting TZ can be
    supplied; the cross-tenant batch (``rollup_all_tenants`` via ``main``) keeps
    the default so a single closed-period boundary still covers all tenants.
    """
    n = (now or datetime.now(tz)).astimezone(tz)
    if period == "day":
        end = n.replace(hour=0, minute=0, second=0, microsecond=0)
        start = end - timedelta(days=1)
    elif period == "week":
        midnight = n.replace(hour=0, minute=0, second=0, microsecond=0)
        this_week = midnight - timedelta(days=midnight.weekday())
        start = this_week - timedelta(days=7)
        end = this_week
    elif period == "month":
        first_this = n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = first_this
        prev_last = first_this - timedelta(days=1)
        start = prev_last.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        raise ValueError("period must be day|week|month")
    return start, end


def main(argv: list[str] | None = None) -> int:
    """CLI / cron / worker entrypoint. Manually invokable.

    Example::

        python -m services.runtime.metrics.rollup --period day
        python -m services.runtime.metrics.rollup --period month --tenant fptshop
    """
    parser = argparse.ArgumentParser(description="Materialize ROI trend snapshots")
    parser.add_argument("--period", default="day", choices=["day", "week", "month"])
    parser.add_argument("--tenant", default=None,
                        help="single tenant id; default = all active tenants")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO)
    from services.api.config import get_db_url
    from services.runtime.store import Store
    store = Store(get_db_url())
    start, end = _closed_period(args.period)
    if args.tenant:
        rows = rollup_period(store, tenant_id=args.tenant,
                             period_start=start, period_end=end)
        logger.info("rollup done tenant=%s rows=%d", args.tenant, rows)
    else:
        result = rollup_all_tenants(store, period_start=start, period_end=end)
        logger.info("rollup done tenants=%d total_rows=%d",
                    len(result), sum(result.values()))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
