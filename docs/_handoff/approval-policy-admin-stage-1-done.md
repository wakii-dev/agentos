# approval-policy-admin — stage 1 done (T-1 DB/runtime)

Checks: NOT RUN (the writing session had no shell). Exit gate to run:
`bash scripts/test-eks.sh services/tests/test_approval_step_policy.py services/tests/test_approval_step_policy_offline.py services/tests/test_approval_auto_rules.py services/tests/test_approval_parent_approver.py services/tests/test_approval_parent_approver_offline.py services/tests/test_2259_auto_approve_actor.py services/tests/test_fresh_db_migrate_pg.py -o addopts=''` + `ruff check` on the changed files.

## Files
- NEW `services/runtime/migrations/approval_step_policies.py` (table, indexes, RLS, retire CTE; `RETIRE_ACTOR`, `RETIRE_EVENT`, `TABLE`)
- NEW `services/runtime/approval_step_policy.py`
- NEW `services/tests/test_approval_step_policy.py` (PG), `services/tests/test_approval_step_policy_offline.py`
- EDIT `services/runtime/migrations/_steps_core.py` (registered after `approval_auto_rules`)
- EDIT `services/runtime/approval_auto_rules.py` (shared pieces only; `Enabler` → private `_Person`)
- EDIT `services/runtime/workflow.py` (+1 line net; ceiling 2218 in the size baseline)
- EDIT `services/runtime/metrics/ops_metrics.py` (`APPROVAL_STEP_POLICY_TOTAL`)
- EDIT tests: `test_approval_auto_rules.py`, `test_approval_parent_approver.py`, `test_approval_parent_approver_offline.py`, `test_2259_auto_approve_actor.py`

## Contract (`approval_step_policy`)
- `flow_key_of(workflow_id, definition) -> str`
- `gated_writes(definition, step_id) -> [{usage_id, server_key, skill_id}]` (sorted)
- `step_fingerprint(definition, step_id) -> str | None`
- `check_mode(mode, fallback)` raises `PolicyError(reason)`: `bad_mode` | `bad_fallback`
- `uses_admin_pat(mode, fallback) -> bool`
- `current_policy(conn, *, tenant_id, flow_key, step_id)`, `live_policies(conn, *, tenant_ids)`
- `set_policies(conn, *, tenants, flow_key, step_id, mode, fallback, fingerprints, uses_own_pat, by, departments=())` → new rows + `previous_mode`; one transaction, rollback + re-raise on any error; `PolicyError` `no_tenants` / `not_installed` (missing fingerprint)
- `mark_status(conn, *, tenant_id, policy_id, status, reason)` (only `active` rows)
- `admin_refusal(store, conn, *, principal, tenant_id, workflow_id, definition, step_id) -> str | None` (None unless an `approver_pat` write is gated)
- `rule_for_run(store, run_id, step_id, *, planned_actions=None)` → `{id, enabled_by, mode, tenant_id, workflow_id, step_id, status}`; `id` = `policy:<id>` | `parent:<approval_id>`; `mode` = `auto` | `inherit_parent` | `fallback_auto`
- Payload key written by `workflow.py`: `_auto_approve_mode` (`AUTO_MODE_KEY`); audit `approval.auto_approved_by_rule` payload gains `mode`.
- Metric `agentos_approval_step_policy_total{mode, outcome}`; outcomes: auto_approved, inherited, fallback_require, needs_review, needs_attention, item_actor_wait, parent_refused.
- Audit events: `approval.step_policy.needs_review`, `.needs_attention`, `.skipped`; `approval.parent_approver.refused`; migration `approval.auto_rule.retired`.

## Callers of deleted symbols (handled in T-5)
`services/api/routes_approval_auto.py` (file to delete), `routes_approvals.py` mount (removed).
