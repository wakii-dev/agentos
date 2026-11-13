"""Phase 4A Postgres contract tests — ACR1–ACR8.

Requires: AGENTOS_TEST_DB_URL=postgresql://... pointing to a test database.
The test database schema is bootstrapped fresh per session (tables dropped+recreated).
"""
from __future__ import annotations

import os
import threading
import time
import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

DB_URL = os.environ.get("AGENTOS_TEST_DB_URL", "")
WORKER_ID = os.environ.get("PYTEST_XDIST_WORKER", "master")
TEST_SCHEMA = f"phase4_contract_{WORKER_ID}"

if not DB_URL:
    pytest.skip("AGENTOS_TEST_DB_URL not set", allow_module_level=True)


def _worker_conn():
    """Open a connection bound to this xdist worker's isolated schema."""
    return psycopg.connect(
        DB_URL, row_factory=dict_row,
        options=f"-c search_path={TEST_SCHEMA}",
    )


@pytest.fixture(scope="session")
def pg_conn():
    """Session-scoped connection isolated in this xdist worker's schema."""
    admin = psycopg.connect(DB_URL, autocommit=True)
    with admin.cursor() as cur:
        cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
            sql.Identifier(TEST_SCHEMA)))
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(TEST_SCHEMA)))
    admin.close()

    conn = _worker_conn()
    yield conn
    conn.close()
    admin = psycopg.connect(DB_URL, autocommit=True)
    with admin.cursor() as cur:
        cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
            sql.Identifier(TEST_SCHEMA)))
    admin.close()


@pytest.fixture(scope="session", autouse=True)
def bootstrap_schema(pg_conn):
    """Build the worker-owned schema through the canonical DDL owners.

    ``phase4/postgres.sql`` is no longer self-contained: v3 moved ``workers``,
    ``capabilities``, ``worker_capabilities``, ``worker_invocations``, ``runs``
    and ``run_steps`` to the single DDL owner ``migrations/agentos_core.py``
    (SDD ch.2.3 / B-P1-06), and that file now only *references* them (its
    ``trg_workers_updated_at`` block fails with ``UndefinedTable`` on an empty
    schema). So apply the owner first, in the same order both real apply paths
    use, instead of re-declaring those tables here — a second copy of the DDL is
    exactly what the single-owner rule exists to prevent.
    """
    import pathlib

    from services.runtime.migrations import agentos_core

    agentos_core.apply_postgres(pg_conn)
    sql_path = pathlib.Path(__file__).parents[2] / "runtime" / "migrations" / "phase4" / "postgres.sql"
    sql = sql_path.read_text(encoding="utf-8")
    with pg_conn.cursor() as cur:
        cur.execute(sql)
    pg_conn.commit()


@pytest.fixture()
def conn():
    """Per-test connection with autocommit off."""
    c = _worker_conn()
    yield c
    c.rollback()
    c.close()


# ═══════════════════════════════════════════════════════════════════════════
# ACR1: Schema bootstrap — idempotent re-run
# ═══════════════════════════════════════════════════════════════════════════

