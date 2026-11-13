"""S2-6A debt burndown — migrations + workflow versions (real Postgres).

One test (group) per ledger line, each RED when its fix is reverted:

* TD-0385/0431 — every ``_status_vocab`` table exists after a full migrate (the dead
  ``worker_token_budget`` entry is gone, so the vocabulary no longer names a table
  nothing creates).
* TD-0386 — the audit-core FKs are declared by the owning DDL: present + VALID on a
  migrated DB, and RE-ASSERTED on a legacy DB that lacks them even when orphans
  exist (``NOT VALID`` — new writes protected — instead of the old silent skip).
* TD-0387 — the deploy gate and the API lifespan no longer call the no-op phase3.
* TD-0455(6) — ``workflow_versions.skill_refs`` has a GIN index the dependents
  query can use.
* TD-0441 — the workforce-seed loader writes ``workflow_versions`` through
  ``workflow_versions.publish_version``.
* TD-0541 — a digit-leading tenant gets a placeholder-owner name the registry
  accepts.
"""
from __future__ import annotations

import inspect

import psycopg
import pytest

AUDIT_FKS = {
    # name: (child table, ON DELETE code — pg_constraint.confdeltype)
    "worker_invocations_run_id_fkey": ("worker_invocations", "n"),      # SET NULL
    "worker_invocations_worker_id_fkey": ("worker_invocations", "a"),   # NO ACTION
    "contributions_run_id_fkey": ("contributions", "n"),
    "policy_decisions_invocation_id_fkey": ("policy_decisions", "n"),
    "handoff_events_run_id_fkey": ("handoff_events", "n"),
    "handoff_events_invocation_id_fkey": ("handoff_events", "n"),
}


def _fks(conn) -> dict[str, dict]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.conname, t.relname, c.confdeltype::text AS del, c.convalidated "
            "FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
            "WHERE c.contype = 'f' AND c.conname = ANY(%s)", (list(AUDIT_FKS),))
        return {r["conname"]: dict(r) for r in cur.fetchall()}


def _migrate(conn) -> None:
    from services.runtime import migrations

    migrations.apply(conn)


# ── TD-0385 / TD-0431 ────────────────────────────────────────────────────────

def test_every_status_vocab_table_exists_after_migration(pg_conn):
    from services.runtime.migrations._status_vocab import VOCAB

    with pg_conn.cursor() as cur:
        cur.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        live = {r["tablename"] for r in cur.fetchall()}
    missing = sorted(t for t in VOCAB if t not in live)
    assert not missing, f"_status_vocab names tables no migration creates: {missing}"


# ── TD-0386 ──────────────────────────────────────────────────────────────────

def test_audit_core_fks_declared_and_valid_on_a_migrated_db(pg_conn):
    live = _fks(pg_conn)
    assert set(live) == set(AUDIT_FKS), f"missing: {set(AUDIT_FKS) - set(live)}"
    for name, (table, deltype) in AUDIT_FKS.items():
        assert live[name]["relname"] == table
        assert live[name]["del"] == deltype, name
        assert live[name]["convalidated"], f"{name} must be VALID on a fresh DB"


def test_legacy_db_gets_the_fk_back_even_with_orphans(pg_conn):
    """A pre-existing table without the FK + a dangling row: the old module SKIPPED
    the FK (new writes unprotected). Now it lands NOT VALID, rejects new orphans,
    and validates on the next migrate once the legacy row is reconciled."""
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE handoff_events DROP CONSTRAINT handoff_events_run_id_fkey")
        cur.execute("ALTER TABLE policy_decisions "
                    "DROP CONSTRAINT policy_decisions_invocation_id_fkey")
        cur.execute("ALTER TABLE policy_decisions ALTER COLUMN invocation_id SET NOT NULL")
        cur.execute("INSERT INTO handoff_events (run_id, status) VALUES ('run_gone', 'x')")
        cur.execute("INSERT INTO policy_decisions (invocation_id, policy_name) "
                    "VALUES ('inv_gone', 'p')")
    pg_conn.commit()

    _migrate(pg_conn)
    _migrate(pg_conn)  # twice: idempotent, no error

    live = _fks(pg_conn)
    assert "handoff_events_run_id_fkey" in live
    assert live["handoff_events_run_id_fkey"]["convalidated"] is False
    assert live["policy_decisions_invocation_id_fkey"]["convalidated"] is False
    with pg_conn.cursor() as cur:
        cur.execute("SELECT is_nullable FROM information_schema.columns WHERE "
                    "table_name='policy_decisions' AND column_name='invocation_id'")
        assert cur.fetchone()["is_nullable"] == "YES"
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO handoff_events (run_id, status) "
                        "VALUES ('run_also_gone', 'x')")
    pg_conn.rollback()

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE handoff_events SET run_id = NULL WHERE run_id = 'run_gone'")
        cur.execute("UPDATE policy_decisions SET invocation_id = NULL "
                    "WHERE invocation_id = 'inv_gone'")
    pg_conn.commit()
    _migrate(pg_conn)
    live = _fks(pg_conn)
    assert live["handoff_events_run_id_fkey"]["convalidated"] is True
    assert live["policy_decisions_invocation_id_fkey"]["convalidated"] is True


