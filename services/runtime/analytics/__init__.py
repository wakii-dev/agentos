"""Flow analytics — bottleneck diagnosis + goal tracking.

Spec: ``docs/specs/flow-bottleneck-diagnosis-goals.html``. Two coupled features
that close the McKinsey operating-model (bottleneck diagnosis) and strategic
road-mapping (quantified goals) theme gaps.

This package is pure-compute + tenant-scoped read SQL (no HTTP knowledge). It
sits beside the existing ``services.runtime.metrics`` value layer and the
psycopg sync store. Percentiles/ranking are computed in Python over
parameterized, tenant-scoped row reads. The Postgres-native ``percentile_cont``
/ ``rank()`` idioms are documented inline as the production fast-path.
"""
from __future__ import annotations

from .bottleneck_scorer import (
    BottleneckRow,
    DEFAULT_WEIGHTS,
    SignalWeights,
    rank_bottlenecks,
)
from .bottleneck_service import BottleneckService
from .goal_status import GoalStatus, compute_status, expected_value, progress_fraction
from .goals_store import GoalsStore, ObjectiveValidationError
from .value_metrics_client import ValueMetricsClient

__all__ = [
    "BottleneckRow",
    "BottleneckService",
    "DEFAULT_WEIGHTS",
    "SignalWeights",
    "rank_bottlenecks",
    "GoalStatus",
    "GoalsStore",
    "ObjectiveValidationError",
    "ValueMetricsClient",
    "compute_status",
    "expected_value",
    "progress_fraction",
]