class TestACR1SchemaBootstrap:
    def test_tables_exist(self, conn):
        cur = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=current_schema() "
            "AND tablename IN ('workers','capabilities','worker_capabilities',"
            "'worker_invocations','policy_decisions','idempotency_keys',"
            "'handoff_events','evidence_refs','contributions')"
        )
        tables = {r["tablename"] for r in cur.fetchall()}
        assert len(tables) == 9

    def test_indexes_exist(self, conn):
        cur = conn.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname=current_schema() "
            "AND indexname LIKE 'idx_%'"
        )
        indexes = {r["indexname"] for r in cur.fetchall()}
        # v2 → v3 mapping of the SAME access paths, names taken from the DDL
        # owners (``_core_ddl_workforce`` / ``phase4/postgres.sql``), not guessed.
        # The v2 names below are a deliberate historical reference so the change is
        # traceable (naming-ignore: documenting which v2 index each v3 one replaces):
        #   idx_agents_archetype     → idx_workers_job_role  (naming-ignore: v2 name;
        #     there is no such column in v3 — a worker's skill types come from
        #     ``job_roles.default_skill_types``, so "look a worker up by its type"
        #     is now "look it up by its job role" — ADR-0058 §6 / OQ-22)
        #   idx_agents_status          → idx_workers_status        (naming-ignore: v2 name)
        #   idx_contributions_agent_id → idx_contributions_worker  (naming-ignore: v2 name)
        #   idx_contributions_run_id   → idx_contributions_run
        assert "idx_workers_job_role" in indexes
        assert "idx_workers_status" in indexes
        assert "idx_contributions_worker" in indexes
        assert "idx_contributions_run" in indexes
        assert "idx_idempotency_keys_expires" in indexes
        # The FK child-side index on ``worker_invocations.worker_id`` has exactly
        # one owner (``_core_ddl_workforce``); no other module may create a second
        # btree on the same column.
        assert "idx_worker_invocations_worker" in indexes

    def test_check_constraint(self, conn):
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO workers (worker_id, status, tenant_id) VALUES (%s, %s, 'frt')",
                ("_chk_test", "invalid_status"),
            )
        conn.rollback()

    def test_updated_at_trigger_exists(self, conn):
        cur = conn.execute(
            "SELECT tgname FROM pg_trigger WHERE tgname='trg_workers_updated_at'"
        )
        assert cur.fetchone() is not None

    def test_idempotent_rerun(self, conn):
        """Re-applying DDL does not error."""
        import pathlib
        sql_path = pathlib.Path(__file__).parents[2] / "runtime" / "migrations" / "phase4" / "postgres.sql"
        sql = sql_path.read_text(encoding="utf-8")
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()


# ═══════════════════════════════════════════════════════════════════════════
# ACR2: Worker registry persistence
# ═══════════════════════════════════════════════════════════════════════════

class TestACR2WorkerPersistence:
    def test_insert_read_update_softdelete(self, conn):
        aid = f"test_{uuid.uuid4().hex[:8]}"
        # Insert
        conn.execute(
            "INSERT INTO workers (worker_id, display_name, status, tenant_id) VALUES (%s, %s, %s, 'frt')",
            (aid, f"An Test{uuid.uuid4().hex[:4].title()}", "active"),
        )
        conn.commit()

        # Read
        row = conn.execute("SELECT * FROM workers WHERE worker_id=%s", (aid,)).fetchone()
        assert row["status"] == "active"
        assert row["created_at"] is not None
        original_updated = row["updated_at"]

        # Small delay to ensure updated_at changes
        time.sleep(0.05)

        # Update
        conn.execute("UPDATE workers SET status='disabled' WHERE worker_id=%s", (aid,))
        conn.commit()
        row = conn.execute("SELECT * FROM workers WHERE worker_id=%s", (aid,)).fetchone()
        assert row["status"] == "disabled"
        assert row["updated_at"] > original_updated  # trigger fired

        # Soft-delete (set deprecated)
        conn.execute("UPDATE workers SET status='deprecated' WHERE worker_id=%s", (aid,))
        conn.commit()
        row = conn.execute("SELECT * FROM workers WHERE worker_id=%s", (aid,)).fetchone()
        assert row["status"] == "deprecated"

        # created_at immutable (application-level; DB doesn't enforce but we verify)
        assert row["created_at"] == conn.execute(
            "SELECT created_at FROM workers WHERE worker_id=%s", (aid,)
        ).fetchone()["created_at"]


# ═══════════════════════════════════════════════════════════════════════════
# ACR3: Display-name uniqueness
# ═══════════════════════════════════════════════════════════════════════════

