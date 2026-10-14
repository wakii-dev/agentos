"""Bounded-cardinality ER-3 execution and dispatch metrics."""
from prometheus_client import Counter, Histogram

LIFECYCLE = Counter(
    "unverified_resolution_lifecycle_total", "Resolution transitions", ["status"]
)
STEP_SECONDS = Histogram(
    "unverified_resolution_step_seconds", "Resolution step activity latency", ["outcome"]
)
DISPATCH_SECONDS = Histogram(
    "unverified_resolution_dispatch_seconds", "Temporal dispatch latency", ["outcome"]
)


def lifecycle(status: str) -> None:
    LIFECYCLE.labels(status=status).inc()


__all__ = ["DISPATCH_SECONDS", "STEP_SECONDS", "lifecycle"]
