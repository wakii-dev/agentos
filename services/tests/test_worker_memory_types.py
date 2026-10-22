"""Wave B2 tests — episodic / semantic / procedural memory + policy + R-08 hooks.

Covers the four-type memory expansion: typed round-trips, per-type retention
policy (TTL expiry + per-worker LRU cap), tenant+worker isolation (regression of
the existing guarantee), PII redaction on write, the scheduled TTL sweep, and
the domain-worker memory hooks (recall-before / record-after) including the
end-to-end path through ``WorkerRuntime.invoke``.

Runs on a REAL PostgreSQL connection (the ``pg_conn`` fixture over the migrated
``pg_store`` DB) with the mock embedding backend (conftest sets
``AGENTOS_EMBEDDING_BACKEND=mock``), so it needs no pgvector and no
sentence-transformers.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.memory.typed_store import TypedMemoryStore
from services.runtime.memory import maintenance
from services.runtime.workers import memory_hooks


@pytest.fixture
def mem_conn(pg_conn):
    """Real psycopg connection on the migrated ``pg_store`` DB — the
    ``worker_episodic`` / ``worker_semantic`` / ``worker_procedural`` / ``worker_memory``
    tables are already present from the production migration. Shared by the
    ``TypedMemoryStore`` under test and the direct setup/inspection SQL."""
    return pg_conn


def _past_iso(seconds: int = 10) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


# ── Constructor / isolation ─────────────────────────────────────────────────

class TestConstructor:
    def test_empty_tenant_fails_closed(self, mem_conn):
        with pytest.raises(ValueError, match="non-empty tenant_id"):
            TypedMemoryStore(mem_conn, tenant_id="")


# ── Episodic ────────────────────────────────────────────────────────────────

class TestEpisodic:
    def test_remember_and_recall(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.remember_episode("worker_1", "run.start", {"step": "ingest"}, run_id="r1")
        store.remember_episode("worker_1", "run.finish", {"step": "report"}, run_id="r1")
        eps = store.recall_episodes("worker_1", run_id="r1")
        assert len(eps) == 2
        # newest first
        assert eps[0]["event_type"] == "run.finish"
        assert eps[0]["payload"] == {"step": "report"}

    def test_recall_filters_by_event_type(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.remember_episode("worker_1", "run.start", {"a": 1}, run_id="r1")
        store.remember_episode("worker_1", "run.error", {"b": 2}, run_id="r1")
        errs = store.recall_episodes("worker_1", event_type="run.error")
        assert len(errs) == 1
        assert errs[0]["payload"] == {"b": 2}

    def test_expired_episode_excluded(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        r = store.remember_episode("worker_1", "ev", {"x": 1})
        mem_conn.execute(
            "UPDATE worker_episodic SET expires_at=%s WHERE id=%s", (_past_iso(), r["id"]))
        mem_conn.commit()
        assert store.recall_episodes("worker_1") == []

    def test_cap_eviction(self, mem_conn, monkeypatch):
        # Force a tiny cap so the LRU eviction path runs.
        monkeypatch.setenv("AGENTOS_MEMORY_CAP_EPISODIC", "3")
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        for i in range(6):
            store.remember_episode("worker_1", "ev", {"i": i})
        eps = store.recall_episodes("worker_1", limit=50)
        assert len(eps) == 3
        # Only the newest 3 survive (i=5,4,3).
        kept = sorted(e["payload"]["i"] for e in eps)
        assert kept == [3, 4, 5]


# ── Semantic ────────────────────────────────────────────────────────────────

class TestSemantic:
    def test_remember_and_recall_ranks_exact_match_first(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.remember_semantic("worker_1", "monthly VAT declaration filing", source_ref="d1")
        store.remember_semantic("worker_1", "vendor payment terms net thirty", source_ref="d2")
        hits = store.recall_semantic("worker_1", "monthly VAT declaration filing", k=2)
        assert hits, "expected at least one semantic hit"
        # Identical text → identical normalized vector → cosine 1.0 → ranked first.
        assert hits[0]["source_ref"] == "d1"
        assert hits[0]["score"] >= hits[-1]["score"]
        assert "embedding" not in hits[0]  # embedding stripped from result

    def test_expired_semantic_excluded(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        r = store.remember_semantic("worker_1", "some recallable note", source_ref="d1")
        mem_conn.execute(
            "UPDATE worker_semantic SET expires_at=%s WHERE id=%s", (_past_iso(), r["id"]))
        mem_conn.commit()
        assert store.recall_semantic("worker_1", "some recallable note") == []


# ── Procedural (curated) ────────────────────────────────────────────────────

class TestProcedural:
    def test_upsert_and_get_approved_only(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.upsert_procedure("worker_1", "close_period", ["lock", "reconcile"], approved=False)
        # Unapproved → invisible to workers (read path is approved-only).
        assert store.get_procedure("worker_1", "close_period") is None
        # Curator approves.
        store.upsert_procedure("worker_1", "close_period", ["lock", "reconcile", "post"], approved=True)
        proc = store.get_procedure("worker_1", "close_period")
        assert proc is not None
        assert proc["steps"] == ["lock", "reconcile", "post"]

    def test_upsert_is_idempotent_on_key(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.upsert_procedure("worker_1", "k", ["a"], approved=True)
        store.upsert_procedure("worker_1", "k", ["a", "b"], approved=True)
        procs = store.list_procedures("worker_1")
        assert len(procs) == 1
        assert procs[0]["steps"] == ["a", "b"]

    def test_outcome_stats(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.upsert_procedure("worker_1", "k", ["a"], approved=True)
        store.record_procedure_outcome("worker_1", "k", success=True)
        store.record_procedure_outcome("worker_1", "k", success=True)
        store.record_procedure_outcome("worker_1", "k", success=False)
        proc = store.get_procedure("worker_1", "k")
        assert proc["success_count"] == 2
        assert proc["failure_count"] == 1


# ── Tenant + worker isolation (regression of the existing guarantee) ─────────

class TestIsolation:
    def test_episodic_tenant_isolation(self, mem_conn):
        a = TypedMemoryStore(mem_conn, tenant_id="ta")
        b = TypedMemoryStore(mem_conn, tenant_id="tb")
        a.remember_episode("worker_1", "ev", {"secret": "a"})
        b.remember_episode("worker_1", "ev", {"secret": "b"})
        assert len(a.recall_episodes("worker_1")) == 1
        assert a.recall_episodes("worker_1")[0]["payload"]["secret"] == "a"

    def test_semantic_tenant_isolation(self, mem_conn):
        a = TypedMemoryStore(mem_conn, tenant_id="ta")
        b = TypedMemoryStore(mem_conn, tenant_id="tb")
        a.remember_semantic("worker_1", "tenant a note", source_ref="da")
        b.remember_semantic("worker_1", "tenant b note", source_ref="db")
        hits = a.recall_semantic("worker_1", "tenant a note", k=5)
        assert all(h["source_ref"] == "da" for h in hits)

    def test_procedural_worker_isolation(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.upsert_procedure("worker_1", "k", ["x"], approved=True)
        assert store.get_procedure("worker_2", "k") is None


# ── PII redaction on write ──────────────────────────────────────────────────

class TestRedaction:
    def test_semantic_masks_identity_preserves_amount(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        # 10-digit MST = identity → masked; 7-digit amount → preserved.
        store.remember_semantic(
            "worker_1", "Khách hàng MST 0312345678 thanh toán 1500000 VND", source_ref="d1")
        row = mem_conn.execute("SELECT text FROM worker_semantic LIMIT 1").fetchone()
        stored = row["text"]
        assert "0312345678" not in stored, "MST identity leaked into semantic memory"
        assert "1500000" in stored, "de-identified amount should be preserved"

    def test_episodic_masks_identity(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.remember_episode("worker_1", "ev", {"note": "MST 0312345678 đã xử lý"})
        eps = store.recall_episodes("worker_1")
        assert "0312345678" not in str(eps[0]["payload"])

    def test_redaction_can_be_disabled(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1", redact=False)
        store.remember_episode("worker_1", "ev", {"note": "MST 0312345678"})
        eps = store.recall_episodes("worker_1")
        assert "0312345678" in str(eps[0]["payload"])


# ── Policy + scheduled maintenance ──────────────────────────────────────────

class TestPolicyAndMaintenance:
    def test_get_memory_policy_defaults(self):
        from services.api.config import get_memory_policy
        ttl, cap = get_memory_policy("episodic")
        assert ttl == 2592000
        assert cap == 1000
        # Procedural has no time expiry by default.
        p_ttl, _ = get_memory_policy("procedural")
        assert p_ttl == 0

    def test_env_override_policy(self, monkeypatch):
        from services.api.config import get_memory_policy
        monkeypatch.setenv("AGENTOS_MEMORY_TTL_SEMANTIC", "999")
        monkeypatch.setenv("AGENTOS_MEMORY_CAP_SEMANTIC", "7")
        assert get_memory_policy("semantic") == (999, 7)

    def test_expire_stale_sweeps_all_tables(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        e = store.remember_episode("worker_1", "ev", {"x": 1})
        s = store.remember_semantic("worker_1", "note", source_ref="d1")
        for table, rid in (("worker_episodic", e["id"]), ("worker_semantic", s["id"])):
            mem_conn.execute(
                f"UPDATE {table} SET expires_at=%s WHERE id=%s", (_past_iso(), rid))
        mem_conn.commit()
        deleted = maintenance.expire_stale(mem_conn)
        assert deleted["worker_episodic"] == 1
        assert deleted["worker_semantic"] == 1
        assert store.recall_episodes("worker_1") == []


# ── R-08 hooks (best-effort recall/record) ──────────────────────────────────

class TestMemoryHooks:
    def test_recall_context_returns_semantic_and_episodic(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        store.remember_semantic("worker_1", "VAT filing procedure", source_ref="d1")
        store.remember_episode("worker_1", "run.start", {"k": "v"}, run_id="r1")
        ctx = memory_hooks.recall_context(store, "worker_1", "VAT filing procedure", run_id="r1")
        assert ctx["semantic"] and ctx["semantic"][0]["source_ref"] == "d1"
        assert ctx["episodic"] and ctx["episodic"][0]["event_type"] == "run.start"

    def test_record_episode_is_redacted(self, mem_conn):
        store = TypedMemoryStore(mem_conn, tenant_id="t1")
        memory_hooks.record_episode(store, "worker_1", "r1", "worker.action",
                                    {"note": "MST 0312345678"})
        eps = store.recall_episodes("worker_1")
        assert "0312345678" not in str(eps[0]["payload"])

    def test_hooks_degrade_when_tables_missing(self, pg_store):
        # A store over a connection whose schema has NONE of the memory tables
        # must degrade (not raise). Point a real psycopg connection at a fresh,
        # EMPTY schema (search_path excludes public) so every memory query raises
        # UndefinedTable → the hooks' _DB_ERRORS (psycopg.Error) catch degrades it.
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(pg_store.dsn, row_factory=dict_row, autocommit=True)
        try:
            with conn.cursor() as cur:
                cur.execute("CREATE SCHEMA IF NOT EXISTS scratch_empty")
                cur.execute("SET search_path TO scratch_empty")
            store = TypedMemoryStore(conn, tenant_id="t1")
            ctx = memory_hooks.recall_context(store, "worker_1", "q", run_id="r1")
            assert ctx == {"semantic": [], "episodic": []}
            assert memory_hooks.record_episode(store, "worker_1", "r1", "ev", {"a": 1}) is None
        finally:
            conn.close()


# ── End-to-end through WorkerRuntime.invoke (R-08 wiring) ─────────────────────

class TestRuntimeMemoryWiring:
    def test_invoke_recalls_and_records_episode(self, mem_conn, pg_store):
        from services.runtime.workers.runtime import WorkerRuntime, WorkerContext
        from services.runtime.workers.registry import Worker, Capability
        from services.runtime.activities import REGISTRY

        async def _act(ctx, **kwargs):
            return {"result": "ok"}

        REGISTRY["_mem_e2e"] = _act
        try:
            store = pg_store
            # Seed FK parents: worker_invocations.run_id REFERENCES runs(run_id)
            # and worker_invocations.worker_id REFERENCES workers(worker_id).
            with store._conn() as c:
                store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s,%s) "
                            "ON CONFLICT (id) DO NOTHING", ("wf_mem", "mem"))
                store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt') ON CONFLICT (worker_id) DO NOTHING", ("finance_worker_1",))
                store._exec(c, "INSERT INTO runs (run_id, workflow_id, workflow_version, "
                            "status, started_at, inputs_json, workspace, initiator, tenant_id) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id) DO NOTHING",
                            ("run_x", "wf_mem", "1.0.0", "running", store._now(),
                             store._json({}), "/tmp", "t", "t1"))
            runtime = WorkerRuntime(store=store)
            spec = Worker(
                worker_id="finance_worker_1", capabilities=[Capability(name="vat_summary", description="x")],
                owner_role="finance.test", risk_level="normal",
            )
            ctx = WorkerContext(run_id="run_x", task_id="task_x",
                               capability="vat_summary", tenant_id="t1")
            mem = TypedMemoryStore(mem_conn, tenant_id="t1")
            mem.remember_semantic("finance_worker_1", "vat_summary playbook", source_ref="d1")
            inputs = {"_adapter_type": "activity", "_activity_name": "_mem_e2e", "_memory": mem}
            result = asyncio.run(runtime.invoke(spec, ctx, inputs))
            assert result.status == "succeeded"
            # An episode was recorded for the completed action.
            eps = mem.recall_episodes("finance_worker_1", run_id="run_x")
            assert eps and eps[0]["event_type"] == "worker.action"
            assert eps[0]["payload"]["capability"] == "vat_summary"
        finally:
            REGISTRY.pop("_mem_e2e", None)