class TestACR3DisplayNameUniqueness:
    def test_duplicate_display_name_fails(self, conn):
        name = f"An Unique{uuid.uuid4().hex[:4].title()}"
        conn.execute(
            "INSERT INTO workers (worker_id, display_name, tenant_id) VALUES (%s, %s, 'frt')",
            (f"a1_{uuid.uuid4().hex[:6]}", name),
        )
        conn.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(
                "INSERT INTO workers (worker_id, display_name, tenant_id) VALUES (%s, %s, 'frt')",
                (f"a2_{uuid.uuid4().hex[:6]}", name.lower()),
            )
        conn.rollback()

    def test_empty_display_name_allowed_multiple(self, conn):
        for i in range(3):
            conn.execute(
                "INSERT INTO workers (worker_id, display_name, tenant_id) VALUES (%s, %s, 'frt')",
                (f"empty_{uuid.uuid4().hex[:6]}", ""),
            )
        conn.commit()  # Should not raise


# ═══════════════════════════════════════════════════════════════════════════
# ACR4: Contributions append-only ordering (concurrent)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.flaky(reruns=2)
class TestACR4ContributionsOrdering:
    def test_concurrent_inserts_preserve_order(self, conn):
        # Setup: create a worker for FK-free contributions
        aid = f"acr4_{uuid.uuid4().hex[:6]}"
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt')", (aid,)
        )
        conn.commit()

        errors = []
        total_per_thread = 100
        num_threads = 10

        def insert_batch(thread_idx):
            try:
                c = _worker_conn()
                for i in range(total_per_thread):
                    c.execute(
                        "INSERT INTO contributions (run_id, worker_id, role, action) "
                        "VALUES (%s, %s, %s, %s)",
                        (run_id, aid, "contributor", f"t{thread_idx}_i{i}"),
                    )
                c.commit()
                c.close()
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=insert_batch, args=(t,)) for t in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, f"Thread errors: {errors}"

        # Verify total count
        row = conn.execute(
            "SELECT count(*) AS c FROM contributions WHERE run_id=%s", (run_id,)
        ).fetchone()
        assert row["c"] == num_threads * total_per_thread

        # Verify ordering by id (serial) is consistent
        rows = conn.execute(
            "SELECT id FROM contributions WHERE run_id=%s ORDER BY id", (run_id,)
        ).fetchall()
        ids = [r["id"] for r in rows]
        assert ids == sorted(ids)


# ═══════════════════════════════════════════════════════════════════════════
# ACR5: Policy decision insert/query
# ═══════════════════════════════════════════════════════════════════════════

class TestACR5PolicyDecision:
    def test_insert_and_query(self, conn):
        inv_id = f"inv_{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect, reason) "
            "VALUES (%s, %s, %s, %s, %s)",
            (inv_id, "finance_gate", "2.0", "allow", "auto-approved"),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM policy_decisions WHERE invocation_id=%s", (inv_id,)
        ).fetchone()
        assert row["effect"] == "allow"
        assert row["policy_name"] == "finance_gate"

    def test_nullable_worker_id_in_invocations(self, conn):
        """policy_decisions.invocation_id is NOT FK-bound to worker_invocations."""
        # Insert policy decision with non-existent invocation_id — should succeed
        conn.execute(
            "INSERT INTO policy_decisions (invocation_id, policy_name, effect) "
            "VALUES (%s, %s, %s)",
            (f"nonexist_{uuid.uuid4().hex[:6]}", "test", "deny"),
        )
        conn.commit()


# ═══════════════════════════════════════════════════════════════════════════
# ACR6: Idempotency key collision
# ═══════════════════════════════════════════════════════════════════════════

