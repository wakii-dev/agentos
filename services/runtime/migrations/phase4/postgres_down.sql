-- Phase 4A Postgres rollback — drops every object created by postgres.sql.
-- Order: drop dependents (FK referencers) first, then parents.
-- Idempotent: DROP ... IF EXISTS so repeated --down is safe.

-- Trigger + function for updated_at
DROP TRIGGER IF EXISTS trg_agents_updated_at ON agents;
DROP TRIGGER IF EXISTS trg_tasks_updated_at ON tasks;
DROP FUNCTION IF EXISTS set_updated_at();

-- Unique partial index
DROP INDEX IF EXISTS uq_agents_display_name_ci;

-- Indexes (named in postgres.sql)
DROP INDEX IF EXISTS idx_agents_archetype;
DROP INDEX IF EXISTS idx_agents_status;
DROP INDEX IF EXISTS idx_contributions_agent_id;
DROP INDEX IF EXISTS idx_contributions_run_id;
DROP INDEX IF EXISTS idx_idempotency_keys_expires;
DROP INDEX IF EXISTS idx_agent_invocations_run;
DROP INDEX IF EXISTS idx_agent_invocations_correlation;
DROP INDEX IF EXISTS idx_policy_decisions_invocation;
DROP INDEX IF EXISTS idx_idempotency_keys_invocation;
DROP INDEX IF EXISTS idx_handoff_events_invocation;
DROP INDEX IF EXISTS idx_evidence_refs_invocation;
DROP INDEX IF EXISTS idx_contributions_invocation;
DROP INDEX IF EXISTS idx_contributions_task;
DROP INDEX IF EXISTS idx_contributions_agent;
DROP INDEX IF EXISTS idx_contributions_run;

-- Phase 4B — tasks indexes
DROP INDEX IF EXISTS idx_tasks_status;
DROP INDEX IF EXISTS idx_tasks_assigned_agent;
DROP INDEX IF EXISTS idx_tasks_parent;
DROP INDEX IF EXISTS idx_tasks_creator_role;
DROP INDEX IF EXISTS idx_tasks_due_at;

-- Tables — drop in reverse FK dependency order.
-- (agent_capabilities references agents + capabilities)
-- (tasks references agents.agent_id; contributions(task_id) is informational)
DROP TABLE IF EXISTS tasks;
DROP TABLE IF EXISTS contributions;
DROP TABLE IF EXISTS evidence_refs;
DROP TABLE IF EXISTS handoff_events;
DROP TABLE IF EXISTS idempotency_keys;
DROP TABLE IF EXISTS policy_decisions;
DROP TABLE IF EXISTS agent_invocations;
DROP TABLE IF EXISTS agent_capabilities;
DROP TABLE IF EXISTS capabilities;
DROP TABLE IF EXISTS agents;
