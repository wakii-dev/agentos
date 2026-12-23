-- Phase 4A Postgres schema — production DDL
-- Idempotent: all statements use IF NOT EXISTS / OR REPLACE.
--
-- v3 scope note: ``workers``, ``capabilities``, ``worker_capabilities``,
-- ``worker_invocations``, ``runs`` and ``run_steps`` are NOT created here. They
-- belong to the single DDL owner ``migrations/agentos_core.py`` (SDD ch.2.3,
-- B-P1-06), which both apply paths run FIRST:
--   * boot / deploy gate → ``migrations._apply_all``
--   * standalone CLI     → ``migrations_run.apply_up``
-- Statements here may REFERENCE those tables, never create or alter them.

-- ═══════════════════════════════════════════════════════════════════════════
-- Tables
-- ═══════════════════════════════════════════════════════════════════════════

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

-- ``from_agent_id`` / ``to_agent_id`` → ``from_worker_id`` / ``to_worker_id``
-- (naming-map ``columns``): a handoff passes work from one digital worker to another.
CREATE TABLE IF NOT EXISTS handoff_events (
    id BIGSERIAL PRIMARY KEY,
    invocation_id TEXT,
    from_worker_id TEXT,
    to_worker_id TEXT,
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
-- ``agent_id`` → ``worker_id`` (naming-map ``columns``).
CREATE TABLE IF NOT EXISTS contributions (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT,
    step_id TEXT,
    invocation_id TEXT,
    task_id UUID,
    worker_id TEXT,
    role TEXT NOT NULL DEFAULT 'contributor',
    action TEXT,
    evidence_uri TEXT,
    payload JSONB,
    decided_at TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT chk_contributions_role
        CHECK (role IN ('contributor', 'reviewer', 'accountable', 'delegator'))
);

-- Phase 4B tasks table is created by phase4b_tasks_extend.sql (runs after
-- this base script via apply_up).

-- ═══════════════════════════════════════════════════════════════════════════
-- Indexes (per plan WP3)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_contributions_worker ON contributions(worker_id);
CREATE INDEX IF NOT EXISTS idx_contributions_run ON contributions(run_id);
-- Phase 4B indexes for contributions(task_id) + tasks(*) are created by
-- phase4b_tasks_extend.sql AFTER the columns/table are guaranteed to exist.
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_expires ON idempotency_keys(expires_at);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_invocation ON policy_decisions(invocation_id);
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_invocation ON idempotency_keys(invocation_id);
CREATE INDEX IF NOT EXISTS idx_handoff_events_invocation ON handoff_events(invocation_id);
CREATE INDEX IF NOT EXISTS idx_evidence_refs_invocation ON evidence_refs(invocation_id);
CREATE INDEX IF NOT EXISTS idx_contributions_invocation ON contributions(invocation_id);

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
    -- ``trg_workers_updated_at`` that already exists in ANOTHER schema (e.g. public)
    -- does not make this guard skip creating the trigger in the CURRENT schema. A
    -- name-only ``pg_trigger`` check is whole-DB, which breaks per-schema test
    -- isolation (a fresh test schema inherits no trigger → its ``updated_at`` never
    -- fires). The table itself is created by ``agentos_core``.
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE t.tgname = 'trg_workers_updated_at'
          AND c.relname = 'workers'
          AND n.nspname = current_schema()
    ) THEN
        CREATE TRIGGER trg_workers_updated_at
            BEFORE UPDATE ON workers
            FOR EACH ROW
            EXECUTE FUNCTION set_updated_at();
    END IF;
END $$;
-- trg_tasks_updated_at lives in phase4b_tasks_extend.sql alongside the
-- tasks table itself.
