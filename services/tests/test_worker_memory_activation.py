"""B4 — live-worker worker-memory activation (finishes Wave B2 R-08).

Covers ``worker_activities._resolve_tenant_and_memory`` — the glue that resolves a run's
tenant and attaches a ``TypedMemoryStore`` so ``WorkerRuntime.invoke``'s
recall-before / record-after hooks fire in the real worker. The memory path is
best-effort enrichment, so every failure mode must degrade to "no memory" rather
than raise: kill-switch off, run has no tenant, DB/connect error.

Uses a REAL PostgreSQL connection (the ``pg_conn`` fixture, via a monkeypatched
``_connect_memory``) over the migrated ``pg_store`` DB.
"""
from __future__ import annotations

import pytest

from services.runtime import worker_activities as worker  # seam home: the activity glue moved here from worker.py
from services.runtime.memory.typed_store import TypedMemoryStore


class _FakeStore:
    """Stands in for PgStore — only ``.dsn`` is read by the resolver (and the
    resolver's ``_connect_memory`` is monkeypatched, so this DSN is never dialed)."""

    dsn = "postgresql://test/db"


@pytest.fixture
def seeded_conn(pg_conn):
    """Real psycopg connection on the migrated ``pg_store`` DB (``runs`` +
    ``worker_episodic`` already present). Returned by the monkeypatched
    ``worker._connect_memory`` so the resolver runs against real PG. Each test
    seeds its own run via ``_seed_run``.

    The resolver may ``close()`` this connection on some paths (no-tenant /
    degrade); the conftest ``pg_conn`` teardown tolerates the double close."""
    return pg_conn


def _seed_run(conn, run_id: str, tenant_id: str | None) -> None:
    """Insert a valid ``runs`` row (plus its ``workflows`` FK parent) so the
    resolver's ``SELECT tenant_id FROM runs`` finds it. Real-PG ``runs`` has NOT
    NULL ``workflow_id``/``workflow_version``/``status``/``started_at``/
    ``inputs_json``/``workspace`` columns the SQLite double elided."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, name, status) VALUES (%s,%s,%s) "
            "ON CONFLICT (id) DO NOTHING",
            ("wf_mem", "mem-wf", "published"),
        )
        cur.execute(
            "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
            "started_at, inputs_json, workspace, tenant_id) "
            "VALUES (%s,%s,%s,%s, now(), %s, %s, %s)",
            (run_id, "wf_mem", "1.0.0", "running", "{}", "/tmp", tenant_id),
        )
    conn.commit()


@pytest.fixture(autouse=True)
def _enabled(monkeypatch):
    """Default the kill-switch ON for these tests unless a test overrides it."""
    monkeypatch.setenv("AGENTOS_MEMORY_RUNTIME_ENABLED", "true")


class TestKillSwitch:
    def test_disabled_returns_no_memory(self, monkeypatch, seeded_conn):
        monkeypatch.setenv("AGENTOS_MEMORY_RUNTIME_ENABLED", "false")
        _seed_run(seeded_conn, "run_1", "tenant_a")
        monkeypatch.setattr(worker, "_connect_memory", lambda dsn: seeded_conn)
        tenant, mem, conn = worker._resolve_tenant_and_memory(_FakeStore(), "run_1")
        assert (tenant, mem, conn) == (None, None, None)


class TestResolve:
    def test_happy_path_attaches_working_store(self, monkeypatch, seeded_conn):
        _seed_run(seeded_conn, "run_1", "tenant_a")
        monkeypatch.setattr(worker, "_connect_memory", lambda dsn: seeded_conn)

        tenant, mem, conn = worker._resolve_tenant_and_memory(_FakeStore(), "run_1")
        assert tenant == "tenant_a"
        assert isinstance(mem, TypedMemoryStore)
        assert mem.tenant_id == "tenant_a"
        assert conn is seeded_conn
        # The attached store must actually work end-to-end (record + recall).
        mem.remember_episode("worker_x", "worker.action", {"k": "v"}, run_id="run_1")
        episodes = mem.recall_episodes("worker_x", run_id="run_1")
        assert len(episodes) == 1
        assert episodes[0]["event_type"] == "worker.action"

    def test_passes_dsn_from_store_to_connect(self, monkeypatch, seeded_conn):
        captured = {}
        _seed_run(seeded_conn, "run_1", "tenant_a")

        def _fake_connect(dsn):
            captured["dsn"] = dsn
            return seeded_conn

        monkeypatch.setattr(worker, "_connect_memory", _fake_connect)
        worker._resolve_tenant_and_memory(_FakeStore(), "run_1")
        assert captured["dsn"] == "postgresql://test/db"

    def test_run_without_tenant_returns_no_memory(self, monkeypatch, seeded_conn):
        # v3: runs.tenant_id is NOT NULL DEFAULT '' — "no tenant" is the '' marker.
        _seed_run(seeded_conn, "run_1", "")  # untagged tenant
        monkeypatch.setattr(worker, "_connect_memory", lambda dsn: seeded_conn)
        tenant, mem, conn = worker._resolve_tenant_and_memory(_FakeStore(), "run_1")
        assert (tenant, mem, conn) == (None, None, None)

    def test_unknown_run_returns_no_memory(self, monkeypatch, seeded_conn):
        monkeypatch.setattr(worker, "_connect_memory", lambda dsn: seeded_conn)
        tenant, mem, conn = worker._resolve_tenant_and_memory(_FakeStore(), "ghost")
        assert (tenant, mem, conn) == (None, None, None)


class TestDegradesOnError:
    def test_connect_failure_degrades(self, monkeypatch):
        def _boom(dsn):
            raise RuntimeError("db unreachable")

        monkeypatch.setattr(worker, "_connect_memory", _boom)
        # Must NOT raise — memory is best-effort enrichment.
        tenant, mem, conn = worker._resolve_tenant_and_memory(_FakeStore(), "run_1")
        assert (tenant, mem, conn) == (None, None, None)

    def test_missing_runs_table_degrades(self, monkeypatch, pg_store):
        # A connection whose schema has NO ``runs`` table → the resolver's SELECT
        # raises UndefinedTable → best-effort degrade to (None, None, None).
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(pg_store.dsn, row_factory=dict_row, autocommit=True)
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS scratch_empty")
            cur.execute("SET search_path TO scratch_empty")
        monkeypatch.setattr(worker, "_connect_memory", lambda dsn: conn)
        try:
            tenant, mem, out_conn = worker._resolve_tenant_and_memory(_FakeStore(), "run_1")
            assert (tenant, mem, out_conn) == (None, None, None)
        finally:
            conn.close()
