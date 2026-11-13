-- Phase 4C — policy_decisions table extension (T8).
--
-- The T1 base schema (postgres.sql) created `policy_decisions` as a 9-column
-- stub. Phase 4C refines it for the new DSL evaluator:
--
--   * Add `context_snapshot` (jsonb)  — frozen evaluation context.
--   * Add `evaluation_trace` (jsonb)  — per-node trace from the evaluator.
--   * Add `decided_at` (timestamptz)  — explicit, indexed.
--   * Tighten `effect` to {allow|deny|require_human} via CHECK constraint.
--     (T1 used a free-form TEXT; T2/T3 wrote 'allow'|'deny'|'escalate'.
--      We translate 'escalate' rows to 'require_human' on UP so the new
--      constraint can be safely added without manual SQL.)
--   * Add helpful indexes.
--
-- Idempotent — guarded by `information_schema` lookups. Safe to re-apply.

DO $$
BEGIN
    -- 1) Add context_snapshot if missing.
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'policy_decisions' AND column_name = 'context_snapshot'
    ) THEN
        ALTER TABLE policy_decisions ADD COLUMN context_snapshot JSONB;
    END IF;

    -- 2) Add evaluation_trace if missing.
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'policy_decisions' AND column_name = 'evaluation_trace'
    ) THEN
        ALTER TABLE policy_decisions ADD COLUMN evaluation_trace JSONB;
    END IF;

    -- 3) Add decided_at if missing (timestamptz default now()).
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'policy_decisions' AND column_name = 'decided_at'
    ) THEN
        ALTER TABLE policy_decisions
            ADD COLUMN decided_at TIMESTAMPTZ NOT NULL DEFAULT NOW();
    END IF;

    -- 4) Add policy_version (numbered) column if missing.
    --    T1's stub used `version` (text default '1.0'). Keep both columns for
    --    backward compat; populate policy_version from version where empty.
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'policy_decisions' AND column_name = 'policy_version'
    ) THEN
        ALTER TABLE policy_decisions ADD COLUMN policy_version TEXT;
        UPDATE policy_decisions SET policy_version = version
            WHERE policy_version IS NULL;
    END IF;

    -- 5) Translate legacy 'escalate' effect → 'require_human' so the new CHECK
    --    constraint can be added without an integrity failure.
    UPDATE policy_decisions SET effect = 'require_human'
        WHERE effect = 'escalate';

    -- 6) Add effect CHECK constraint if not present.
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE table_name = 'policy_decisions'
          AND constraint_name = 'chk_policy_decisions_effect'
    ) THEN
        ALTER TABLE policy_decisions
            ADD CONSTRAINT chk_policy_decisions_effect
            CHECK (effect IN ('allow', 'deny', 'require_human'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_policy_decisions_policy_name
    ON policy_decisions(policy_name);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_effect
    ON policy_decisions(effect);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_decided_at
    ON policy_decisions(decided_at DESC);


-- 7) Sentinel governance WORKER (Q2). A STANDALONE governance_gate has no preceding
--    worker-runtime invocation, yet policy_decisions.invocation_id FK-references
--    worker_invocations. ``activities/governance._persist_decision`` seeds the gate's
--    invocation under this sentinel so each standalone decision is a first-class,
--    FK-valid, auditable invocation row (``worker_invocations.worker_id`` is NOT NULL
--    + FK → ``workers``, so the sentinel row must exist first). ``status='archived'``
--    keeps it out of the active workforce roster and the skill-work views. Guarded
--    against BOTH worker_id and the case-insensitive display_name UNIQUE index, so it
--    never aborts the deploy. No ``archetype`` column exists on ``workers``
--    (OQ-22 / ADR-0058 §6) — the sentinel carries no skill type. Tenant = the head
--    office 'frt' (TD-1207: platform rows are never tenant ''; the literal mirrors
--    workers/ho_access.HO_TENANT, pinned by test_tenant_id_not_blank_writers).
INSERT INTO workers (worker_id, display_name, status, owner_role, tenant_id)
SELECT '__governance__', 'An Quản Trị', 'archived', '', 'frt'
WHERE NOT EXISTS (SELECT 1 FROM workers WHERE worker_id = '__governance__')
  AND NOT EXISTS (SELECT 1 FROM workers WHERE lower(display_name) = lower('An Quản Trị'));
