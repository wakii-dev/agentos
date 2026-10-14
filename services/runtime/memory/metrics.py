"""Prometheus observability for the agent-memory path (Wave B2, R-10).

One latency histogram + one error counter, labelled by ``op`` (the memory
operation: remember_episode | recall_episodes | remember_semantic |
recall_semantic | get_procedure | upsert_procedure | expire) and ``kind`` (the
memory type). Label cardinality is bounded on purpose — never tenant/agent/query
text (that would explode the series count and risk leaking PII into labels).
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from prometheus_client import Counter, Histogram

MEMORY_LATENCY = Histogram(
    "agentops_memory_seconds",
    "Latency of an agent-memory operation",
    ["op", "kind"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
)
MEMORY_ERRORS = Counter(
    "agentops_memory_errors_total",
    "Errors raised during an agent-memory operation",
    ["op", "kind"],
)
MEMORY_EVICTIONS = Counter(
    "agentops_memory_evictions_total",
    "Rows evicted by retention policy (TTL expiry or LRU cap)",
    ["kind", "reason"],
)
# Short-term serving-tier cache (ADR-0031). Bounded labels: op ∈ {get,put},
# result ∈ {hit,miss,write,bypass,error}. `bypass` = tiering off or Redis
# unavailable (degraded to Postgres). Never tenant/agent/key.
MEMORY_CACHE_OPS = Counter(
    "agentops_memory_cache_ops_total",
    "Short-term memory cache operations by result",
    ["op", "result"],
)


def record_cache_op(op: str, result: str) -> None:
    """Record one short-term cache op (op: get|put; result: hit|miss|write|bypass|error)."""
    MEMORY_CACHE_OPS.labels(op=op, result=result).inc()


@contextmanager
def measure_memory(op: str, kind: str) -> Iterator[None]:
    """Time a memory operation and count any exception (re-raised, never swallowed)."""
    start = time.perf_counter()
    try:
        yield
    except Exception:
        MEMORY_ERRORS.labels(op=op, kind=kind).inc()
        raise
    finally:
        MEMORY_LATENCY.labels(op=op, kind=kind).observe(time.perf_counter() - start)


def record_evictions(kind: str, reason: str, count: int) -> None:
    """Record ``count`` evicted rows for a kind (reason: ``ttl`` | ``lru``)."""
    if count > 0:
        MEMORY_EVICTIONS.labels(kind=kind, reason=reason).inc(count)
