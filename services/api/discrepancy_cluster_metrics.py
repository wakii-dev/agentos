"""Bounded-cardinality Prometheus metrics for ER-1 discrepancy clustering."""
from __future__ import annotations

from prometheus_client import Counter, Histogram

DISCREPANCY_CLUSTER_LATENCY = Histogram(
    "intake_discrepancy_cluster_latency_seconds",
    "Latency of the opt-in deterministic golden-discrepancy classifier",
)
DISCREPANCY_CLUSTERS = Counter(
    "intake_discrepancy_clusters_total",
    "Clusters emitted by generic reason code",
    ["reason_code"],
)
DISCREPANCY_CLASSIFICATION = Counter(
    "intake_discrepancy_classification_total",
    "Surfaced discrepancies by classification outcome",
    ["outcome"],
)


def record_discrepancy_clusters(result: dict, elapsed_seconds: float) -> None:
    DISCREPANCY_CLUSTER_LATENCY.observe(max(0.0, elapsed_seconds))
    clusters = result.get("clusters") or []
    for cluster in clusters:
        DISCREPANCY_CLUSTERS.labels(reason_code=cluster["reason_code"]).inc()
    classified = sum(len(cluster.get("rows") or []) for cluster in clusters)
    unclassified = int(result.get("unclassified_count") or 0)
    if classified:
        DISCREPANCY_CLASSIFICATION.labels(outcome="classified").inc(classified)
    if unclassified:
        DISCREPANCY_CLASSIFICATION.labels(outcome="unclassified").inc(unclassified)


__all__ = ["record_discrepancy_clusters"]
