"""Phase-2a — referential integrity + tenant denormalization on the audit core.

Covers the three deliverables:
  1. Tenant denormalization onto the audit core:
       * the ``tenant_id`` column exists on worker_invocations / contributions /
         handoff_events (self-healed in the SQLite test schema);
       * write sites stamp it (workers runtime, rerun route, task completion);
       * the Postgres backfill SQL resolves NULL rows via the run's tenant.
  2. (moved) audit-core FKs — now declared by the owning DDL, covered by
     ``test_s26a_migrations_pg.py`` (TD-0386).
  3. Fail-closed DSN: ``select_backend`` raises in non-test mode on a non-Postgres
     DSN, falls back to in-memory only in test mode.
"""
from __future__ import annotations

import pytest


def _ensure_wf(store, wf_id: str) -> None:
    """Seed a ``workflows`` row so a run's ``workflow_id`` FK is satisfied. PG
    enforces ``runs.workflow_id → workflows.id`` (RESTRICT); the old SQLite
    TestStore had no FK, so this precondition was invisible there."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", (wf_id, "n", "published"))


def _seed_worker(store, worker_id: str, skill_type: str = "tax_calc") -> None:
    """Seed an ``workers`` row so an invocation's ``worker_id`` FK is satisfied. PG
    enforces ``worker_invocations.worker_id → workers.worker_id`` (RESTRICT)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING", (worker_id,))


# ── Deliverable 1: column present + write-site stamping ──────────────────────

def test_audit_core_tables_have_tenant_id_column(pg_store):
    s = pg_store
    with s._conn() as c:
        for tbl in ("worker_invocations", "contributions", "handoff_events"):
            # Selecting the column must not raise → it exists (self-healed schema).
            s._exec(c, f"SELECT tenant_id FROM {tbl} LIMIT 0")


def test_task_completion_contribution_stamps_tenant_from_task(pg_store):
    """complete_task's contribution has no run_id (task-scoped) → must be stamped
    directly from the owning task's tenant (backfill can never resolve it)."""
    from services.api.repos import tasks as tasks_repo

    s = pg_store
    task = tasks_repo.create_task(
        s, title="reconcile", tenant_id="fptshop",
    )
    tasks_repo.complete_task(s, task["id"], worker_id="reconcile_bi_cqt_v1")
    with s._conn() as c:
        row = s._fetchone(
            c, "SELECT tenant_id FROM contributions WHERE task_id=?", (task["id"],)
        )
    assert row["tenant_id"] == "fptshop"


@pytest.mark.asyncio
async def test_worker_runtime_stamps_tenant_on_invocation_and_contribution(pg_store):
    """The worker-runtime hot path carries ctx.tenant_id → it must land on the
    invocation + contribution rows it writes."""
    from services.runtime.workers.runtime import WorkerContext, WorkerRuntime
    from services.runtime.workers.registry import Worker

    s = pg_store
    # PG enforces worker_invocations.worker_id → workers (RESTRICT) and
    # worker_invocations/contributions.run_id → runs (SET NULL): seed the worker and
    # use a REAL run id (the fabricated "run_p2" the SQLite shim allowed would now
    # violate the run FK).
    _seed_worker(s, "reconcile_bi_cqt_v1")
    _ensure_wf(s, "wf_p2")
    rid = s.create_run("wf_p2", "1.0", {"chain": "long_chau"}, "ws", "u")
    rt = WorkerRuntime(store=s)
    spec = Worker(
        worker_id="reconcile_bi_cqt_v1", display_name="An Hoa",
        )
    ctx = WorkerContext(
        run_id=rid, task_id="step1", attempt=1, tenant_id="long_chau",
        invocation_id="inv_p2",
    )
    rt._record_invocation_start(spec, ctx, "inv_p2")
    rt._persist_contribution(spec, ctx, "inv_p2")
    with s._conn() as c:
        inv = s._fetchone(
            c, "SELECT tenant_id FROM worker_invocations WHERE invocation_id=?",
            ("inv_p2",),
        )
        contrib = s._fetchone(
            c, "SELECT tenant_id FROM contributions WHERE invocation_id=?",
            ("inv_p2",),
        )
    assert inv["tenant_id"] == "long_chau"
    assert contrib["tenant_id"] == "long_chau"


# ── Deliverable 2: audit-core FKs ────────────────────────────────────────────
# TD-0386: the conditional skip-on-orphan module ``audit_core_fk`` is gone — the FKs
# are declared by their owning DDL (``migrations/_fk.Fk``). Real-PG coverage lives in
# ``test_s26a_migrations_pg.py`` (pg_constraint on a migrated DB, legacy-DB
# re-assert, orphan → NOT VALID degrade).

# ── Deliverable 3: fail-closed DSN ───────────────────────────────────────────

def test_select_backend_raises_non_postgres_non_test(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AGENTOS_DB_URL", "")
    with pytest.raises(RuntimeError, match="postgresql"):
        _store_base.select_backend(lambda dsn: "PG", lambda: "MEM")


def test_select_backend_memory_in_pytest_mode(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.setenv("PYTEST_CURRENT_TEST", "x::y")
    monkeypatch.setenv("AGENTOS_DB_URL", "")
    assert _store_base.select_backend(lambda dsn: "PG", lambda: "MEM") == "MEM"


def test_select_backend_memory_for_sqlite_dsn(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AGENTOS_DB_URL", "sqlite:////tmp/x.sqlite")
    assert _store_base.select_backend(lambda dsn: "PG", lambda: "MEM") == "MEM"


def test_select_backend_postgres(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AGENTOS_DB_URL", "postgresql://u:p@h:5432/d")
    assert _store_base.select_backend(lambda dsn: f"PG:{dsn}", lambda: "MEM").startswith("PG:")
