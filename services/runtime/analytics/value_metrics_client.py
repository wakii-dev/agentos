"""Thin internal client to read a ``metric_key`` current value + series (T-12).

Spec: ``docs/specs/flow-bottleneck-diagnosis-goals.html`` §4.5 "Dependency
(explicit)". Goals consume REALIZED metric values from the value-tracking-roi
layer — this spec does NOT re-query raw cost/automation events (D3/D6). We import
``services.runtime.metrics`` and call its public ``ValueMetricsService`` only; we
never touch its files.

The mapping from a canonical ``metric_key`` (``services.runtime.metrics.catalog``)
to a concrete number is centralized here so the goals layer asks "what is
``cycle_time_p50_seconds`` for this tenant right now" without knowing the value
service's method shapes. If a key is not realizable from the value layer we
return ``None`` (an Open Question per the spec — never a local re-implementation).
"""
from __future__ import annotations

from typing import Any, Callable

from services.runtime.metrics import MetricKey, ValueMetricsService

Window = tuple[str, str]


class ValueMetricsClient:
    """Reads a realized ``metric_key`` value from the value-tracking layer.

    Construct with a live ``ValueMetricsService`` (the same instance the
    ``/metrics/value`` routes build). Tenant + window are passed per call so the
    client stays stateless and tenant-scoped by the caller's identity.
    """

    def __init__(self, service: ValueMetricsService):
        self._svc = service
        # metric_key → extractor over a value-layer summary() dict. Centralized so
        # adding a goal-trackable metric is one line. Unmapped keys → not realizable.
        self._extractors: dict[str, Callable[[dict], float | None]] = {
            MetricKey.AUTOMATION_RATE.value: lambda s: s["automation"]["rate"],
            MetricKey.ESCALATION_RATE.value: lambda s: s["escalation"]["rate"],
            MetricKey.CYCLE_TIME_P50_SECONDS.value: lambda s: s["cycle_time"]["p50_seconds"],
            MetricKey.CYCLE_TIME_P95_SECONDS.value: lambda s: s["cycle_time"]["p95_seconds"],
            MetricKey.CYCLE_TIME_MEAN_SECONDS.value: lambda s: s["cycle_time"]["mean_seconds"],
            MetricKey.CYCLE_TIME_REDUCTION.value: lambda s: s["cycle_time"]["reduction"],
            MetricKey.COST_USD.value: lambda s: s["cost_value"]["cost_usd"],
            MetricKey.VALUE_USD.value: lambda s: s["cost_value"]["value_usd"],
            MetricKey.NET_VALUE_USD.value: lambda s: s["cost_value"]["net_value_usd"],
            MetricKey.ROI_RATIO.value: lambda s: s["cost_value"]["roi_ratio"],
            MetricKey.HOURS_SAVED.value: lambda s: s["cost_value"]["hours_saved"],
        }

    def is_trackable(self, metric_key: str) -> bool:
        """Whether ``metric_key`` can be realized from the value layer (R-08)."""
        return metric_key in self._extractors

    def trackable_keys(self) -> list[str]:
        """Sorted list of metric_keys a goal can track (for UI metric pickers)."""
        return sorted(self._extractors)

    def current(self, *, metric_key: str, tenant_id: str, window: Window,
                domain: str | None = None) -> float | None:
        """Current realized value of ``metric_key`` for the tenant over ``window``.

        Returns None when the key is not trackable, or the value layer has no data
        for the window (e.g. a metric that needs configured assumptions).
        """
        extractor = self._extractors.get(metric_key)
        if extractor is None:
            return None
        summary = self._svc.summary(tenant_id=tenant_id, window=window, domain=domain)
        try:
            return extractor(summary)
        except (KeyError, TypeError):  # defensive — shape drift in the value layer
            return None

    def series(self, *, metric_key: str, tenant_id: str, windows: list[Window],
               domain: str | None = None) -> list[dict[str, Any]]:
        """Realized values of ``metric_key`` over a list of windows (R-09 chart).

        Each entry is ``{"to": <window end iso>, "value": <float|None>}`` so the FE
        can plot a realized trajectory. Windows are evaluated in the order given.
        """
        out: list[dict[str, Any]] = []
        for w in windows:
            out.append({
                "to": w[1],
                "value": self.current(metric_key=metric_key, tenant_id=tenant_id,
                                      window=w, domain=domain),
            })
        return out
