"""Wave B3 R-10 — observability finalization for the knowledge + memory paths.

Asserts the three properties the R-10 guardrail promises:

1. **Instrumented** — embedding / retrieval / memory operations emit a latency
   histogram sample and an error counter on failure (re-raised, never swallowed).
2. **Exposed** — the metrics register on the *default* Prometheus registry, so
   the FastAPI ``/metrics`` endpoint (prometheus-fastapi-instrumentator over the
   default ``REGISTRY``) surfaces them with no extra wiring.
3. **Bounded cardinality** — labels are exactly the low-cardinality keys
   (op/kind/backend/path/reason), NEVER tenant/agent/run_id/query text (which
   would explode the series count and risk leaking PII into label values).

Runs on a REAL PostgreSQL connection (the ``pg_conn`` fixture over the migrated
``pg_store`` DB) with the mock embedding backend, so it needs no pgvector /
sentence-transformers.
"""
from __future__ import annotations

import pytest
from prometheus_client import REGISTRY

from services.runtime.knowledge import metrics as kmetrics
from services.runtime.memory import metrics as mmetrics
from services.runtime.memory.typed_store import TypedMemoryStore


@pytest.fixture
def mem_conn(pg_conn):
    """Real psycopg connection on the migrated ``pg_store`` DB — the
    ``agent_episodic`` / ``agent_semantic`` / ``agent_procedural`` tables are
    already present from the production migration."""
    return pg_conn


def _count(name: str, labels: dict[str, str]) -> float:
    """Read a counter/histogram sample from the default registry (0.0 if absent)."""
    val = REGISTRY.get_sample_value(name, labels)
    return val if val is not None else 0.0


# ── 1. Instrumented: latency samples increment on the memory path ────────────

class TestMemoryInstrumented:
    def test_remember_episode_records_latency_sample(self, mem_conn):
        before = _count("agentops_memory_seconds_count",
                        {"op": "remember_episode", "kind": "episodic"})
        store = TypedMemoryStore(mem_conn, "tenant_a")
        store.remember_episode("agent_x", "agent.action", {"note": "hello"})
        after = _count("agentops_memory_seconds_count",
                       {"op": "remember_episode", "kind": "episodic"})
        assert after == before + 1

    def test_error_counter_increments_and_reraises(self):
        before = _count("agentops_memory_errors_total",
                        {"op": "remember_episode", "kind": "episodic"})
        with pytest.raises(RuntimeError, match="boom"):
            with mmetrics.measure_memory("remember_episode", "episodic"):
                raise RuntimeError("boom")
        after = _count("agentops_memory_errors_total",
                       {"op": "remember_episode", "kind": "episodic"})
        assert after == before + 1  # counted, and the exception propagated

    def test_eviction_counter_records_lru(self):
        before = _count("agentops_memory_evictions_total",
                        {"kind": "episodic", "reason": "lru"})
        mmetrics.record_evictions("episodic", "lru", 3)
        after = _count("agentops_memory_evictions_total",
                       {"kind": "episodic", "reason": "lru"})
        assert after == before + 3

    def test_zero_eviction_is_noop(self):
        before = _count("agentops_memory_evictions_total",
                        {"kind": "semantic", "reason": "ttl"})
        mmetrics.record_evictions("semantic", "ttl", 0)
        after = _count("agentops_memory_evictions_total",
                       {"kind": "semantic", "reason": "ttl"})
        assert after == before  # count==0 must not create/inc a series


# ── 2. Knowledge path instrumented (embedding + retrieval) ───────────────────

class TestKnowledgeInstrumented:
    def test_embedding_latency_sample(self):
        before = _count("agentops_embedding_seconds_count", {"backend": "mock"})
        with kmetrics.measure_embedding(backend="mock"):
            pass
        after = _count("agentops_embedding_seconds_count", {"backend": "mock"})
        assert after == before + 1

    def test_retrieval_latency_sample_per_path(self):
        before = _count("agentops_retrieval_seconds_count", {"path": "brute_force"})
        with kmetrics.measure_retrieval(path="brute_force"):
            pass
        after = _count("agentops_retrieval_seconds_count", {"path": "brute_force"})
        assert after == before + 1

    def test_retrieval_error_counter_reraises(self):
        before = _count("agentops_retrieval_errors_total", {"path": "pgvector"})
        with pytest.raises(ValueError):
            with kmetrics.measure_retrieval(path="pgvector"):
                raise ValueError("db down")
        after = _count("agentops_retrieval_errors_total", {"path": "pgvector"})
        assert after == before + 1


# ── 3. Bounded cardinality: labels must NEVER include tenant/agent/run/query ──

class TestBoundedCardinality:
    _FORBIDDEN = {"tenant", "tenant_id", "agent", "agent_id", "run", "run_id",
                  "query", "text", "key"}

    @pytest.mark.parametrize("metric, expected", [
        (mmetrics.MEMORY_LATENCY, {"op", "kind"}),
        (mmetrics.MEMORY_ERRORS, {"op", "kind"}),
        (mmetrics.MEMORY_EVICTIONS, {"kind", "reason"}),
        (kmetrics.EMBED_LATENCY, {"backend"}),
        (kmetrics.EMBED_ERRORS, {"backend"}),
        (kmetrics.RETRIEVAL_LATENCY, {"path"}),
        (kmetrics.RETRIEVAL_ERRORS, {"path"}),
    ])
    def test_label_set_is_exactly_low_cardinality(self, metric, expected):
        labels = set(metric._labelnames)
        assert labels == expected
        assert not (labels & self._FORBIDDEN), (
            f"{metric._name} leaks high-cardinality/PII label(s): "
            f"{labels & self._FORBIDDEN}"
        )


# ── 4. Exposed: metrics live on the default registry (== what /metrics scrapes) ─

class TestExposedOnDefaultRegistry:
    def test_metric_families_present_in_default_registry(self):
        names = {m.name for m in REGISTRY.collect()}
        # prometheus_client strips the _total/_seconds suffix in the family name.
        for family in (
            "agentops_memory_seconds", "agentops_memory_errors",
            "agentops_memory_evictions", "agentops_embedding_seconds",
            "agentops_retrieval_seconds",
        ):
            assert family in names, f"{family} not exposed on default registry"
