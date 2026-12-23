"""Postgres integration test for the GATED migrate entrypoint hardening.

Guards the NEW deploy-migration code (services/runtime/migrate.py + the
``schema_migrations`` ledger and bounded-advisory-lock acquire added to
``services.runtime.migrations``):

  * ``record_version`` — the deploy ledger (self-creating, append-per-deploy).
  * ``apply(..., lock_wait_seconds=…)`` — the ANTI-WEDGE fix: a held/orphaned
    migration lock now fails LOUD after a bounded wait instead of hanging boot
    forever (the orphan-lock crashloop behind the CI incident).
  * ``migrate.main`` — the deploy GATE: a bad/missing DSN returns non-zero so the
    deploy stops rather than rolling the app onto an unknown schema.

The full phase 4→4c→3 schema build is exercised by the live app boot + the
``phase4-postgres-contract`` lane (real incrementally-built DBs); the entrypoint
runs those exact functions, so these tests focus on the new gate/ledger/lock code.

Same isolation contract as ``test_migration_advisory_lock.py``: runs ONLY when
``AGENTOPS_TEST_PG_URL`` is set, against a uniquely-named throwaway database dropped
in teardown. Skipped otherwise.
"""
from __future__ import annotations

import os
import uuid

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
psycopg = pytest.importorskip("psycopg") if _PG_URL else None

pytestmark = pytest.mark.skipif(
    not _PG_URL,
    reason="AGENTOPS_TEST_PG_URL not set — migrate-entrypoint pg integration test skipped",
)


def _split_dsn(dsn: str) -> tuple[str, str]:
    """Return (admin_dsn_to_postgres_db, base_without_dbname)."""
    head, _, _tail = dsn.rpartition("/")
    return head + "/postgres", head


@pytest.fixture
def throwaway_dsn():
    """Create a uniquely-named throwaway DB; yield its DSN; drop it in teardown."""
    admin_dsn, base = _split_dsn(_PG_URL)
    dbname = f"agentos_test_migrate_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(admin_dsn, autocommit=True)
    try:
        admin.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        admin.close()
    try:
        yield f"{base}/{dbname}"
    finally:
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        finally:
            admin.close()


def test_record_version_self_creates_and_appends_ledger(throwaway_dsn):
    """``record_version`` creates ``schema_migrations`` on first use and appends one
    row per call (the deploy history each environment can be queried for)."""
    from services.runtime import migrations

    with psycopg.connect(throwaway_dsn) as conn:
        migrations.record_version(conn, "ci-1", "job-a")
        migrations.record_version(conn, "ci-2", "job-b")

    with psycopg.connect(throwaway_dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT version, applied_by FROM schema_migrations ORDER BY id")
        rows = cur.fetchall()
        assert [r[0] for r in rows] == ["ci-1", "ci-2"]
        assert rows[-1][1] == "job-b"


@pytest.mark.parametrize("runner_dict_row", [False, True], ids=["tuple_rows", "dict_rows"])
def test_apply_fails_loud_when_advisory_lock_is_held(throwaway_dsn, runner_dict_row):
    """ANTI-WEDGE + row-factory safety: when the migration advisory lock is already
    held by another session, ``apply`` must raise a clear RuntimeError after its
    bounded wait — NOT block forever (the orphaned-lock crashloop), AND it must work
    on BOTH a plain (tuple) connection and the BOOT STORE's ``row_factory=dict_row``
    connection. ``pg_try_advisory_lock``'s fetchone() returns a MAPPING under dict_row,
    so a raw ``[0]`` index raised ``KeyError: 0`` and crash-looped every pod boot —
    this parametrization is the regression guard for that."""
    from services.runtime import migrations

    runner_kw = {}
    if runner_dict_row:
        from psycopg.rows import dict_row
        runner_kw["row_factory"] = dict_row
    holder = psycopg.connect(throwaway_dsn, autocommit=True)
    runner = psycopg.connect(throwaway_dsn, **runner_kw)
    try:
        with holder.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (migrations._MIGRATION_ADVISORY_LOCK,))
        with pytest.raises(RuntimeError, match="advisory lock"):
            migrations.apply(runner, lock_wait_seconds=2)
    finally:
        with holder.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (migrations._MIGRATION_ADVISORY_LOCK,))
        holder.close()
        runner.close()


def test_migrate_main_bad_dsn_fails_the_gate(monkeypatch):
    """A missing/invalid DSN returns 1 so the deploy gate FAILS loud rather than
    rolling the app onto an unknown schema. (No Postgres needed, but kept in this
    pg-gated module for cohesion.)"""
    from services.runtime import migrate

    monkeypatch.delenv("AGENTOS_DB_MIGRATE_URL", raising=False)
    monkeypatch.setenv("AGENTOS_DB_URL", "")
    assert migrate.main() == 1
    monkeypatch.setenv("AGENTOS_DB_URL", "mysql://not-postgres/db")
    assert migrate.main() == 1


# ── TD-0318: migrations run on a DIRECT DSN, not the (PgBouncer) runtime DSN ──────────

#: A postgresql:// DSN nothing listens on — stands in for a transaction-mode pooler the
#: migration must NOT use. No credentials (secret-scan clean).
_UNUSABLE_RUNTIME_DSN = "postgresql://127.0.0.1:1/runtime_pooler_unused"


def test_migrate_main_uses_the_direct_migrate_dsn_and_is_idempotent(throwaway_dsn, monkeypatch):
    """``AGENTOS_DB_MIGRATE_URL`` wins over ``AGENTOS_DB_URL``: the full migrate succeeds
    on the direct DSN while the runtime DSN is unusable. Run TWICE on the same fresh DB —
    the second pass is a no-op (idempotent), and the TD-0373 sentinel exists exactly once."""
    from services.runtime import migrate

    monkeypatch.setenv("AGENTOS_DB_URL", _UNUSABLE_RUNTIME_DSN)
    monkeypatch.setenv("AGENTOS_DB_MIGRATE_URL", throwaway_dsn)
    assert migrate.main() == 0
    assert migrate.main() == 0

    with psycopg.connect(throwaway_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status, display_name FROM workers WHERE worker_id = '__unattributed__'")
        assert cur.fetchall() == [("archived", "")]
        cur.execute("SELECT COUNT(*) FROM schema_migrations")
        assert cur.fetchone()[0] == 2


def test_migrate_dsn_falls_back_to_runtime_dsn_when_unset(monkeypatch):
    """Unset/blank ``AGENTOS_DB_MIGRATE_URL`` keeps today's behaviour (the runtime DSN)."""
    from services.api.config.infra import get_db_migrate_url

    monkeypatch.setenv("AGENTOS_DB_URL", _UNUSABLE_RUNTIME_DSN)
    monkeypatch.delenv("AGENTOS_DB_MIGRATE_URL", raising=False)
    assert get_db_migrate_url() == _UNUSABLE_RUNTIME_DSN
    monkeypatch.setenv("AGENTOS_DB_MIGRATE_URL", "   ")
    assert get_db_migrate_url() == _UNUSABLE_RUNTIME_DSN
