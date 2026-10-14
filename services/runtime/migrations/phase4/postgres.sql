-- Phase 4A Postgres schema — production DDL
-- Idempotent: all statements use IF NOT EXISTS / OR REPLACE.

-- ═══════════════════════════════════════════════════════════════════════════
-- Tables
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY,
    display_name VARCHAR(128) NOT NULL DEFAULT '',
    archetype TEXT NOT NULL,
    owner_role TEXT NOT NULL DEFAULT '',
    version VARCHAR(16) NOT NULL DEFAULT '0.1.0',
    status TEXT NOT NULL DEFAULT 'active',
    risk_level VARCHAR(16) NOT NULL DEFAULT 'normal',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT chk_agents_status CHECK (status IN ('active', 'disabled', 'deprecated'))
);

CREATE TABLE IF NOT EXISTS capabilities (
    name TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    schema_input_ref TEXT,
    schema_output_ref TEXT,
    risk_level VARCHAR(16) NOT NULL DEFAULT 'normal'
);

CREATE TABLE IF NOT EXISTS agent_capabilities (
    agent_id TEXT NOT NULL REFERENCES agents(agent_id),
    capability_name TEXT NOT NULL REFERENCES capabilities(name),
    priority INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, capability_name)
);
-- FK-lookup index: the (agent_id, capability_name) PK already covers agent_id-prefixed
-- lookups, but capability_name (the 2nd FK → capabilities.name) has no standalone index, so
-- "which agents have capability X" + the FK validation do a seq-scan. Add it (idempotent).
CREATE INDEX IF NOT EXISTS idx_agent_capabilities_capability
    ON agent_capabilities(capability_name);

CREATE TABLE IF NOT EXISTS agent_invocations (
    invocation_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    run_id TEXT,
    task_id TEXT,
    attempt INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'running',
    input_hash TEXT,
    output_hash TEXT,
    correlation_id TEXT,
    display_name_at_decision TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    error_code TEXT
);

CREATE TABLE IF NOT EXISTS policy_decisions (
    id BIGSERIAL PRIMARY KEY,
    invocation_id TEXT NOT NULL,
    policy_name TEXT NOT NULL,
    version TEXT NOT NULL DEFAULT '1.0',
    effect TEXT NOT NULL DEFAULT 'allow',
    reason TEXT,
    accountable_role TEXT,
    decision_hash TEXT,
    input_hash TEXT
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    invocation_id TEXT,
    entity_type TEXT,
    entity_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    result_hash TEXT,
    expires_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS handoff_events (
    id BIGSERIAL PRIMARY KEY,
    invocation_id TEXT,
    from_agent_id TEXT,
    to_agent_id TEXT,
    to_capability TEXT,
    message TEXT,
    output_refs JSONB,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evidence_refs (
    id BIGSERIAL PRIMARY KEY,
    invocation_id TEXT,
    uri TEXT NOT NULL,
    content_hash TEXT,
    mime_type TEXT,
    retention_class TEXT NOT NULL DEFAULT 'audit_7y'
);

-- contributions: base shape includes the Phase 4B columns on greenfield.
-- Existing clusters with the stub get ALTERed by phase4b_tasks_extend.sql.
CREATE TABLE IF NOT EXISTS contributions (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT,
    step_id TEXT,
    invocation_id TEXT,
    task_id UUID,
    agent_id TEXT,
    role TEXT NOT NULL DEFAULT 'contributor',
    action TEXT,
    evidence_uri TEXT,
    payload JSONB,
    decided_at TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT chk_contributions_role
        CHECK (role IN ('contributor', 'reviewer', 'accountable', 'delegator'))
);

-- Phase 4B tasks table is created by phase4b_tasks_extend.sql (runs after
-- this base script via apply_up). Kept in the extension to keep this base
-- file aligned with the original T1 scope on clusters where contributions
-- already exists as the older stub.

-- ═══════════════════════════════════════════════════════════════════════════
-- Indexes (per plan WP3)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_agents_archetype ON agents(archetype);
CREATE INDEX IF NOT EXISTS idx_agents_status ON agents(status);
CREATE INDEX IF NOT EXISTS idx_contributions_agent_id ON contributions(agent_id);
CREATE INDEX IF NOT EXISTS idx_contributions_run_id ON contributions(run_id);
-- Phase 4B indexes for contributions(task_id) + tasks(*) are created by
-- phase4b_tasks_extend.sql AFTER the columns/table are guaranteed to exist
-- on both greenfield and pre-T1 (stub contributions) clusters.
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_expires ON idempotency_keys(expires_at);
CREATE INDEX IF NOT EXISTS idx_agent_invocations_run ON agent_invocations(run_id);
CREATE INDEX IF NOT EXISTS idx_agent_invocations_correlation ON agent_invocations(correlation_id);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_invocation ON policy_decisions(invocation_id);
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_invocation ON idempotency_keys(invocation_id);
CREATE INDEX IF NOT EXISTS idx_handoff_events_invocation ON handoff_events(invocation_id);
CREATE INDEX IF NOT EXISTS idx_evidence_refs_invocation ON evidence_refs(invocation_id);
CREATE INDEX IF NOT EXISTS idx_contributions_invocation ON contributions(invocation_id);

-- Partial unique index: case-insensitive display_name uniqueness (empty allowed multiple)
CREATE UNIQUE INDEX IF NOT EXISTS uq_agents_display_name_ci
    ON agents (LOWER(display_name)) WHERE display_name != '';

-- ═══════════════════════════════════════════════════════════════════════════
-- updated_at trigger function + per-table trigger
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DO $$ BEGIN
    -- TD-0161: filter by the trigger's OWN schema (its table's namespace) so a
    -- ``trg_agents_updated_at`` that already exists in ANOTHER schema (e.g. public) does
    -- not make this guard skip creating the trigger in the CURRENT schema. The old
    -- name-only ``pg_trigger`` check was whole-DB, which broke per-schema test isolation
    -- (a fresh test schema inherited no trigger → its ``updated_at`` never fired).
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE t.tgname = 'trg_agents_updated_at'
          AND c.relname = 'agents'
          AND n.nspname = current_schema()
    ) THEN
        CREATE TRIGGER trg_agents_updated_at
            BEFORE UPDATE ON agents
            FOR EACH ROW
            EXECUTE FUNCTION set_updated_at();
    END IF;
END $$;
-- trg_tasks_updated_at lives in phase4b_tasks_extend.sql alongside the
-- tasks table itself.