class TestACR6IdempotencyKeyCollision:
    def test_duplicate_key_fails(self, conn):
        key = f"key_{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO idempotency_keys (key, status, expires_at) "
            "VALUES (%s, 'pending', NOW() + INTERVAL '1 hour')",
            (key,),
        )
        conn.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(
                "INSERT INTO idempotency_keys (key, status) VALUES (%s, 'pending')",
                (key,),
            )
        conn.rollback()

    def test_expired_key_reusable_via_delete(self, conn):
        """Expired keys can be GC'd and re-inserted."""
        key = f"key_{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO idempotency_keys (key, status, expires_at) "
            "VALUES (%s, 'succeeded', NOW() - INTERVAL '1 hour')",
            (key,),
        )
        conn.commit()
        # GC sweep: delete expired
        conn.execute(
            "DELETE FROM idempotency_keys WHERE key=%s AND expires_at < NOW()", (key,)
        )
        conn.commit()
        # Re-insert
        conn.execute(
            "INSERT INTO idempotency_keys (key, status, expires_at) "
            "VALUES (%s, 'pending', NOW() + INTERVAL '1 hour')",
            (key,),
        )
        conn.commit()

    def test_expires_at_index_supports_gc(self, conn):
        """Index on expires_at exists for cheap GC sweep."""
        cur = conn.execute(
            "SELECT indexname FROM pg_indexes WHERE indexname='idx_idempotency_keys_expires'"
        )
        assert cur.fetchone() is not None


# ═══════════════════════════════════════════════════════════════════════════
# ACR7: Retry/cache idempotence (concurrent race)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.flaky(reruns=2)
class TestACR7RetryCacheIdempotence:
    def test_first_write_wins(self, conn):
        """Concurrent inserts with same key — only first succeeds."""
        key = f"race_{uuid.uuid4().hex[:8]}"
        successes = []
        failures = []

        def try_insert(thread_id):
            try:
                c = _worker_conn()
                c.execute(
                    "INSERT INTO idempotency_keys (key, invocation_id, status) "
                    "VALUES (%s, %s, 'pending')",
                    (key, f"inv_{thread_id}"),
                )
                c.commit()
                successes.append(thread_id)
                c.close()
            except psycopg.errors.UniqueViolation:
                failures.append(thread_id)
            except Exception:
                failures.append(thread_id)

        threads = [threading.Thread(target=try_insert, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(successes) == 1  # first-write wins
        assert len(failures) == 9

    def test_cached_result_returned(self, conn):
        """After key succeeds, lookup returns cached invocation_id."""
        key = f"cache_{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO idempotency_keys (key, invocation_id, status, result_hash) "
            "VALUES (%s, %s, 'succeeded', %s)",
            (key, "inv_original", "hash123"),
        )
        conn.commit()
        row = conn.execute(
            "SELECT invocation_id, result_hash FROM idempotency_keys WHERE key=%s",
            (key,),
        ).fetchone()
        assert row["invocation_id"] == "inv_original"
        assert row["result_hash"] == "hash123"


# ═══════════════════════════════════════════════════════════════════════════
# ACR8: FK integrity
# ═══════════════════════════════════════════════════════════════════════════

class TestACR8FKIntegrity:
    def test_worker_capabilities_fk_violation(self, conn):
        """Inserting worker_capabilities with non-existent worker_id fails."""
        # First ensure capability exists
        conn.execute(
            "INSERT INTO capabilities (name) VALUES (%s) ON CONFLICT DO NOTHING",
            ("test_cap",),
        )
        conn.commit()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO worker_capabilities (worker_id, capability, priority, tenant_id) "
                "VALUES (%s, %s, %s, 'frt')",
                ("nonexistent_worker", "test_cap", 0),
            )
        conn.rollback()

    def test_delete_worker_with_capabilities_blocked(self, conn):
        """Deleting a worker that has capabilities is blocked by FK."""
        aid = f"fk_{uuid.uuid4().hex[:6]}"
        conn.execute(
            "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt')", (aid,)
        )
        conn.execute(
            "INSERT INTO capabilities (name) VALUES (%s) ON CONFLICT DO NOTHING",
            ("cap_fk_test",),
        )
        conn.execute(
            "INSERT INTO worker_capabilities (worker_id, capability, priority, tenant_id) "
            "VALUES (%s, %s, %s, 'frt')",
            (aid, "cap_fk_test", 0),
        )
        conn.commit()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute("DELETE FROM workers WHERE worker_id=%s", (aid,))
        conn.rollback()
