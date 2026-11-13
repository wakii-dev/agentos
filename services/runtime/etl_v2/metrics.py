"""Prometheus metrics for the v2 → v3 ETL (namespace ``agentos_*``, ADR-0069 §6).

A cutover is judged on evidence (ADR-0069 §5.4). These counters are the live half of
that evidence — the reconciliation report is the durable half.
"""
from prometheus_client import Counter, Histogram

ETL_ROWS = Counter(
    "agentos_etl_rows_total",
    "Rows handled by the v2→v3 ETL",
    ["entity", "action"],  # action: read | inserted | updated | unchanged
)
ETL_SECONDS = Histogram(
    "agentos_etl_entity_seconds",
    "Wall time to migrate one ETL entity",
    ["entity"],
    buckets=[0.1, 0.5, 1, 5, 15, 60, 300, 1800],
)
ETL_ERRORS = Counter(
    "agentos_etl_errors_total",
    "ETL failures by entity and kind",
    ["entity", "kind"],  # kind: schema | translate | write | object_store
)
ETL_MISMATCH = Counter(
    "agentos_etl_reconcile_mismatch_total",
    "Reconciliation mismatches (row count or checksum) — a cutover blocker",
    ["entity", "kind"],  # kind: row_count | checksum
)
ETL_OBJECTS = Counter(
    "agentos_etl_objects_total",
    "Recording artifacts copied between object stores",
    ["action"],  # action: copied | present | missing | skipped
)

__all__ = ["ETL_ERRORS", "ETL_MISMATCH", "ETL_OBJECTS", "ETL_ROWS", "ETL_SECONDS"]
