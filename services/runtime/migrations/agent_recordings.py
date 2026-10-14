"""Agent recordings table — versioned browser recording steps per agent.

Stage 1 deliverable D0.2 — Agent Browser Recording (Phase A).
ID convention: TEXT 'rec_{uuid4().hex[:12]}' to match agents.agent_id FK type.
"""
from __future__ import annotations

POSTGRES_AGENT_RECORDINGS = [
    """
    CREATE TABLE IF NOT EXISTS agent_recordings (
        id TEXT PRIMARY KEY,
        agent_id TEXT NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
        tenant_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        recorded_steps JSONB NOT NULL,
        recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        recorded_by TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('draft','tested','active','archived')),
        test_result JSONB,
        parent_recording_id TEXT REFERENCES agent_recordings(id),
        session_phase_end INTEGER,
        UNIQUE(agent_id, version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_recordings_agent ON agent_recordings(agent_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_recordings_tenant ON agent_recordings(tenant_id)",
    "ALTER TABLE agent_recordings ADD COLUMN IF NOT EXISTS session_phase_end INTEGER",
    # Stage 3F: the login session this recording was taught with. Lets discard
    # unbind the session↔agent binding only when no other recording still uses it.
    "ALTER TABLE agent_recordings ADD COLUMN IF NOT EXISTS session_ref TEXT",
    # Portal v2 teach-before-propose: a recording may be draft-scoped to a source
    # before its fetch agent exists.  The agent FK is attached during proposal
    # reconciliation; legacy recordings remain agent-owned exactly as before.
    "ALTER TABLE agent_recordings ALTER COLUMN agent_id DROP NOT NULL",
    "ALTER TABLE agent_recordings ADD COLUMN IF NOT EXISTS team_session_id TEXT",
    "ALTER TABLE agent_recordings ADD COLUMN IF NOT EXISTS source_key TEXT",
    "ALTER TABLE agent_recordings ADD COLUMN IF NOT EXISTS target_url TEXT",
    # Per-recording replay parameters configured by Portal v2. JSONB keeps the
    # parameter vocabulary generic while application validation enforces the
    # fixed/runtime/relative contract.
    "ALTER TABLE agent_recordings ADD COLUMN IF NOT EXISTS dynamic_param_config JSONB NOT NULL DEFAULT '[]'::jsonb",
    "CREATE INDEX IF NOT EXISTS idx_recordings_draft_source ON agent_recordings(tenant_id, team_session_id, source_key)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_recordings_draft_source_version ON agent_recordings(tenant_id, team_session_id, source_key, version) WHERE agent_id IS NULL",
    """
    DO $$ BEGIN
        ALTER TABLE agent_recordings ADD CONSTRAINT agent_recordings_owner_check
            CHECK (agent_id IS NOT NULL OR (team_session_id IS NOT NULL AND source_key IS NOT NULL))
            NOT VALID;
    EXCEPTION WHEN duplicate_object THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_recordings_session ON agent_recordings(agent_id, session_ref)",
    # Stage 2: extend status CHECK to include 'needs_rerecord' (idempotent)
    """
    DO $$ BEGIN
        ALTER TABLE agent_recordings DROP CONSTRAINT IF EXISTS agent_recordings_status_check;
        ALTER TABLE agent_recordings ADD CONSTRAINT agent_recordings_status_check
            CHECK (status IN ('draft','tested','active','archived','needs_rerecord'));
    EXCEPTION WHEN duplicate_object THEN NULL;
    END $$
    """,
]

def apply_postgres(conn) -> None:
    """Apply agent_recordings table to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_AGENT_RECORDINGS:
            cur.execute(ddl)
    conn.commit()
