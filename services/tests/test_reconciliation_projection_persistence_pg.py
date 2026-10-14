"""Real-PostgreSQL contract tests for the ER-2 projection repository."""
from __future__ import annotations

import os
import uuid
from contextlib import contextmanager

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
psycopg = pytest.importorskip("psycopg") if _PG_URL else None
pytestmark = pytest.mark.skipif(not _PG_URL, reason="AGENTOPS_TEST_PG_URL not set")


@pytest.fixture
def pg_db():
    from psycopg.rows import dict_row

    head, _, _ = _PG_URL.rpartition("/")
    name = f"agentops_er2_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(f"{head}/postgres", autocommit=True)
    admin.execute(f'CREATE DATABASE "{name}"')
    admin.close()
    conn = psycopg.connect(f"{head}/{name}", row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.close()
        admin = psycopg.connect(f"{head}/postgres", autocommit=True)
        admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()", (name,))
        admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        admin.close()


@pytest.fixture
def repository(pg_db, monkeypatch):
    from services.runtime.migrations.reconciliation_projections import apply_postgres
    from services.runtime.reconciliation_projection_repository import (
        ReconciliationProjectionRepository,
    )

    apply_postgres(pg_db)
    repo = ReconciliationProjectionRepository("unused")

    @contextmanager
    def use_test_connection():
        yield pg_db

    monkeypatch.setattr(repo, "_conn", use_test_connection)
    return repo


def test_migration_and_retry_are_idempotent(pg_db, repository):
    from services.runtime.migrations.reconciliation_projections import apply_postgres
    from services.runtime.reconciliation_projection_repository import ProjectionKey

    apply_postgres(pg_db)
    key = ProjectionKey("tenant-a", "run-1", "step-1")
    repository.begin(key)
    repository.begin(key)
    with pg_db.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM reconciliation_projections")
        assert cur.fetchone()["n"] == 1


def test_ready_is_atomic_tenant_scoped_and_not_downgraded(repository):
    from services.runtime.reconciliation_projection_repository import (
        ProjectionKey, ReadyProjection,
    )

    key = ProjectionKey("tenant-a", "run-1", "step-1")
    repository.begin(key)
    assert repository.mark_ready(key, ReadyProjection(
        summary={"totals": {}}, coverage={"status": "unknown"}, row_count=1,
        checksum_sha256="a" * 64, rows_inline=[{"row_id": "opaque"}],
    ))
    assert repository.begin(key)["status"] == "ready"
    assert repository.get(ProjectionKey("tenant-b", "run-1", "step-1")) is None
    assert not repository.mark_failed(key, "late_failure")


def test_failed_retry_and_soft_delete(repository):
    from services.runtime.reconciliation_projection_repository import ProjectionKey

    key = ProjectionKey("tenant-a", "run-2", "step-1")
    repository.begin(key)
    assert repository.mark_failed(key, "object_write_failed")
    assert repository.begin(key)["status"] == "building"
    assert repository.soft_delete_run("tenant-a", "run-2") == 1
    assert repository.get(key) is None
