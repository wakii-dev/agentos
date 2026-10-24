# digital-worker-factory — Stage 0C slice C-run (T-5 ticket trigger, T-6 handoff) — 2026-10-24

Harness: **Orchestration** (poll schedule, child dispatch) + **Governance** (acting person, assignment, readiness) + **Validation** (target input contract, fail-loud). No commit (orchestrator).

## Files
New
- `services/runtime/triggers/__init__.py` · `spawn.py` (exactly-once ledger + `mark_spawns_dispatched` activity) · `targets.py` (shared target checks, `SpawnRefused`) · `ticket_query.py` (tool-schema driven args/items) · `ticket_poll.py` (`register_ticket_trigger`, `poll_ticket_trigger` activity) · `ticket_schedule.py` (`arm_ticket_trigger`) · `workflows.py` (`TicketPollWorkflow`, `CredentialExpiryWorkflow`, `dispatch_spawned`, `run_handoff_step`) · `daily_jobs.py` (C-portal request)
- `services/runtime/activities/handoff.py` (`start_handoff_run`) · `activities/handoff_compile.py` (`compile_handoff_steps`)
- `docs/roadmap/decisions/0093-handoff-step-type-and-workflow-call-op.md` (**Proposed — B signs**)
- Tests: `services/tests/test_dwf_trigger_ticket_poll.py`, `test_dwf_trigger_daily_jobs.py`, `test_dwf_handoff.py`

Edited (owned): `migrations/trigger_cursor.py` (stub filled), `worker.py` (registration + daily-job arming at boot), `workflow.py` (+8 lines: import + `handoff` branch; 2217 ≤ ceiling 2218), `skill_types/__init__.py` (action op family), `test_skill_types_registry.py`.
Edited OUTSIDE my list (minimal, needed): `specs/step_vocab.py` (+`handoff`), `dsl.py` (`StepType` +`handoff`), `ai/intake_mapper.py` (+`workflow_call: action`, pinned by `test_op_family`), `specs/schemas/operation_kinds.schema.json` (op enum + `params_workflow_call` + if/then), `tests/test_op_family.py` (action family = 2 ops), `tests/test_mcp_gate.py::test_an_ad_hoc_write_plan_is_refused_not_run` (plan now names `op_kind="tool_call"`; added assertion that an unnamed op on `action` is refused as ambiguous — B-gate handoff line 63 flagged this break).

## Contracts
- **DB** `trigger_cursor` PK `(tenant_id, trigger_key)`: `workflow_id` FK, `server_key`, `tool_name`, `query`, `interval_s` CHECK 120–300, `watermark` TEXT (newest ticket version, never backwards), `status` active|disabled, `last_polled_at`. `run_spawns` PK `spawn_key`: `tenant_id`, `origin` ticket|handoff, `source_ref` (trigger_key | parent run), `item_key`, `item_version`, `workflow_id` FK, `parent_run_id`/`run_id` FK runs, `claimed_at`, `dispatched_at`. `scheduled_job_days` PK `(job_name, job_day DATE)`, `result` JSONB. RLS pair on the two tenant tables. Idempotent; tests apply it twice.
- **spawn_key** = `sha256(origin \x1f parts)`; ticket parts `(tenant, trigger_key, issue_key, updated)`, handoff parts `(parent_run, step_id, item_key)`. Run inputs carry `_spawn_key` (crash-window orphan adoption), `chain`, `_on_behalf_of`, and `_trigger` / `_handoff`.
- **Pack trigger** `{kind:"ticket", server, tool, query, interval_s}` → `trigger_key = "<workflow_id>#ticket<i>"`; Schedule id `tpoll:<tenant>:<trigger_key>`, interval spec, overlap SKIP, action `TicketPollWorkflow(tenant_id, trigger_key)`.
- **Poll call**: hub `call_tool(..., workflow_id=target, usage_id=<first usage of target on the same server>, worker_id, principal_sub=owner, compiled_effects="read")` — `skill_owner_secret` binding of that usage; write tool ⇒ refused. Args from the tool's `input_schema`: `jql` (watermark as `AND updated >= "yyyy-MM-dd HH:mm" ORDER BY updated ASC`) or `query`/sole required prop + `updated_since`; `top_k` = schema max. Items = the only array-of-objects in output; key `key|id`; version `updated|updated_at|created_at`. First poll: watermark = arm time (Asia/Ho_Chi_Minh). Target receives `inputs.ticket = <item>` → target must declare `ticket` (object).
- **Handoff step** `{type:"handoff", inputs:{target_workflow, inputs, item_key}, outputs:[run_id, target_workflow]}`; op `workflow_call` (action, sole op) compiles to it. Activity `start_handoff_run({parent_run_id, step_id, target_workflow, inputs, item_key})` → `{spawn_key, run_id, workflow_id, inputs, dispatched}`. Refusal codes (non-retryable `ApplicationError.type`): `HandoffParentNotFound`, `HandoffLoop`, `HandoffDepthExceeded` (max 3), `TargetNotFound`, `TargetForbidden` (tenant / `may_run_as_subject`), `TargetNotReady` (not published), `CredentialNotReady` (`mcp_credential_gate.assert_run_ready`), `HandoffInputInvalid`; poll adds `TicketTool/OutputUnsupported`, `TicketPollNoUsage/Forbidden/Refused`.
- **Dispatch**: `start_child_workflow("RunWorkflow", id=run_id, ABANDON, REJECT_DUPLICATE)`; `WorkflowAlreadyStartedError` ⇒ already started; then `mark_spawns_dispatched(keys)`.
- **Metrics**: `factory_metrics.record_run(trigger="ticket"|"handoff", outcome="started"|"refused")` (B-gate request 1); audit `trigger.ticket.polled` (requester, acting_as, credential_id) and `run.handoff`.
- **Daily job** (C-portal request): Schedule `job:mcp-credential-expiry`, cron `0 8 * * *` Asia/Ho_Chi_Minh, overlap SKIP → `CredentialExpiryWorkflow` (day from `workflow.now()`) → `run_credential_expiry_daily(day)` claims `(mcp_credential_expiry, day)` then calls `run_credential_expiry_job(conn)`. Armed at worker boot (`arm_daily_jobs`, create-or-update; failure logged ERROR, not fatal). Claim is never released ⇒ at-most-once per day.

