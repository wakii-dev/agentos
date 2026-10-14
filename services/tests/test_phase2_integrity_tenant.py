"""Phase-2a — referential integrity + tenant denormalization on the audit core.

Covers the three deliverables:
  1. Tenant denormalization onto the audit core:
       * the ``tenant_id`` column exists on agent_invocations / contributions /
         handoff_events (self-healed in the SQLite test schema);
       * write sites stamp it (agents runtime, rerun route, task completion);
       * the Postgres backfill SQL resolves NULL rows via the run's tenant.
  2. FK migration logic (audit_core_fk): idempotent + skip-safe on orphans; the
     0-orphan FKs' add-logic fires, the orphaned FK skips with a warning (the
     live policy_decisions.invocation_id has legacy orphans → it skips).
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
                       "ON CONFLICT (id) DO NOTHING", (wf_id, "n", "active"))


def _seed_agent(store, agent_id: str, archetype: str = "tax_calc") -> None:
    """Seed an ``agents`` row so an invocation's ``agent_id`` FK is satisfied. PG
    enforces ``agent_invocations.agent_id → agents.agent_id`` (RESTRICT)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
                       "ON CONFLICT (agent_id) DO NOTHING", (agent_id, archetype))


# ── Deliverable 1: column present + write-site stamping ──────────────────────

def test_audit_core_tables_have_tenant_id_column(pg_store):
    s = pg_store
    with s._conn() as c:
        for tbl in ("agent_invocations", "contributions", "handoff_events"):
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
    tasks_repo.complete_task(s, task["id"], agent_id="reconcile_bi_cqt_v1")
    with s._conn() as c:
        row = s._fetchone(
            c, "SELECT tenant_id FROM contributions WHERE task_id=?", (task["id"],)
        )
    assert row["tenant_id"] == "fptshop"


@pytest.mark.asyncio
async def test_agent_runtime_stamps_tenant_on_invocation_and_contribution(pg_store):
    """The agent-runtime hot path carries ctx.tenant_id → it must land on the
    invocation + contribution rows it writes."""
    from services.runtime.agents.runtime import AgentContext, AgentRuntime
    from services.runtime.agents.registry import AgentSpec

    s = pg_store
    # PG enforces agent_invocations.agent_id → agents (RESTRICT) and
    # agent_invocations/contributions.run_id → runs (SET NULL): seed the agent and
    # use a REAL run id (the fabricated "run_p2" the SQLite shim allowed would now
    # violate the run FK).
    _seed_agent(s, "reconcile_bi_cqt_v1")
    _ensure_wf(s, "wf_p2")
    rid = s.create_run("wf_p2", "1.0", {"chain": "long_chau"}, "ws", "u")
    rt = AgentRuntime(store=s)
    spec = AgentSpec(
        agent_id="reconcile_bi_cqt_v1", display_name="An Hoa",
        )
    ctx = AgentContext(
        run_id=rid, task_id="step1", attempt=1, tenant_id="long_chau",
        invocation_id="inv_p2",
    )
    rt._record_invocation_start(spec, ctx, "inv_p2")
    rt._persist_contribution(spec, ctx, "inv_p2")
    with s._conn() as c:
        inv = s._fetchone(
            c, "SELECT tenant_id FROM agent_invocations WHERE invocation_id=?",
            ("inv_p2",),
        )
        contrib = s._fetchone(
            c, "SELECT tenant_id FROM contributions WHERE invocation_id=?",
            ("inv_p2",),
        )
    assert inv["tenant_id"] == "long_chau"
    assert contrib["tenant_id"] == "long_chau"


# ── Deliverable 2: FK migration logic (idempotent + skip-safe) ───────────────


class _FakeCursor:
    """Minimal psycopg-cursor stand-in recording executed SQL + scripted results
    for the constraint-exists + orphan-count queries."""

    def __init__(self, *, constraint_present: bool, orphans_by_table: dict[str, int]):
        self._constraint_present = constraint_present
        self._orphans_by_table = orphans_by_table
        self.executed: list[str] = []
        self._next: object | None = None

    def execute(self, sql, params=None):
        self.executed.append(sql)
        norm = " ".join(sql.split())
        if "information_schema.table_constraints" in norm:
            self._next = (1,) if self._constraint_present else None
            return
        if "count(*)" in norm.lower():
            # Pick the orphan count by the child table named in the FROM clause.
            count = 0
            for tbl, n in self._orphans_by_table.items():
                if f"FROM {tbl} " in norm or f"from {tbl} " in norm.lower():
                    count = n
                    break
            self._next = (count,)
            return
        self._next = None

    def fetchone(self):
        return self._next


