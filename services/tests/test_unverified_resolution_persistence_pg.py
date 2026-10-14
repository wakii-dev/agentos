"""Focused real-PostgreSQL contracts for ER-3 durable resolution state."""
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
    name = f"agentops_er3_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(f"{head}/postgres", autocommit=True)
    admin.execute(f'CREATE DATABASE "{name}"')
    admin.close()
    conn = psycopg.connect(f"{head}/{name}", row_factory=dict_row)
    conn.execute("CREATE TABLE runs (run_id TEXT PRIMARY KEY, tenant_id TEXT)")
    from services.runtime.migrations.reconciliation_projections import apply_postgres as er2
    from services.runtime.migrations.unverified_resolutions import apply_postgres as er3
    er2(conn)
    er3(conn)
    try:
        yield conn
    finally:
        conn.close()
        admin = psycopg.connect(f"{head}/postgres", autocommit=True)
        admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                      "WHERE datname=%s AND pid<>pg_backend_pid()", (name,))
        admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        admin.close()


@pytest.fixture
def repository(pg_db, monkeypatch):
    from services.runtime.unverified_resolution_repository import UnverifiedResolutionRepository
    vault = type("Vault", (), {
        "decrypt_bytes": lambda self, value: b'{"value":"corrected"}',
    })()
    repo = UnverifiedResolutionRepository("unused", vault=vault)

    @contextmanager
    def connection():
        yield pg_db

    monkeypatch.setattr(repo, "_conn", connection)
    return repo


def _question(question_id="q1", fingerprint="hash-q1"):
    from services.runtime.unverified_resolution_repository import QuestionRecord
    return QuestionRecord(
        question_id=question_id, source_revision="source-1", step_id="extract",
        kind="field_verification", fingerprint_sha256=fingerprint,
        identity={"field": {"name": "company_name", "label": "Company", "type": "string"}},
        masked_display={"offered_value": {"display": "***", "masked": True}},
        offered_value_encrypted=b"ciphertext",
        reason_code="source_quote_mismatch", allowed_actions=("provide_value", "defer"),
    )


def _answer(question_id="q1", version=1):
    from services.runtime.unverified_resolution_repository import AcceptedAnswer
    return AcceptedAnswer(question_id, version, "provide_value",
                          b"ciphertext", "payload-hash")


def test_migration_and_question_projection_are_idempotent(pg_db, repository):
    from services.runtime.migrations.unverified_resolutions import apply_postgres
    apply_postgres(pg_db)
    pg_db.execute("INSERT INTO runs VALUES ('run-1','t')")
    first = repository.project_question("t", "run-1", _question())
    second = repository.project_question("t", "run-1", _question("different-id"))
    assert first["question_id"] == second["question_id"] == "q1"


def test_atomic_accept_idempotency_and_stale_version(pg_db, repository):
    from services.runtime.unverified_resolution_repository import ResolutionConflict
    pg_db.execute("INSERT INTO runs VALUES ('run-1','t')")
    repository.project_question("t", "run-1", _question())
    accepted = repository.accept_batch(
        "t", "run-1", resolution_id="res-1", idempotency_key="idem",
        request_sha256="request-hash", actor_id="actor", answers=[_answer()],
    )
    repeated = repository.accept_batch(
        "t", "run-1", resolution_id="ignored", idempotency_key="idem",
        request_sha256="request-hash", actor_id="actor", answers=[_answer()],
    )
    assert accepted["resolution_id"] == repeated["resolution_id"] == "res-1"
    with pytest.raises(ResolutionConflict):
        repository.accept_batch(
            "t", "run-1", resolution_id="res-2", idempotency_key="other",
            request_sha256="other-hash", actor_id="actor", answers=[_answer()],
        )
    assert pg_db.execute("SELECT count(*) AS n FROM unverified_answers").fetchone()["n"] == 1


def test_first_resolution_advances_past_existing_er2_revision(pg_db, repository):
    from services.runtime.reconciliation_projection_repository import (
        ProjectionKey, ReadyProjection, ReconciliationProjectionRepository,
    )

    pg_db.execute("INSERT INTO runs VALUES ('run-1','t')")
    projection_repo = ReconciliationProjectionRepository("unused")

    @contextmanager
    def connection():
        yield pg_db

    projection_repo._conn = connection
    key = ProjectionKey("t", "run-1", "reconcile", projection_revision=1)
    projection_repo.begin(key)
    assert projection_repo.mark_ready(
        key, ReadyProjection({}, {}, 0, "a" * 64, rows_inline=[])
    )
    repository.project_question("t", "run-1", _question())

    accepted = repository.accept_batch(
        "t", "run-1", resolution_id="res-1", idempotency_key="idem",
        request_sha256="request-hash", actor_id="actor", answers=[_answer()],
    )

    assert accepted["revision"] == 2


def test_failed_projection_revision_does_not_replace_latest_ready(pg_db, monkeypatch):
    from services.runtime.reconciliation_projection_repository import (
        ProjectionKey, ReadyProjection, ReconciliationProjectionRepository,
    )
    repo = ReconciliationProjectionRepository("unused")

    @contextmanager
    def connection():
        yield pg_db
    monkeypatch.setattr(repo, "_conn", connection)
    ready = ReadyProjection({}, {}, 0, "a" * 64, rows_inline=[])
    repo.begin(ProjectionKey("t", "run-x", "s", projection_revision=1))
    assert repo.mark_ready(ProjectionKey("t", "run-x", "s", projection_revision=1), ready)
    repo.begin(ProjectionKey("t", "run-x", "s", projection_revision=2))
    assert repo.mark_failed(ProjectionKey("t", "run-x", "s", projection_revision=2), "failed")
    rows = repo.list_for_run("t", "run-x")
    assert len(rows) == 1 and rows[0]["projection_revision"] == 1
