-- Phase 4A/4B Postgres rollback — drops every object created by postgres.sql
-- and phase4b_tasks_extend.sql.
-- Order: drop dependents (FK referencers) first, then parents.
-- Idempotent: DROP ... IF EXISTS so repeated --down is safe.
--
-- v3 scope: this script does NOT drop the digital-workforce tables
-- (``workers`` / ``capabilities`` / ``worker_capabilities`` /
-- ``worker_invocations`` / ``runs`` / ``run_steps``). They are owned by
-- ``migrations/agentos_core.py`` and are shared by the whole platform, so a
-- phase-4 rollback must not take the core schema with it.

-- Trigger + function for updated_at
DROP TRIGGER IF EXISTS trg_workers_updated_at ON workers;
DROP TRIGGER IF EXISTS trg_tasks_updated_at ON tasks;
DROP FUNCTION IF EXISTS set_updated_at();

-- Indexes (named in postgres.sql)
DROP INDEX IF EXISTS idx_idempotency_keys_expires;
DROP INDEX IF EXISTS idx_policy_decisions_invocation;
DROP INDEX IF EXISTS idx_idempotency_keys_invocation;
DROP INDEX IF EXISTS idx_handoff_events_invocation;
DROP INDEX IF EXISTS idx_evidence_refs_invocation;
DROP INDEX IF EXISTS idx_contributions_invocation;
DROP INDEX IF EXISTS idx_contributions_task;
DROP INDEX IF EXISTS idx_contributions_worker;
DROP INDEX IF EXISTS idx_contributions_run;

-- Phase 4B — tasks indexes
DROP INDEX IF EXISTS idx_tasks_status;
DROP INDEX IF EXISTS idx_tasks_assigned_worker;
DROP INDEX IF EXISTS idx_tasks_parent;
DROP INDEX IF EXISTS idx_tasks_creator_role;
DROP INDEX IF EXISTS idx_tasks_due_at;
DROP INDEX IF EXISTS idx_tasks_tenant;

-- Tables — drop in reverse FK dependency order.
-- (tasks references workers(worker_id); contributions(task_id) is informational)
DROP TABLE IF EXISTS tasks;
DROP TABLE IF EXISTS contributions;
DROP TABLE IF EXISTS evidence_refs;
DROP TABLE IF EXISTS handoff_events;
DROP TABLE IF EXISTS idempotency_keys;
DROP TABLE IF EXISTS policy_decisions;
