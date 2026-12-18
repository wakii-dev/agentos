
## Agent D — R-7 remaining doors (`principal` on every `_load_owned_workflow` / `_assert_owned` caller)

### Files changed
- `services/api/routes_workflows_schedule.py` (599 → 599 LOC; ratchet ceiling 664, no growth): the module's `_assert_owned` wrapper now takes `principal` as a REQUIRED positional argument (`(store, wf_id, tenant_id, principal, *, is_admin=False)`), so no schedule door can forget it. It is positional so the existing monkeypatch `lambda *_args: None` in `test_dataset_read_access.py` keeps working. All 5 doors pass `p`: create (POST), preview-dates (POST), get (GET, still `is_admin=p.is_admin`), update (PUT), delete (DELETE).
- `services/api/_workflows_publish.py` (139 → 142): `_workflow_in_acting_tenant`, home-tenant branch → `principal=p`.
- `services/api/_workflows_lifecycle_routes.py` (443 → 443): `clone_workflow` → `principal=p`; `delete_workflow` → `archive_workflow(..., principal=p)`.
- `services/api/_workflow_lifecycle.py` (133 → 135): `archive_workflow(workflow_id, *, tenant_id, principal=None)` → `_assert_owned(..., principal=principal)`.
- NEW `services/tests/test_workflow_visibility_doors.py` (293 LOC; 17 pure + 13 PG).

Admin behaviour is unchanged. Mutating doors keep `is_admin=False` (tenant-scoped); for an admin principal `workflow_visible` short-circuits to True with no DB call. GET schedule keeps the cross-tenant admin read.

### Intentional exceptions (no principal), with reasons
- `_workflows_publish.py:58`: the HO-shared cross-tenant branch (`?tenant=`, X1). The caller's roster lives in the home tenant, so a visibility check against the target tenant would wrongly hide the shared instance. `resolve_acting_tenant` (explicit grant) is this branch's gate.
- `_workflows_lifecycle_state.py:330` (`archive_workflow_guarded`, not my file): it runs after `load_for_write`, which allows the owner or an admin only, and both always pass R-7. No principal is needed.
- `routes_teams_draft_delete.py:48` (not my file): team deactivate archives the workflow of a session the caller already passed `_require_session` for. It is an internal cascade, not a workflow-id door. If the orchestrator wants it closed anyway, pass `principal=p` there.
- Out of scope per AD-10 / OQ-6: the doors that read through `_workflows_lifecycle_state._load` (versions, version diff, deprecate, transfer, unarchive) are tenant-only and do not go through `_load_owned_workflow`.

### Finding for the orchestrator (Agent A's file, not edited)
`test_workflow_visibility_rev2.py::test_pg_get_route_404_when_hidden` expects `fastapi.HTTPException`. `workflow_problem` raises `services.api.errors.AppException` (a plain `Exception` with `.definition.status`/`.code`), so the hidden-row cells will go RED on EKS. Confirmed DB-free: my first draft used `HTTPException` and failed with `AppException: WORKFLOW_NOT_FOUND`. The fix is `pytest.raises(AppException)` + `exc.value.definition.status == 404`.

### Tests
- Pure (`--noconftest -o addopts='' -k "not pg"`): `test_pure_schedule_door_404_when_hidden[create|preview|get|update|delete]`, `test_pure_schedule_wrapper_requires_a_principal`, `test_pure_publish_home_tenant_hides_like_cross_tenant`, `test_pure_publish_route_404_when_hidden`, `test_pure_clone_404_when_hidden`, `test_pure_archive_workflow_404_when_hidden`, `test_pure_archive_workflow_without_principal_keeps_tenant_only_check`, `test_pure_delete_route_hands_its_principal_to_archive`, `test_pure_admin_passes_the_guard_on_schedule_doors[×5]`. Method: a fake store returns the tenant row and `routes_workflows.workflow_visible` is patched to "hidden". Only a door that passes its principal reaches it, so the 404 proves the principal was passed.
- Red-when-reverted, run per file (each mutation dropped `principal`, then the file was restored): schedule → 5 red; publish → 2 red; clone + delete → 2 red; archive → 1 red.
- PG (not run here, G13; they reuse the `world` fixture imported from `test_workflow_visibility_rev2`, roster_hr workflow): `test_pg_get_schedule_404_for_a_non_member`, `test_pg_get_schedule_normal_for_member_owner_admin[owner|member|admin]`, `test_pg_preview_and_mutating_schedule_doors_404_for_a_non_member`, `test_pg_delete_schedule_reaches_the_schedule_lookup_for_visible[×3]` (past the guard, the only 404 left is "no schedule"), `test_pg_publish_lookup_hides_from_a_non_member`, `test_pg_publish_lookup_finds_it_for_member_owner_admin[×3]`, `test_pg_clone_and_archive_404_for_a_non_member`.

