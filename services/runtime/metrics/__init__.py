"""Value-tracking / ROI metrics package.

Public surface:
- ``catalog``      — the CANONICAL metric_key registry (D3). Sibling specs
  (flow-bottleneck-diagnosis-goals, enterprise-orchestration-cross-domain)
  IMPORT this registry; treat the string keys as a stable contract.
- ``ValueMetricsService`` — pure-compute, tenant-scoped metric pipeline (R-01..R-05).
- ``AssumptionsProvider`` — reads tenant_config ROI assumptions (R-04, D1).
- ``ops_metrics``  — Prometheus operational counters (R-10/R-14).
- ``rollup``       — nightly materialized snapshot writer (D2).
"""
from __future__ import annotations

from .catalog import (
    METRIC_CATALOG,
    MetricDirection,
    MetricKey,
    MetricMeta,
    metric_meta,
)
from .value_service import (
    AssumptionsProvider,
    AutomationRate,
    CostValue,
    CycleTime,
    EscalationStats,
    ValueMetricsService,
)

__all__ = [
    "METRIC_CATALOG",
    "MetricDirection",
    "MetricKey",
    "MetricMeta",
    "metric_meta",
    "AssumptionsProvider",
    "AutomationRate",
    "CostValue",
    "CycleTime",
    "EscalationStats",
    "ValueMetricsService",
]
