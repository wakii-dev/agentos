"""Bounded-cardinality metrics for ER-2 projection reads."""
from prometheus_client import Counter, Histogram

READ_SECONDS = Histogram(
    "reconciliation_projection_read_seconds",
    "Latency of authenticated reconciliation projection reads",
)
READ_OUTCOMES = Counter(
    "reconciliation_projection_reads_total",
    "Reconciliation projection reads by bounded outcome",
    ["outcome"],
)


def observe_read(elapsed: float, outcome: str) -> None:
    READ_SECONDS.observe(max(0.0, elapsed))
    READ_OUTCOMES.labels(outcome=outcome).inc()
