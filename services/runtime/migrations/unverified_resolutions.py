"""Durable PostgreSQL schema for generic ER-3 human resolution."""
from __future__ import annotations


POSTGRES_DDL = (
    """
    CREATE TABLE IF NOT EXISTS unverified_questions (
      question_id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL,
      run_id TEXT NOT NULL REFERENCES runs(run_id),
      source_revision TEXT NOT NULL,
      step_id TEXT NOT NULL,
      kind TEXT NOT NULL CHECK (kind IN ('field_verification','entity_mapping')),
      fingerprint_sha256 TEXT NOT NULL,
      identity_json JSONB NOT NULL,
      masked_display_json JSONB NOT NULL,
      offered_value_encrypted BYTEA,
      reason_code TEXT NOT NULL,
      allowed_actions_json JSONB NOT NULL,
      state TEXT NOT NULL DEFAULT 'open' CHECK (state IN
        ('open','answered','applying','resolved','failed','superseded',
         'unknown','kept_separate','deferred')),
      version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
      resolution_id TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      deleted_at TIMESTAMPTZ,
      UNIQUE (tenant_id, run_id, source_revision, fingerprint_sha256),
      CHECK ((deleted_at IS NULL) OR state = 'superseded')
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS unverified_resolutions (
      resolution_id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL,
      run_id TEXT NOT NULL REFERENCES runs(run_id),
      revision INTEGER NOT NULL CHECK (revision > 0),
      idempotency_key TEXT NOT NULL,
      request_sha256 TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued','running','resolved','failed')),
      attempt INTEGER NOT NULL DEFAULT 0 CHECK (attempt >= 0),
      workflow_execution_id TEXT,
      result_projection_revision INTEGER,
      failure_code TEXT,
      actor_id TEXT NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      completed_at TIMESTAMPTZ,
      UNIQUE (tenant_id, run_id, revision),
      UNIQUE (tenant_id, run_id, idempotency_key),
      CHECK (status <> 'failed' OR failure_code IS NOT NULL),
      CHECK ((status IN ('resolved','failed')) = (completed_at IS NOT NULL))
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_unverified_resolution_active_run
      ON unverified_resolutions (tenant_id, run_id)
      WHERE status IN ('queued','running')
    """,
    """
    CREATE TABLE IF NOT EXISTS unverified_answers (
      resolution_id TEXT NOT NULL REFERENCES unverified_resolutions(resolution_id),
      ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
      tenant_id TEXT NOT NULL,
      run_id TEXT NOT NULL,
      question_id TEXT NOT NULL REFERENCES unverified_questions(question_id),
      expected_question_version INTEGER NOT NULL CHECK (expected_question_version > 0),
      action TEXT NOT NULL CHECK (action IN
        ('accept_offered','provide_value','mark_unknown','defer',
         'map','keep_separate')),
      protected_payload_encrypted BYTEA,
      payload_sha256 TEXT NOT NULL,
      provenance TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      PRIMARY KEY (resolution_id, ordinal),
      UNIQUE (resolution_id, question_id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_unverified_questions_run_state
      ON unverified_questions (tenant_id, run_id, state, question_id)
      WHERE deleted_at IS NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_unverified_answers_run
      ON unverified_answers (tenant_id, run_id, resolution_id)
    """,
    """
    CREATE TABLE IF NOT EXISTS resolution_dispatch_outbox (
      resolution_id TEXT NOT NULL REFERENCES unverified_resolutions(resolution_id),
      attempt INTEGER NOT NULL DEFAULT 0 CHECK (attempt >= 0),
      status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','claimed','dispatched','failed')),
      available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      claim_expires_at TIMESTAMPTZ,
      last_error_code TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      PRIMARY KEY (resolution_id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_resolution_dispatch_outbox_pending
      ON resolution_dispatch_outbox (available_at, resolution_id)
      WHERE status IN ('pending','claimed')
    """,
    """
    CREATE TABLE IF NOT EXISTS resolution_step_attempts (
      resolution_id TEXT NOT NULL REFERENCES unverified_resolutions(resolution_id),
      step_id TEXT NOT NULL,
      attempt INTEGER NOT NULL CHECK (attempt > 0),
      status TEXT NOT NULL CHECK (status IN ('running','succeeded','failed')),
      output_encrypted BYTEA,
      error_code TEXT,
      started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      completed_at TIMESTAMPTZ,
      PRIMARY KEY (resolution_id, step_id, attempt),
      CHECK ((status = 'running') = (completed_at IS NULL)),
      CHECK (status <> 'failed' OR error_code IS NOT NULL)
    )
    """,
)


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
