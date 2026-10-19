"""Prometheus metrics for the Intent Gateway (rules.md §6.7).

Own module instead of adding to ``ai/metrics.py``: that file belongs to another
wave-1 slice's file set, and a per-package ``metrics.py`` is already the house
pattern (``services/runtime/**/metrics.py``).

Metric names are prefixed ``agentos_`` (v3 naming, SDD 2.4). Label cardinality is
bounded on purpose: ``kind`` is one of seven, ``path``/``reason``/``code`` are
closed vocabularies — the per-label/per-workflow TARGET is deliberately NOT a
metric label (it is unbounded; it lives in ``intent_event``).
"""
from __future__ import annotations

from prometheus_client import Counter, Histogram

#: Routed turns. ``path`` = which tier decided: ``t0`` (kNN alone), ``t1``
#: (decision tier), ``pinned`` (user answered a clarify question).
INTENT_ROUTE = Counter(
    "agentos_intent_route_total",
    "Intent gateway turns that produced a JobPlan",
    ["kind", "path"],
)

#: Turns that ended in a question instead of a plan. ``reason`` ∈
#: ambiguous | low_confidence | missing_params | tier_unavailable.
INTENT_CLARIFY = Counter(
    "agentos_intent_clarify_total",
    "Intent gateway turns that asked the user instead of guessing",
    ["reason"],
)

#: Turns refused before any effect: guard block or policy deny.
INTENT_BLOCKED = Counter(
    "agentos_intent_blocked_total",
    "Intent gateway turns refused (guard or policy)",
    ["source"],
)

#: Wall-clock per stage, so a T0 regression is visible separately from a slow
#: decision tier (SDD 3.10 budget: T0 p95 ≤ 60 ms, T1 p95 ≤ 800 ms).
INTENT_LATENCY = Histogram(
    "agentos_intent_seconds",
    "Intent gateway stage latency",
    ["stage"],
    buckets=[0.01, 0.03, 0.06, 0.12, 0.25, 0.5, 0.8, 1.5, 3.0, 8.0],
)

#: Error counter paired with the latency histogram (an external call needs both).
INTENT_ERRORS = Counter(
    "agentos_intent_errors_total",
    "Intent gateway failures by code",
    ["stage", "code"],
)


def observe(stage: str, seconds: float) -> None:
    """Record stage latency. Best-effort: metrics never break a user turn."""
    try:
        INTENT_LATENCY.labels(stage=stage).observe(max(0.0, float(seconds)))
    except Exception:  # noqa: BLE001 - observability must not fail the turn
        pass


def count_error(stage: str, code: str) -> None:
    """Record a failure at ``stage``. Best-effort, same reason as above."""
    try:
        INTENT_ERRORS.labels(stage=stage, code=code).inc()
    except Exception:  # noqa: BLE001 - observability must not fail the turn
        pass


__all__ = [
    "INTENT_BLOCKED", "INTENT_CLARIFY", "INTENT_ERRORS", "INTENT_LATENCY",
    "INTENT_ROUTE", "count_error", "observe",
]
