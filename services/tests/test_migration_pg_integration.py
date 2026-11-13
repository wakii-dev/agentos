"""Postgres integration tests for the migration tree (index_hygiene + the inline
status vocabulary), run ONLY against an EXPLICIT, throwaway test database.

These exercise the real DDL (``pg_index``/``pg_class`` catalog probes, the named
``CHECK`` constraints ``agentos_core`` renders from ``_status_vocab``) end-to-end.

SAFETY / ISOLATION:
  * They run ONLY when ``AGENTOPS_TEST_PG_URL`` is set (a dedicated test server the
    operator opts into); otherwise the whole module is skipped. They do NOT use
    ``AGENTOS_DB_URL`` and never touch shared/dev infrastructure by default.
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
    dbname = f"agentos_test_{uuid.uuid4().hex[:12]}"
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
                    "worker_id TEXT, run_id TEXT)")
        cur.execute("CREATE INDEX idx_contributions_worker ON contributions(worker_id)")
        cur.execute("CREATE INDEX idx_contributions_worker_id ON contributions(worker_id)")
        cur.execute("CREATE INDEX idx_contributions_run ON contributions(run_id)")
        cur.execute("CREATE INDEX idx_contributions_run_id ON contributions(run_id)")
        cur.execute("CREATE TABLE marketplace_revenue_ledger (id BIGSERIAL PRIMARY KEY, "
                    "tenant_id TEXT)")
        cur.execute("CREATE TABLE tenant_domains (id BIGSERIAL PRIMARY KEY, "
                    "tenant_id TEXT, domain_id TEXT)")
    pg_db.commit()

    apply_postgres(pg_db)

    # v3: index_hygiene no longer DEDUPES. All three creators now use the canonical
    # names, so a duplicate cannot arise from the migration tree; a pre-existing one in
    # a hand-built fixture is simply LEFT ALONE (no DROP, no RENAME — see
    # migrations/index_hygiene and test_migration_index_status_logic).
    idx = _index_names(pg_db, "contributions")
    assert "idx_contributions_worker_id" in idx         # left alone, not dropped
    assert "idx_contributions_run_id" in idx            # left alone, not dropped
    assert "idx_contributions_worker" in idx            # canonical, untouched
    assert "idx_contributions_run" in idx              # canonical, untouched
    assert "idx_marketplace_revenue_ledger_tenant" in _index_names(
        pg_db, "marketplace_revenue_ledger")
    assert "idx_tenant_domains_domain" in _index_names(pg_db, "tenant_domains")

    # Idempotent: a second run is a no-op (no error).
    apply_postgres(pg_db)


# ───────────────── status vocabulary: inline named CHECKs (v3) ───────────────
# v2 shipped ``migrations/status_checks``, which widened CHECK constraints AFTER the
# fact (``ADD CONSTRAINT ... NOT VALID`` + ``VALIDATE`` inside a SAVEPOINT + an
# ``<> ALL`` offender diagnostic) because the vocabulary lived in four places and
# drifted. T-33 deleted that module: ``migrations/agentos_core`` declares every CHECK
# INLINE, named, rendered from ``_status_vocab`` (B-P0-2). So the end-to-end property
# to prove on a real database is no longer "did the widening branch run" but "does the
# schema a fresh migrate produces match the vocabulary, and does it reject a value
# outside it".


def test_fresh_schema_checks_match_the_vocabulary(pg_db):
    """Every ``_status_vocab`` entry on a core-owned table exists in the live schema
    with the SAME value set. Goes red the moment the DDL and the vocabulary drift."""
    from services.runtime.migrations import _status_vocab as vocab
    from services.runtime.migrations.agentos_core import OWNED_TABLES, apply_postgres

    apply_postgres(pg_db)
    with pg_db.cursor() as cur:
        cur.execute(
            "SELECT c.conname, pg_get_constraintdef(c.oid) AS def "
            "FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
            "WHERE c.contype = 'c' AND t.relname = ANY(%s)",
            (list(OWNED_TABLES),),
        )
        live = {dict(r)["conname"]: dict(r)["def"] for r in cur.fetchall()}

    checked = 0
    for table, columns in vocab.VOCAB.items():
        if table not in OWNED_TABLES:
            continue
        for column in columns:
            name = vocab.constraint_name(table, column)
            assert name in live, f"{name} missing from the live schema"
            definition = live[name]
            for value in vocab.values(table, column):
                assert f"'{value}'" in definition, f"{name} does not allow {value!r}"
            checked += 1
    assert checked >= 10, f"expected many vocabulary CHECKs, saw {checked}"


def test_fresh_schema_rejects_a_value_outside_the_vocabulary(pg_db):
    """Fail-loud, not fail-silent: the CHECK is VALID from creation (no NOT VALID
    window), so a bad write is refused immediately."""
    import psycopg

    from services.runtime.migrations.agentos_core import apply_postgres

    apply_postgres(pg_db)
    with pg_db.cursor() as cur:
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute("INSERT INTO workers (worker_id, status, tenant_id) VALUES (%s, %s, 'frt')",
                        ("chk_probe", "not_a_status"))
    pg_db.rollback()


def test_fresh_schema_is_idempotent_for_the_checks(pg_db):
    """Re-applying the core DDL does not duplicate or drop a constraint."""
    from services.runtime.migrations.agentos_core import apply_postgres

    apply_postgres(pg_db)

    def _count() -> int:
        with pg_db.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM pg_constraint WHERE contype = 'c' "
                        "AND conname LIKE 'chk_%'")
            return int(dict(cur.fetchone())["n"])

    before = _count()
    apply_postgres(pg_db)
    assert _count() == before