# ── TD-0387 ──────────────────────────────────────────────────────────────────

def test_deploy_gate_and_lifespan_do_not_call_the_phase3_noop():
    from services.api import _app_bootstrap
    from services.runtime import migrate

    assert "migrations_phase3" not in inspect.getsource(migrate)
    assert "migrations_phase3" not in inspect.getsource(_app_bootstrap)


# ── TD-0455 (item 6) ─────────────────────────────────────────────────────────

def test_skill_refs_gin_index_exists_and_serves_the_dependents_probe(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT indexdef FROM pg_indexes WHERE tablename='workflow_versions' "
                    "AND indexname='idx_workflow_versions_skill_refs'")
        row = cur.fetchone()
        assert row is not None, "GIN index on workflow_versions.skill_refs missing"
        assert "gin" in row["indexdef"].lower()

        from services.runtime.skills.dependents import _DEPENDENTS_SQL

        cur.execute("SET LOCAL enable_seqscan = off")
        cur.execute("EXPLAIN " + _DEPENDENTS_SQL, ("fptshop", "sk_x", "sk_x"))
        plan = "\n".join(next(iter(r.values())) for r in cur.fetchall())
    pg_conn.rollback()
    assert "idx_workflow_versions_skill_refs" in plan, plan


# ── TD-0441 ──────────────────────────────────────────────────────────────────

def test_seed_loader_writes_versions_through_publish_version(pg_store, monkeypatch):
    from services.runtime import workflow_versions
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to
    from services.runtime.workforce_seed import load_pack, seed_worker_pack

    with pg_store._conn() as conn:
        apply_to(conn)
    mcp_policy.invalidate_policy_cache()

    calls: list[str] = []
    real = workflow_versions.publish_version

    def _spy(cur, workflow_id, *a, **kw):
        calls.append(workflow_id)
        return real(cur, workflow_id, *a, **kw)

    monkeypatch.setattr(workflow_versions, "publish_version", _spy)
    pack = load_pack("hr-leave-request")
    seed_worker_pack(pg_store, pack, tenant_id="fptshop")
    wf_id = str(pack["workflow"]["id"])
    assert calls == [wf_id]

    with pg_store._conn() as conn:
        row = pg_store._fetchone(
            conn, "SELECT v.id, v.published_by, w.current_version_id FROM workflow_versions v "
                  "JOIN workflows w ON w.id = v.workflow_id WHERE v.workflow_id = ?", (wf_id,))
    assert row["published_by"] == "seed"
    assert row["current_version_id"] == row["id"]

    seed_worker_pack(pg_store, pack, tenant_id="fptshop")  # idempotent: no 2nd version
    assert calls == [wf_id]


# ── TD-0541 ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tenant", ["123shop", "9", "fptshop", "long_chau", ""])
def test_placeholder_owner_name_passes_the_registry_rule(tenant):
    from services.runtime.migrations.workflow_owner_backfill import unassigned_worker_name
    from services.runtime.workers.registry import _validate_display_name

    name = unassigned_worker_name(tenant)
    assert _validate_display_name(name) == name


def test_backfill_creates_a_valid_owner_for_a_digit_leading_tenant(pg_conn):
    from services.runtime.migrations.workflow_owner_backfill import (
        ensure_unassigned_worker,
    )
    from services.runtime.workers.registry import _validate_display_name

    with pg_conn.cursor() as cur:
        worker_id = ensure_unassigned_worker(cur, "123shop")
        cur.execute("SELECT display_name FROM workers WHERE worker_id = %s", (worker_id,))
        name = cur.fetchone()["display_name"]
    pg_conn.rollback()
    assert _validate_display_name(name) == name
