"""D4 — Workflow-scoped session + recording bindings.

Resolves the cross-workflow session leak: `session_worker_binding` is global by
`worker_id`, but taught recordings and login sessions are workflow/team-specific.
This table scopes both so each workflow resolves its own session at run-start.

Key: (tenant_id, workflow_id, worker_id) for published workflows.
     (tenant_id, team_session_id, worker_id) for draft/wizard state.
"""

from __future__ import annotations

POSTGRES_WORKFLOW_SESSION_BINDINGS = [
    """
    CREATE TABLE IF NOT EXISTS workflow_session_bindings (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        workflow_id TEXT,
        team_session_id TEXT,
        worker_id TEXT NOT NULL,
        recording_id TEXT,
        session_key TEXT NOT NULL,
        source_system TEXT,
        entity TEXT,
        scope TEXT NOT NULL DEFAULT 'published'
            CHECK (scope IN ('draft', 'published')),
        bound_by TEXT,
        bound_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # Published workflow scope — one binding per (tenant, workflow, worker).
    # source_system/entity nullable for phase-1, included for future expansion.
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_wsb_workflow_worker
        ON workflow_session_bindings (tenant_id, workflow_id, worker_id)
        WHERE scope = 'published' AND workflow_id IS NOT NULL
    """,
    # Draft/wizard scope — one binding per (tenant, team_session, worker).
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_wsb_draft_worker
        ON workflow_session_bindings (tenant_id, team_session_id, worker_id)
        WHERE scope = 'draft' AND team_session_id IS NOT NULL
    """,
    # Lookup index for run-start resolution (workflow_id + worker_id).
    """
    CREATE INDEX IF NOT EXISTS idx_wsb_resolve
        ON workflow_session_bindings (workflow_id, worker_id, bound_at DESC)
        WHERE scope = 'published'
    """,
    # Portal v2 teach-before-propose: provisional rows are keyed by the stable
    # source identity and are reconciled to a worker later.  session_key is also
    # optional because portals that do not require login still have recordings.
    "ALTER TABLE workflow_session_bindings ALTER COLUMN worker_id DROP NOT NULL",
    "ALTER TABLE workflow_session_bindings ALTER COLUMN session_key DROP NOT NULL",
    "ALTER TABLE workflow_session_bindings ADD COLUMN IF NOT EXISTS source_key TEXT",
    "ALTER TABLE workflow_session_bindings ADD COLUMN IF NOT EXISTS target_url TEXT",
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_wsb_draft_source
        ON workflow_session_bindings (tenant_id, team_session_id, source_key)
        WHERE scope = 'draft' AND team_session_id IS NOT NULL
          AND source_key IS NOT NULL
    """,
    """
    DO $$ BEGIN
        ALTER TABLE workflow_session_bindings ADD CONSTRAINT wsb_scope_identity_check CHECK (
            (scope = 'published' AND workflow_id IS NOT NULL AND worker_id IS NOT NULL
             AND session_key IS NOT NULL)
            OR
            (scope = 'draft' AND team_session_id IS NOT NULL
             AND (worker_id IS NOT NULL OR source_key IS NOT NULL))
        ) NOT VALID;
    EXCEPTION WHEN duplicate_object THEN NULL;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    """Apply workflow_session_bindings table to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_WORKFLOW_SESSION_BINDINGS:
            cur.execute(ddl)
    conn.commit()
