-- T2 (Phase 4B) — tasks table + contributions extension.
-- Idempotent: ALTERs guarded via DO blocks; CREATE TABLE / INDEX use IF NOT EXISTS.
-- Applied via services.runtime.migrations_run module against the live Helm
-- Postgres after the base postgres.sql has landed (T1).
--
-- New objects:
--   • tasks                       — Work Inbox primary table
--   • contributions.task_id       — FK back to tasks(id)
--   • contributions.payload jsonb — structured contribution payload
--   • CHECK constraint on contributions.role (closed set)
--   • CHECK constraint on tasks.status (closed set)
--   • Indexes per plan §02 T2: idx_tasks_status / _assigned_agent / _parent /
--     idx_contributions_task / _agent / _run
--   • trg_tasks_updated_at trigger (uses existing set_updated_at() from T1)
--
-- The base postgres.sql already creates contributions with the new shape on
-- greenfield. This extension exists for clusters where the stub schema landed
-- via T1's first apply.

-- ── Required Postgres extension for gen_random_uuid() ──────────────────────
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ── contributions: add task_id + payload columns + role CHECK ───────────────
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'contributions' AND column_name = 'task_id'
    ) THEN
        ALTER TABLE contributions ADD COLUMN task_id UUID;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'contributions' AND column_name = 'payload'
    ) THEN
        ALTER TABLE contributions ADD COLUMN payload JSONB;
    END IF;

    -- Backfill decided_at default if column lacks one.
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'contributions' AND column_name = 'decided_at'
        AND column_default IS NOT NULL
    ) THEN
        ALTER TABLE contributions ALTER COLUMN decided_at SET DEFAULT NOW();
    END IF;

    -- Add role CHECK constraint if missing.
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name = 'chk_contributions_role'
          AND table_schema = current_schema()
          AND table_name = 'contributions'
    ) THEN
        -- Best-effort: ensure any pre-existing rows match the closed set.
        UPDATE contributions
        SET role = 'contributor'
        WHERE role NOT IN ('contributor', 'reviewer', 'accountable', 'delegator');
        ALTER TABLE contributions ADD CONSTRAINT chk_contributions_role
            CHECK (role IN ('contributor', 'reviewer', 'accountable', 'delegator'));
    END IF;
END $$;

-- ── tasks table ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_task_id UUID REFERENCES tasks(id),
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    assigned_worker_id TEXT REFERENCES workers(worker_id),
    creator_role TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 0,
    due_at TIMESTAMPTZ,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name = 'chk_tasks_status'
          AND table_schema = current_schema() AND table_name = 'tasks'
    ) THEN
        ALTER TABLE tasks ADD CONSTRAINT chk_tasks_status
            CHECK (status IN ('pending', 'claimed', 'in_progress', 'completed', 'cancelled'));
    END IF;
END $$;

-- ── tasks.tenant_id — hard multi-tenant isolation boundary ──────────────────
-- The Work Inbox is
-- now tenant-scoped DATA: list/get filter STRICTLY by tenant_id (= JWT chain),
-- so a user with inbox.read sees only their own tenant's tasks. Backfill: legacy
-- rows get NULL (no reliable tenant source — legacy tasks have no run_id/tenant
-- column), and the strict filter hides NULL rows from every tenant by design.
DO $$ BEGIN
    ALTER TABLE tasks ADD COLUMN IF NOT EXISTS tenant_id TEXT;
EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
END $$;
CREATE INDEX IF NOT EXISTS idx_tasks_tenant ON tasks(tenant_id);

-- ── Indexes (per plan §02 T2 exit criteria) ────────────────────────────────
-- The ``contributions`` index names below are the CANONICAL ones also used by
-- base_schema / phase4 postgres.sql, so ``IF NOT EXISTS`` makes them a no-op
-- instead of creating a second, byte-identical index under another name (the
-- duplicate pair that v2's index_hygiene step then had to clean up).
CREATE INDEX IF NOT EXISTS idx_tasks_status            ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_assigned_worker   ON tasks(assigned_worker_id);
CREATE INDEX IF NOT EXISTS idx_tasks_parent            ON tasks(parent_task_id);
CREATE INDEX IF NOT EXISTS idx_tasks_creator_role      ON tasks(creator_role);
CREATE INDEX IF NOT EXISTS idx_tasks_due_at            ON tasks(due_at);
CREATE INDEX IF NOT EXISTS idx_contributions_task      ON contributions(task_id);
CREATE INDEX IF NOT EXISTS idx_contributions_worker    ON contributions(worker_id);
CREATE INDEX IF NOT EXISTS idx_contributions_run       ON contributions(run_id);

-- ── trg_tasks_updated_at (reuse set_updated_at() from T1) ──────────────────
DO $$
BEGIN
    -- TD-0161: schema-aware guard (see phase4/postgres.sql) — a same-named trigger in
    -- another schema must not suppress creating this one in the current schema.
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE t.tgname = 'trg_tasks_updated_at'
          AND c.relname = 'tasks'
          AND n.nspname = current_schema()
    ) THEN
        CREATE TRIGGER trg_tasks_updated_at
            BEFORE UPDATE ON tasks
            FOR EACH ROW
            EXECUTE FUNCTION set_updated_at();
    END IF;
END $$;