### Exit gate output
```
ruff check (5 files): All checks passed!
ast.parse test file: ok · pytest --collect-only: 30 tests collected
pytest --noconftest -o addopts='' -k "not pg" test_workflow_visibility_doors.py: 17 passed, 13 deselected
pytest --noconftest -o addopts='' test_dataset_read_access.py -k schedule: 12 passed (wrapper monkeypatch still fits)
wc -l: 599 routes_workflows_schedule.py · 142 _workflows_publish.py · 443 _workflows_lifecycle_routes.py · 135 _workflow_lifecycle.py · 293 test_workflow_visibility_doors.py
grep callers (services/api): every _load_owned_workflow/_assert_owned call passes principal except
  _workflows_publish.py:58 (HO cross-tenant, justified above); archive_workflow callers without principal:
  routes_teams_draft_delete.py:48, _workflows_lifecycle_state.py:330 (justified above, not my files)
```

## Agent B — T-11 + T-14 (R-9 one run rule at every door; R-11/R-12 tool labels)

### Files changed
- `services/runtime/workers/membership.py` (499 → 499): `may_run` = `membership_access.may_trigger` (lazy import; `may_trigger` calls `_assignment_decision`, never `may_run` ⇒ no recursion). Rule docstring gains the R-9 branch.
- `services/runtime/intent/dispatch.py` (455 → 481): new `may_start_plan(target, principal, *, kind, plan_target, tenant_id)` (pre-consume rule of both chat confirm doors); shared `_RUN_ROW_SQL` now selects `ephemeral`, used by `_assert_assigned` and `may_start_plan`.
- `services/api/routes_chat_gateway.py` (400 → 399): `_prepare_confirm` calls `may_start_plan` instead of `authorize(runs.trigger)`; `_RUN_PERMISSION` replaced by exported `RUN_DENIED_REASON = "runs_trigger_required"` (same wire value).
- `services/api/routes_kb_chat_intent.py` (242 → 252): confirm/recheck no longer pre-check `runs.trigger`; they catch the confirm door's refusal (`AppException`, `reason == RUN_DENIED_REASON`) and answer R-15's held card as before.
- `services/api/routes_runs.py` (281 → 284), `services/api/routes_v2_workflows.py` (183 → 187): `Depends(require_permission("runs.trigger"))` → `Depends(current_principal)`; tenant stays fail-closed (`tenant_of`), the decision is `assert_may_run` → `may_run` = `may_trigger` on the row.
- `services/runtime/intent/context.py` (313 → 339): see T-14 below.
- `services/tests/test_tb_perm_membership.py`: old-rule test replaced (see Tests).
- NEW `services/tests/test_access_rev2_doors.py` (656 LOC).

### Door by door
| Door | Before | After |
|---|---|---|
| `POST /runs` | decorator `runs.trigger` 403 (`permission` member), then `may_run` | `current_principal`; `may_trigger` on the row → domain `PERMISSION_DENIED` 403 (`reason` = `no_permission` / `not_assigned`, `worker_id`) |
| `POST /v2/workflows/{id}/run` | decorator `runs.trigger`, then `get_workflow`, then `start_run` | `current_principal`; `get_workflow` (R-7 404) then composed `start_run` gate |
| `/kb/chat/confirm`, `/kb/chat/recheck` | `authorize(runs.trigger)` → held card | `_prepare_confirm` → `may_start_plan`; refusal → same held card |
| Cowork `POST /chat` confirm | `authorize(runs.trigger)` → 403 `runs_trigger_required` | `may_start_plan` → same 403 shape, nothing consumed |
| `dispatch.start_run` | `_assert_assigned` → `may_run` (old) | same call, `may_run` = `may_trigger`, row carries `ephemeral` |
| `context.allowed_labels` / `admits` | no workflow query at all without `runs.trigger` | ONE statement: `(visibility shared ∨ owner_predicate) ∧ ((%(run_trigger)s ∧ assignment_predicate) ∨ explicit_member_predicate)`; `run_trigger` bound from `_may_trigger` |

