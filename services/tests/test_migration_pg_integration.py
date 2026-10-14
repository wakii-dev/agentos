"""Postgres integration tests for the Phase-3a migrations (index_hygiene +
status_checks), run ONLY against an EXPLICIT, throwaway test database.

These exercise the real DDL (``pg_index``/``pg_class`` catalog probes, ``ALTER TABLE
... ADD CONSTRAINT ... NOT VALID``, ``VALIDATE CONSTRAINT`` inside a SAVEPOINT, the
``<> ALL`` offender diagnostic) end-to-end.

SAFETY / ISOLATION:
  * They run ONLY when ``AGENTOPS_TEST_PG_URL`` is set (a dedicated test server the
    operator opts into); otherwise the whole module is skipped. They do NOT use
    ``AGENTOPS_DB_URL`` and never touch shared/dev infrastructure by default.
  * Each test connects to that server, creates a UNIQUELY-named throwaway database,
    builds only the minimal tables it needs, runs the migration, asserts, and DROPs
    the database in teardown. No shared schema is mutated.

Run locally against a disposable Postgres, e.g.:
    AGENTOPS_TEST_PG_URL=postgresql://user:pass@localhost:5432/postgres \
        .venv/bin/pytest services/tests/test_migration_pg_integration.py -n0 -q
"""
from __future__ import annotations

import os
import uuid

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
psycopg = pytest.importorskip("psycopg") if _PG_URL else None

pytestmark = pytest.mark.skipif(
    not _PG_URL,
    reason="AGENTOPS_TEST_PG_URL not set — Postgres integration tests skipped "
           "(unit logic is covered by test_migration_index_status_logic.py)",
)


def _split_dsn(dsn: str) -> tuple[str, str]:
    """Return (admin_dsn_to_postgres_db, base_without_dbname)."""
    head, _, _tail = dsn.rpartition("/")
    return head + "/postgres", head


