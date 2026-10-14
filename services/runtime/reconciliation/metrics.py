"""Bounded-cardinality observability for ER-2 projection writes."""
from __future__ import annotations

from prometheus_client import Counter, Histogram

PROJECTION_SECONDS = Histogram(
    "reconciliation_projection_write_seconds",
    "Latency of reconciliation projection writes",
)
PROJECTION_OUTCOMES = Counter(
    "reconciliation_projection_writes_total",
    "Reconciliation projection writes by bounded outcome",
    ["outcome"],
)
PROJECTION_ROWS = Histogram(
    "reconciliation_projection_rows",
    "Rows persisted in one reconciliation projection",
    buckets=(0, 10, 50, 100, 500, 1_000, 10_000, 100_000, 1_000_000),
)


def observe_projection(elapsed: float, outcome: str, row_count: int) -> None:
    """Record only bounded labels and counts; never identifiers or row values."""
    PROJECTION_SECONDS.observe(max(0.0, elapsed))
    PROJECTION_OUTCOMES.labels(outcome=outcome).inc()
    PROJECTION_ROWS.observe(max(0, row_count))