No new reason codes. `may_start_plan` adds `Decision.via = "runs_trigger"` (holder pre-check) — internal only.

### T-14 (`_tool_labels(conn, principal, tenant_id)`)
- Non-`mcp:` registry tools unchanged. Every `mcp:` name (parsable or not) is kept only if it is in `mcp_tool_choice.tenant_mcp_tools(conn, tenant_id, catalog=<same registry list>)` (R-12) AND `mcp_access.principal_may_use(principal, view.allowed_roles)` (R-11). Only caller is `allowed_labels`; external callers of `allowed_labels(...)` need no change (grep: `_intent_chat`, `surface_cowork`, `gateway`, `capabilities/registry` (include_tools=False), eval CLIs).

### Autonomous decisions
- **AD-B1 (fail-closed tool labels):** `tenant_mcp_tools` runs under `conn.transaction()` (a SAVEPOINT when the caller is in a transaction, so a DB fault cannot poison the turn's connection). Any exception ⇒ no `mcp:` labels, built-ins kept, `logger.warning` (`agentos.runtime.intent.context`).
- **AD-B2 (confirm pre-check):** `may_start_plan` lets a `runs.trigger` holder pass without a DB read (as before: the assignment half is applied at the effect by `_assert_assigned`, after consumption). Without the permission it is exactly `may_trigger`: `run_workflow` judged on its row; `run_skill` / `sheet_page_read` / MCP tool plans are new/ephemeral rows ⇒ refused. Reason: keeps holder behaviour and the DB-free confirm tests unchanged.
- **AD-B3 (403 shape):** a non-holder refused at `POST /runs` / v2 now gets the domain `PERMISSION_DENIED` (`reason: no_permission`, `worker_id`) instead of the decorator's `permission: runs.trigger` member — the decision needs the row, so the gate cannot run before the lookup; an unknown workflow is now 404 for everyone. Restoring the `permission` member would need an edit in `_run_start_service.assert_may_run` (not in my file list).
- **AD-B4 (v2 order):** no early row gate in v2 (tried, removed: it broke 3 DB-free tests that stub `get_workflow`/`start_run`). Consequence: for a workflow the caller may SEE but not run (no roster / approver-only), `require_owned_uploads` + `derive_run_inputs` (reads as the caller, own token) run before the 403. No privilege gain; noted for review.
- **AD-B5:** recheck refusal can leave one unconsumed confirmation row (minted by `prepare_recheck` before the gate) that expires by TTL (900 s).
- Perf note (not changed): `tenant_mcp_tools` resolves policy per catalog tool; refusals (other tenants' servers) are not cached ⇒ one query per such tool per turn.

### For the orchestrator (files outside my list — they encode the OLD rule)
- `test_chat_gateway_routes.py::test_the_permission_keys_are_real_registered_permissions` (reads removed `routes._RUN_PERMISSION`) and `::test_a_confirm_that_starts_a_run_also_needs_runs_trigger` (authorize patched to deny ⇒ now reads the workflow row through the raising `_Conn`). Suggested: drop the `_RUN_PERMISSION` asserts; patch `routes.may_start_plan` to a deny `Decision` in the second (that shape is now pinned by `test_access_rev2_doors::test_pure_cowork_confirm_refusal_keeps_its_shape_and_burns_nothing`).
- PG-only, not run: `test_routes_sessions_runs_characterization.py` pins `("/runs","POST","dep(runs.trigger)")` → should become `current_principal`; `test_2708_hr_runs_trigger.py::test_hr_auditor_alone_is_still_denied_by_the_run_gate` expects the decorator 403 on an UNKNOWN workflow → now 404 (it needs a seeded workflow to assert the 403 `no_permission`).
- `_run_rerun_service.can_rerun` (UI hint) and `routes_v2_runs_inputs` still gate on `runs.trigger` alone — out of the R-9 door list; an explicit member sees `can_rerun=false`.

### Tests
- Pure (`--noconftest -k pure`, 22): `test_pure_run_doors_have_no_runs_trigger_gate_in_front_of_the_row_rule[2]`, `test_pure_may_run_is_may_trigger`, `test_pure_may_start_plan_holder_passes_without_a_db_read`, `test_pure_may_start_plan_non_holder_new_row_plans_stay_closed[3]`, `test_pure_may_start_plan_non_holder_workflow_is_judged_on_its_row`, `test_pure_dispatch_effect_door_reads_ephemeral_for_the_rule`, `test_pure_cowork_confirm_starts_for_an_explicit_member_without_runs_trigger`, `test_pure_cowork_confirm_refusal_keeps_its_shape_and_burns_nothing`, `test_pure_kb_confirm_starts_for_an_explicit_member_without_runs_trigger`, `test_pure_kb_confirm_rule_refusal_is_the_held_card`, `test_pure_kb_confirm_other_refusals_still_raise`, `test_pure_kb_recheck_rule_refusal_is_the_held_card`, `test_pure_workflow_sql_is_the_r9_rule_in_one_statement`, `test_pure_without_runs_trigger_the_workflow_query_still_runs[2]`, `test_pure_role_restricted_server_is_hidden_from_a_non_hr_person`, `test_pure_role_restricted_server_is_offered_to_hr`, `test_pure_another_tenants_tool_is_never_offered` (+ malformed `mcp:` name), `test_pure_unreadable_tenant_tools_drop_mcp_labels_only`.
- Red-when-reverted, checked by restoring each source file from HEAD and rerunning the pure set: membership.py → may_run test red; context.py → 7 red; routes_chat_gateway.py → 2 red + errors; routes_kb_chat_intent.py → red (old path); routes_runs.py → 1 red; routes_v2_workflows.py → 1 red; dispatch.py → import error.
- PG (not run here, G13), table `SCENARIOS` = {member + roster role `tenant.member` ⇒ allowed; member + worker without roster; member + HR roster; member approver-only; `runs.trigger` holder not on HR roster ⇒ denied}: `test_pg_allowed_labels_offer_exactly_what_may_trigger_allows[5]`, `test_pg_confirm_doors_pre_consume_rule[5]`, `test_pg_dispatch_effect_door[5]`, `test_pg_post_runs_door[5]` (200 / 403), `test_pg_v2_run_door[5]` (200 / 403 / 404 per `V2_STATUS`).
- `test_tb_perm_membership.py` (PG): `test_without_runs_trigger_nothing_runs_even_when_assigned` → `test_without_runs_trigger_an_explicit_runner_row_runs[owner|user]` (`via=explicit_user`) + `test_without_runs_trigger_only_an_explicit_runner_row_opens_the_door` (approver-only, no roster, no worker, ephemeral ⇒ `no_permission`).

### Exit gate output
```
ruff check (9 files): All checks passed!
pytest --noconftest test_access_rev2_doors.py: 22 passed, 25 errors (PG fixture absent) · collect 47
ast.parse: test_tb_perm_membership.py ok · test_access_rev2_doors.py ok
wc -l: 499 membership.py · 284 routes_runs.py · 187 routes_v2_workflows.py · 252 routes_kb_chat_intent.py ·
       399 routes_chat_gateway.py · 481 dispatch.py · 339 context.py · 455 test_tb_perm_membership.py ·
       656 test_access_rev2_doors.py
lint-guardrails.sh --staged (temp GIT_INDEX_FILE, my 9 files): ALL CLEAN (real index untouched)
DB-free before/after, 116 related test files (base worktree vs this one), per test id:
  new FAILED only: test_chat_gateway_routes::{test_the_permission_keys_are_real_registered_permissions,
                   test_a_confirm_that_starts_a_run_also_needs_runs_trigger} (old rule, see above)
  other differences = stage-1 files absent from base (PG ERRORs / pure PASSes) + the renamed membership test
  (the v2 regressions in test_er2_run_execution_options / test_run_form_derive / test_v2_upload_access were
   fixed by AD-B4 and re-run green: 6p · 11p · 3p+1E (same E as base))
```