class _FakeConn:
    def __init__(self, cur: _FakeCursor):
        self._cur = cur
        self.committed = False

    def cursor(self):
        outer = self

        class _Ctx:
            def __enter__(self_inner):
                return outer._cur

            def __exit__(self_inner, *a):
                return False

        return _Ctx()

    def commit(self):
        self.committed = True


def test_fk_migration_adds_when_zero_orphans():
    from services.runtime.migrations import audit_core_fk

    cur = _FakeCursor(constraint_present=False, orphans_by_table={
        "agent_invocations": 0, "contributions": 0, "policy_decisions": 0,
    })
    conn = _FakeConn(cur)
    audit_core_fk.apply_postgres(conn)
    joined = " ".join(" ".join(s.split()) for s in cur.executed)
    # All four FKs are ADDed (0 orphans everywhere).
    assert "ADD CONSTRAINT agent_invocations_run_id_fkey" in joined
    assert "ON DELETE SET NULL" in joined
    assert "ADD CONSTRAINT agent_invocations_agent_id_fkey" in joined
    assert "ON DELETE RESTRICT" in joined
    assert "ADD CONSTRAINT contributions_run_id_fkey" in joined
    assert "ADD CONSTRAINT policy_decisions_invocation_id_fkey" in joined
    # policy_decisions.invocation_id is made nullable first (so SET NULL is valid).
    assert "ALTER COLUMN invocation_id DROP NOT NULL" in joined
    assert conn.committed


def test_fk_migration_skips_orphaned_policy_decisions(caplog):
    """Mirrors the LIVE DB: policy_decisions.invocation_id has orphans → that FK
    must SKIP (logged), while the 0-orphan FKs still ADD. The orphan rows are
    never deleted by the migration."""
    from services.runtime.migrations import audit_core_fk

    cur = _FakeCursor(constraint_present=False, orphans_by_table={
        "agent_invocations": 0, "contributions": 0, "policy_decisions": 5,
    })
    conn = _FakeConn(cur)
    with caplog.at_level("WARNING"):
        audit_core_fk.apply_postgres(conn)
    joined = " ".join(" ".join(s.split()) for s in cur.executed)
    # 0-orphan FKs added…
    assert "ADD CONSTRAINT agent_invocations_run_id_fkey" in joined
    assert "ADD CONSTRAINT contributions_run_id_fkey" in joined
    # …orphaned FK NOT added.
    assert "ADD CONSTRAINT policy_decisions_invocation_id_fkey" not in joined
    # No DELETE of orphan rows.
    assert "DELETE" not in joined.upper().replace("ON DELETE", "")
    assert any("policy_decisions_invocation_id_fkey NOT added" in r.message
               for r in caplog.records)


def test_fk_migration_idempotent_fast_path():
    """When constraints already exist, nothing is added (no ADD CONSTRAINT)."""
    from services.runtime.migrations import audit_core_fk

    cur = _FakeCursor(constraint_present=True, orphans_by_table={})
    conn = _FakeConn(cur)
    audit_core_fk.apply_postgres(conn)
    joined = " ".join(" ".join(s.split()) for s in cur.executed)
    assert "ADD CONSTRAINT" not in joined
    # Child-side indexes are still ensured (idempotent CREATE INDEX IF NOT EXISTS).
    assert "CREATE INDEX IF NOT EXISTS idx_agent_invocations_run" in joined


# ── Deliverable 3: fail-closed DSN ───────────────────────────────────────────

def test_select_backend_raises_non_postgres_non_test(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AGENTOPS_DB_URL", "")
    with pytest.raises(RuntimeError, match="postgresql"):
        _store_base.select_backend(lambda dsn: "PG", lambda: "MEM")


def test_select_backend_memory_in_pytest_mode(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.setenv("PYTEST_CURRENT_TEST", "x::y")
    monkeypatch.setenv("AGENTOPS_DB_URL", "")
    assert _store_base.select_backend(lambda dsn: "PG", lambda: "MEM") == "MEM"


def test_select_backend_memory_for_sqlite_dsn(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AGENTOPS_DB_URL", "sqlite:////tmp/x.sqlite")
    assert _store_base.select_backend(lambda dsn: "PG", lambda: "MEM") == "MEM"


def test_select_backend_postgres(monkeypatch):
    from services.runtime import _store_base

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AGENTOPS_DB_URL", "postgresql://u:p@h:5432/d")
    assert _store_base.select_backend(lambda dsn: f"PG:{dsn}", lambda: "MEM").startswith("PG:")
