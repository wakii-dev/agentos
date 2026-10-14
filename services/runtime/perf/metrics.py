"""Performance observability — prove the win.

The whole perf/ program exists to remove a memory-explosion CLASS; these metrics
make the win measurable instead of asserted (the adversarial review's headline
gap). They are deliberately cheap and fail-open: a metrics hiccup must NEVER break
a run.

Exposition: the counters register on the process-default ``prometheus_client``
REGISTRY. They are scraped wherever that registry is exposed at ``/metrics`` — the
API exposes it (``app.py`` Instrumentator). NOTE: the spill/resolve counters fire
inside the ``run_agent_spec`` ACTIVITY, which on the cluster runs in the WORKER
process — and the worker does NOT (today) stand up a ``/metrics`` HTTP endpoint, so
those worker-side increments are not scraped until a worker exposition is wired
(tracked separately). The counters are correct WHEN scraped (e.g. an in-process
dev/test run, or any API-side spill); they never affect run behaviour.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentops.perf.metrics")

try:
    from prometheus_client import Counter, Histogram

    # How many step outputs were spilled to a TableRef vs kept inline, and the
    # spilled object size — this is the quantity the spill threshold gates, so the
    # distribution lets us TUNE the threshold empirically (not guess).
    TABLE_SPILL_TOTAL = Counter(
        "agentops_table_spill_total",
        "Tabular step outputs spilled to an artifact reference (by perf.table_transport).",
    )
    TABLE_SPILL_BYTES = Histogram(
        "agentops_table_spill_bytes",
        "Serialized size of a spilled tabular artifact (bytes).",
        buckets=(1e5, 1e6, 1e7, 5e7, 1e8, 5e8, 1e9),
    )
    TABLE_RESOLVE_TOTAL = Counter(
        "agentops_table_resolve_total",
        "TableRef inputs resolved back to a DataFrame (by perf.table_transport).",
    )
    # Time a worker/api thread spent blocked on an offloaded sync call — proves the
    # offload seam actually moved blocking work off the event loop.
    LOOP_BLOCK_SECONDS = Histogram(
        "agentops_loop_block_seconds",
        "Wall time of an offloaded blocking call (perf.offload.run_blocking).",
        labelnames=("op",),
        buckets=(0.01, 0.05, 0.1, 0.5, 1, 5, 15, 60),
    )
    # Tier-2 boundary net (perf.payload_codec): how many Temporal payloads were
    # offloaded to object storage vs passed inline, + their serialized size. The
    # size distribution lets us TUNE the offload threshold empirically.
    PAYLOAD_OFFLOAD_TOTAL = Counter(
        "agentops_temporal_payload_offload_total",
        "Temporal payloads offloaded to object storage (perf.payload_codec).",
    )
    PAYLOAD_OFFLOAD_BYTES = Histogram(
        "agentops_temporal_payload_offload_bytes",
        "Serialized size of an offloaded Temporal payload (bytes).",
        buckets=(1e6, 1.75e6, 2e6, 5e6, 1e7, 5e7, 1e8),
    )
    _ENABLED = True
except Exception:  # noqa: BLE001 - prometheus_client always present in-service; degrade quietly
    _ENABLED = False


def record_spill(nbytes: int) -> None:
    if not _ENABLED:
        return
    try:
        TABLE_SPILL_TOTAL.inc()
        TABLE_SPILL_BYTES.observe(float(nbytes))
    except Exception:  # noqa: BLE001 - metrics must never break a run
        pass


def record_resolve() -> None:
    if not _ENABLED:
        return
    try:
        TABLE_RESOLVE_TOTAL.inc()
    except Exception:  # noqa: BLE001
        pass


def observe_loop_block(op: str, seconds: float) -> None:
    if not _ENABLED:
        return
    try:
        LOOP_BLOCK_SECONDS.labels(op=op or "unknown").observe(max(0.0, float(seconds)))
    except Exception:  # noqa: BLE001
        pass


def record_payload_offload(nbytes: int) -> None:
    """Tier-2 codec offloaded one Temporal payload of ``nbytes`` serialized bytes."""
    if not _ENABLED:
        return
    try:
        PAYLOAD_OFFLOAD_TOTAL.inc()
        PAYLOAD_OFFLOAD_BYTES.observe(float(nbytes))
    except Exception:  # noqa: BLE001 - metrics must never break transport
        pass
