"""Canonical metric_key registry (D3) — the stable contract.

This module defines the AUTHORITATIVE catalog of value/ROI metric keys produced
by AgentOps. Sibling specs IMPORT this registry rather than re-declaring keys:

- ``flow-bottleneck-diagnosis-goals`` consumes these keys to set baseline→target
  goals and to rank constraints.
- ``enterprise-orchestration-cross-domain`` rolls these up across domains.

STABILITY CONTRACT
------------------
The string values of :class:`MetricKey` are a public, persisted contract. They
are written into ``business_outcomes.metric_name`` (durable trend snapshots) and
returned in API responses. Treat them like a wire format:

  * NEVER rename an existing key string (add a new key + deprecate instead).
  * Each key carries metadata (unit, direction, description) so consumers can
    render and compare without hard-coding assumptions.

``direction`` answers "is higher better?" — required by the goals spec to know
whether a target should be a ceiling or a floor.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class MetricDirection(str, Enum):
    """Whether a larger value is better (``UP``) or worse (``DOWN``).

    ``NEUTRAL`` is for descriptive counts with no inherent "good" direction.
    """

    UP = "up"
    DOWN = "down"
    NEUTRAL = "neutral"


class MetricKey(str, Enum):
    """Canonical, stable metric key strings.

    These exact strings are persisted (``business_outcomes.metric_name``) and
    returned by the API. Do not rename — add + deprecate instead.
    """

    AUTOMATION_RATE = "automation_rate"
    CYCLE_TIME_P50_SECONDS = "cycle_time_p50_seconds"
    CYCLE_TIME_P90_SECONDS = "cycle_time_p90_seconds"
    CYCLE_TIME_P95_SECONDS = "cycle_time_p95_seconds"
    CYCLE_TIME_MEAN_SECONDS = "cycle_time_mean_seconds"
    CYCLE_TIME_REDUCTION = "cycle_time_reduction"
    ESCALATION_RATE = "escalation_rate"
    COST_USD = "cost_usd"
    VALUE_USD = "value_usd"
    NET_VALUE_USD = "net_value_usd"
    ROI_RATIO = "roi_ratio"
    HOURS_SAVED = "hours_saved"


@dataclass(frozen=True)
class MetricMeta:
    """Metadata describing a single metric_key.

    Attributes:
        key: the canonical string (matches a :class:`MetricKey` value).
        unit: display unit (``ratio``, ``seconds``, ``usd``, ``hours``…).
        direction: whether higher is better (drives goal ceiling/floor logic).
        description: human-readable definition (surfaced via /definitions, R-08).
    """

    key: str
    unit: str
    direction: MetricDirection
    description: str


# ── The registry ────────────────────────────────────────────────────────────
# Ordered dict (insertion order) keyed by the canonical string. Consumers iterate
# this to render catalogs and to validate incoming metric_name values.
METRIC_CATALOG: dict[str, MetricMeta] = {
    MetricKey.AUTOMATION_RATE.value: MetricMeta(
        key=MetricKey.AUTOMATION_RATE.value,
        unit="ratio",
        direction=MetricDirection.UP,
        description=(
            "Share of human-relevant decision steps that completed fully "
            "automatically (no approval raised, no escalate/deny). "
            "auto_completed_steps / decision_steps."
        ),
    ),
    MetricKey.CYCLE_TIME_P50_SECONDS.value: MetricMeta(
        key=MetricKey.CYCLE_TIME_P50_SECONDS.value,
        unit="seconds",
        direction=MetricDirection.DOWN,
        description="Median (p50) completed-run duration (finished_at - started_at).",
    ),
    MetricKey.CYCLE_TIME_P90_SECONDS.value: MetricMeta(
        key=MetricKey.CYCLE_TIME_P90_SECONDS.value,
        unit="seconds",
        direction=MetricDirection.DOWN,
        description="90th-percentile completed-run duration.",
    ),
    MetricKey.CYCLE_TIME_P95_SECONDS.value: MetricMeta(
        key=MetricKey.CYCLE_TIME_P95_SECONDS.value,
        unit="seconds",
        direction=MetricDirection.DOWN,
        description="95th-percentile completed-run duration.",
    ),
    MetricKey.CYCLE_TIME_MEAN_SECONDS.value: MetricMeta(
        key=MetricKey.CYCLE_TIME_MEAN_SECONDS.value,
        unit="seconds",
        direction=MetricDirection.DOWN,
        description="Mean completed-run duration.",
    ),
    MetricKey.CYCLE_TIME_REDUCTION.value: MetricMeta(
        key=MetricKey.CYCLE_TIME_REDUCTION.value,
        unit="ratio",
        direction=MetricDirection.UP,
        description=(
            "Fractional reduction vs a manual baseline: "
            "(baseline - current) / baseline. Requires a baseline (explicit or "
            "cold-start); None when unavailable."
        ),
    ),
    MetricKey.ESCALATION_RATE.value: MetricMeta(
        key=MetricKey.ESCALATION_RATE.value,
        unit="ratio",
        direction=MetricDirection.DOWN,
        description=(
            "Share of decision steps that raised a human approval or a "
            "policy escalate. approvals_raised / decision_steps."
        ),
    ),
    MetricKey.COST_USD.value: MetricMeta(
        key=MetricKey.COST_USD.value,
        unit="usd",
        direction=MetricDirection.DOWN,
        description="Token + prorated compute cost over the window (USD).",
    ),
    MetricKey.VALUE_USD.value: MetricMeta(
        key=MetricKey.VALUE_USD.value,
        unit="usd",
        direction=MetricDirection.UP,
        description=(
            "Estimated labor value created: hours_saved x loaded_labor_rate. "
            "ESTIMATE — derived from configured assumptions; None when "
            "assumptions are not configured."
        ),
    ),
    MetricKey.NET_VALUE_USD.value: MetricMeta(
        key=MetricKey.NET_VALUE_USD.value,
        unit="usd",
        direction=MetricDirection.UP,
        description="value_usd - cost_usd. None when value_usd is unavailable.",
    ),
    MetricKey.ROI_RATIO.value: MetricMeta(
        key=MetricKey.ROI_RATIO.value,
        unit="ratio",
        direction=MetricDirection.UP,
        description="value_usd / cost_usd. None when cost is zero or value unavailable.",
    ),
    MetricKey.HOURS_SAVED.value: MetricMeta(
        key=MetricKey.HOURS_SAVED.value,
        unit="hours",
        direction=MetricDirection.UP,
        description=(
            "Estimated labor hours saved: auto_completed_steps x "
            "manual_minutes_per_step / 60. ESTIMATE."
        ),
    ),
}


def metric_meta(key: str) -> MetricMeta:
    """Look up metadata for a canonical metric_key.

    Args:
        key: a canonical metric string (a :class:`MetricKey` value).

    Returns:
        The :class:`MetricMeta` for ``key``.

    Raises:
        KeyError: if ``key`` is not in the catalog — fail loud so a typo or an
            un-registered key never silently produces an untyped metric.
    """
    return METRIC_CATALOG[key]


def catalog_as_dicts() -> list[dict]:
    """Serialize the whole catalog for the /definitions API (R-08).

    Returns a list of plain dicts (machine-readable) in registry order so
    customers can audit "what does this number mean".
    """
    return [
        {
            "key": m.key,
            "unit": m.unit,
            "direction": m.direction.value,
            "description": m.description,
        }
        for m in METRIC_CATALOG.values()
    ]