## Tests (PG :5434, mutex, `-n 0`)
- New + touched: `test_dwf_trigger_daily_jobs` (4) + `test_dwf_trigger_ticket_poll` (14) + `test_dwf_handoff` (16) + `test_skill_types_registry` + `test_op_family` + `test_mcp_gate` + `test_step_vocab` + `test_barrier_registry` + `test_dsl` → `103 passed, 1 warning in 12.46s`.
- Regression (workflow/worker/spec_workflow/cross_domain/scheduled_run/uc10/governance_gate/process_ir/skill_spec/workforce_seed/dwf_lib…): `451 passed, 1 failed`; dependent registries (work_chain, invariants, golden, dwf_library_defs, pack_lint, pack_from_template…): `422 passed` after the gate-test fix.
- Pre-existing red: `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` — fails identically on a clean detached `origin/ci` worktree (removed after).
- ruff: All checks passed on every changed `.py`.

## Red-on-revert (each reverted once, restored, `cmp` identical)
Ledger reuse + orphan adoption off, watermark advanced before the batch, loop check off, target checks + input check off, `ALLOW_DUPLICATE` instead of `REJECT_DUPLICATE` → `14 failed, 15 passed` (two-polls, restart×2, orphan, 4×bad input, activity mapping, loop, idempotent, permission, readiness, dispatcher). Daily claim off → `test_job_runs_once_per_day` FAILED.

## Versions
temporalio pinned 1.34.0 (`services/requirements.txt`), `.venv` 1.30.0; Context7 `/temporalio/sdk-python/1.34.0` (child start by name); installed SDK inspected for `start_child_workflow(id_reuse_policy=…)`, `WorkflowAlreadyStartedError`, `ScheduleIntervalSpec`, `SchedulePolicy(overlap=SKIP)`, `ScheduleAlreadyRunningError`/`ScheduleUpdate`. No new dependency.

## Integration requests (orchestrator)
1. `workforce_seed/loader.py` (B-lib2) and `ai/spec_workflow.py:762`: wrap the MCP compile — `compile_handoff_steps(compile_mcp_steps(steps))` from `services.runtime.activities.handoff_compile` (same line count in spec_workflow).
2. Loader / publish door: for each pack workflow trigger `kind:"ticket"` call `await triggers.ticket_schedule.arm_ticket_trigger(client, store, workflow_id=…, trigger=…, index=i)` (or `ticket_poll.register_ticket_trigger` at seed + arm at publish). Pack `triggers` are not persisted anywhere today.
3. B-gate request 2 (run-end `record_run` in `workflow.py`) NOT applied: `workflow.py` has 1 line of ceiling left; put it in the `set_run_status` activity path (`store.set_run_status` / `_with_run_summary`).

## Open questions / new debt (for the ledger)
- OQ: the poll uses the binding of the target's first usage on the same server (no own usage) — B to confirm, or give the trigger its own usage id in the Portal.
- P2: poll calls are audited (`trigger.ticket.polled`) but not written to `tool_invocations` (that ledger is keyed on run/step).
- P2: dev in-process `Executor` does not run `handoff` (Temporal-only).
- P3: >`top_k` tickets with the same minute could stall a JQL poll (minute-resolution watermark).
- P3: no disarm path for a removed ticket trigger (cursor `status='disabled'` exists, schedule delete not wired).
- ADR-0093 is Proposed; B signs before Stage 1 relies on it.