@pytest.fixture
def pg_db():
    """Create a throwaway DB, yield a connection to it, drop it afterwards."""
    from psycopg.rows import dict_row

    admin_dsn, base = _split_dsn(_PG_URL)
    dbname = f"agentops_test_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(admin_dsn, autocommit=True)
    try:
        admin.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        admin.close()

    conn = psycopg.connect(f"{base}/{dbname}", row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.close()
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        finally:
            admin.close()


def _index_names(conn, table: str) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT indexname FROM pg_indexes WHERE tablename = %s", (table,))
        return {r["indexname"] for r in cur.fetchall()}


def _constraint_exists(conn, table: str, name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM information_schema.table_constraints "
            "WHERE table_name=%s AND constraint_name=%s AND constraint_type='CHECK'",
            (table, name))
        return cur.fetchone() is not None


def _constraint_is_valid(conn, name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT convalidated FROM pg_constraint WHERE conname=%s", (name,))
        row = cur.fetchone()
        return bool(row and row["convalidated"])


def _foreign_key_exists(conn, table: str, name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM information_schema.table_constraints "
            "WHERE table_schema='domain' AND table_name=%s AND constraint_name=%s "
            "AND constraint_type='FOREIGN KEY'",
            (table, name),
        )
        return cur.fetchone() is not None


# ─────────────────────────── period dataset ──────────────────────────────

@pytest.mark.parametrize(
    ("portal_ddl", "expected_error_name"),
    [
        (None, "UndefinedTable"),
        (
            "CREATE TABLE portal_catalog (tenant_id TEXT, source_system TEXT)",
            "InvalidForeignKey",
        ),
    ],
)
def test_period_dataset_migration_fails_closed_without_portal_prerequisite(
    pg_db, portal_ddl, expected_error_name
):
    from services.runtime.migrations.domain_period_dataset import apply_postgres

    with pg_db.cursor() as cur:
        cur.execute("CREATE SCHEMA domain")
        if portal_ddl:
            cur.execute(portal_ddl)
    pg_db.commit()

    with pytest.raises(getattr(psycopg.errors, expected_error_name)):
        apply_postgres(pg_db)

    with pg_db.cursor() as cur:
        cur.execute("SELECT to_regclass('domain.dataset_catalog') AS relation")
        assert cur.fetchone()["relation"] is None


def test_period_dataset_migration_installs_required_fk_idempotently(pg_db):
    from services.runtime.migrations.domain_period_dataset import apply_postgres

    with pg_db.cursor() as cur:
        cur.execute("CREATE SCHEMA domain")
        cur.execute(
            "CREATE TABLE portal_catalog ("
            "tenant_id TEXT NOT NULL, source_system TEXT NOT NULL, "
            "PRIMARY KEY (tenant_id, source_system))"
        )
    pg_db.commit()

    apply_postgres(pg_db)
    apply_postgres(pg_db)

    assert _foreign_key_exists(
        pg_db, "dataset_catalog", "dataset_catalog_portal_fk"
    )


def test_dataset_completeness_migration_is_idempotent_and_enforces_daily_accounting(pg_db):
    from services.runtime.migrations.dataset_completeness import apply_postgres as apply_coverage
    from services.runtime.migrations.domain_period_dataset import apply_postgres as apply_dataset

    with pg_db.cursor() as cur:
        cur.execute("CREATE SCHEMA domain")
        cur.execute(
            "CREATE TABLE portal_catalog (tenant_id TEXT NOT NULL, "
            "source_system TEXT NOT NULL, PRIMARY KEY (tenant_id, source_system))"
        )
        cur.execute("INSERT INTO portal_catalog VALUES ('t', 'p')")
    pg_db.commit()
    apply_dataset(pg_db)
    apply_coverage(pg_db)
    apply_coverage(pg_db)

    with pg_db.cursor() as cur:
        cur.execute(
            "INSERT INTO domain.dataset_catalog "
            "(dataset_id, tenant, portal, column_signature) VALUES ('d', 't', 'p', 's')"
        )
        cur.execute(
            "INSERT INTO domain.dataset_fetch_runs "
            "(fetch_id, tenant_id, dataset_id, portal, run_id, step_id, "
            "requested_start, requested_end, status) "
            "VALUES ('f', 't', 'd', 'p', 'r', 's', '2026-09-01', '2026-09-01', 'running')"
        )
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "INSERT INTO domain.dataset_date_coverage "
                "(tenant_id, dataset_id, business_date, fetch_id, rows_fetched, rows_inserted) "
                "VALUES ('t', 'd', '2026-09-01', 'f', 0, 1)"
            )
        pg_db.rollback()

    assert _foreign_key_exists(
        pg_db, "dataset_date_coverage", "dataset_date_coverage_fetch_fk"
    )


# ─────────────────────────────── index_hygiene ──────────────────────────────

def test_index_hygiene_real(pg_db):
    from services.runtime.migrations.index_hygiene import apply_postgres

    with pg_db.cursor() as cur:
        cur.execute("CREATE TABLE contributions (id BIGSERIAL PRIMARY KEY, "
                    "agent_id TEXT, run_id TEXT)")
        cur.execute("CREATE INDEX idx_contributions_agent ON contributions(agent_id)")
        cur.execute("CREATE INDEX idx_contributions_agent_id ON contributions(agent_id)")
        cur.execute("CREATE INDEX idx_contributions_run ON contributions(run_id)")
        cur.execute("CREATE INDEX idx_contributions_run_id ON contributions(run_id)")
        cur.execute("CREATE TABLE marketplace_revenue_ledger (id BIGSERIAL PRIMARY KEY, "
                    "tenant_id TEXT)")
        cur.execute("CREATE TABLE tenant_domains (id BIGSERIAL PRIMARY KEY, "
                    "tenant_id TEXT, domain_id TEXT)")
    pg_db.commit()

    apply_postgres(pg_db)

    idx = _index_names(pg_db, "contributions")
    assert "idx_contributions_agent_id" not in idx     # duplicate dropped
    assert "idx_contributions_run_id" not in idx       # duplicate dropped
    assert "idx_contributions_agent" in idx            # canonical kept
    assert "idx_contributions_run" in idx              # canonical kept
    assert "idx_marketplace_revenue_ledger_tenant" in _index_names(
        pg_db, "marketplace_revenue_ledger")
    assert "idx_tenant_domains_domain" in _index_names(pg_db, "tenant_domains")

    # Idempotent: a second run is a no-op (no error).
    apply_postgres(pg_db)


# ─────────────────────────────── status_checks ──────────────────────────────

def _build_status_tables(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("CREATE TABLE runs (run_id TEXT PRIMARY KEY, status TEXT NOT NULL)")
        cur.execute("CREATE TABLE run_steps (id BIGSERIAL PRIMARY KEY, status TEXT NOT NULL)")
        cur.execute("CREATE TABLE approvals (approval_id TEXT PRIMARY KEY, status TEXT NOT NULL)")
        cur.execute("CREATE TABLE agents (agent_id TEXT PRIMARY KEY, status TEXT NOT NULL "
                    "DEFAULT 'active', CONSTRAINT chk_agents_status CHECK "
                    "(status IN ('active','disabled','deprecated')))")
        cur.execute("CREATE TABLE ai_invocations (invocation_id TEXT PRIMARY KEY, status TEXT NOT NULL)")
    conn.commit()


def test_status_checks_clean_validates(pg_db):
    from services.runtime.migrations.status_checks import apply_postgres

    _build_status_tables(pg_db)
    with pg_db.cursor() as cur:
        cur.execute("INSERT INTO runs VALUES ('r1','succeeded')")
        cur.execute("INSERT INTO ai_invocations VALUES ('a1','success')")
    pg_db.commit()

    apply_postgres(pg_db)

    for tbl, (cname, _allowed) in [
        ("runs", ("chk_runs_status", None)),
        ("run_steps", ("chk_run_steps_status", None)),
        ("approvals", ("chk_approvals_status", None)),
        ("agents", ("chk_agents_status", None)),
        ("ai_invocations", ("chk_ai_invocations_status", None)),
    ]:
        assert _constraint_exists(pg_db, tbl, cname)
        assert _constraint_is_valid(pg_db, cname), f"{cname} should be VALIDATED"


def test_status_check_rejects_invalid_and_allows_valid(pg_db):
    from services.runtime.migrations.status_checks import apply_postgres

    _build_status_tables(pg_db)
    apply_postgres(pg_db)

    # A valid status writes fine.
    with pg_db.cursor() as cur:
        cur.execute("INSERT INTO runs VALUES ('ok','awaiting_approval')")
    pg_db.commit()

    # An invalid status is REJECTED by the CHECK.
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_db.cursor() as cur:
            cur.execute("INSERT INTO runs VALUES ('bad','not_a_status')")
    pg_db.rollback()


def test_status_archived_agent_allowed_after_reconcile(pg_db):
    """The legacy narrow chk_agents_status (no 'archived') is reconciled so the
    soft-delete status is accepted."""
    from services.runtime.migrations.status_checks import apply_postgres

    _build_status_tables(pg_db)
    with pg_db.cursor() as cur:
        cur.execute("INSERT INTO agents (agent_id, status) VALUES ('ag1','active')")
    pg_db.commit()

    apply_postgres(pg_db)

    # 'archived' (written by DELETE /agents/{id}) is now allowed.
    with pg_db.cursor() as cur:
        cur.execute("UPDATE agents SET status='archived' WHERE agent_id='ag1'")
    pg_db.commit()
    assert _constraint_is_valid(pg_db, "chk_agents_status")


def test_status_legacy_offender_leaves_not_valid(pg_db):
    """A pre-existing out-of-vocabulary row makes VALIDATE fail → the constraint is
    left NOT VALID (still enforcing NEW writes) and boot does not break."""
    from services.runtime.migrations.status_checks import apply_postgres

    _build_status_tables(pg_db)
    with pg_db.cursor() as cur:
        cur.execute("INSERT INTO runs VALUES ('legacy','weird_legacy_status')")
    pg_db.commit()

    apply_postgres(pg_db)  # must NOT raise

    assert _constraint_exists(pg_db, "runs", "chk_runs_status")
    assert not _constraint_is_valid(pg_db, "chk_runs_status")  # left NOT VALID

    # The legacy row survives; a NEW invalid write is still rejected (NOT VALID
    # constraints enforce inserts/updates).
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_db.cursor() as cur:
            cur.execute("INSERT INTO runs VALUES ('new','also_bad')")
    pg_db.rollback()

    # Idempotent: re-running does not error and does not duplicate the constraint.
    apply_postgres(pg_db)


def test_status_checks_idempotent(pg_db):
    from services.runtime.migrations.status_checks import apply_postgres

    _build_status_tables(pg_db)
    apply_postgres(pg_db)
    apply_postgres(pg_db)  # second run is a clean no-op
    assert _constraint_exists(pg_db, "runs", "chk_runs_status")
