# digital-worker-factory — Stage 0C slice C-wire (integration of 0A/0B/0C) — 2026-10-24

> Owner KhoiPD@fpt.com · branch `feat/digital-worker-factory` · not committed (orchestrator commits).
> Harness: **Orchestration** (Temporal Schedules armed/disarmed by ONE reconcile) · **Governance**
> (only `published` is armed; a trigger is its own credential usage in the ONE readiness rule) ·
> **Observability** (run-end `agentos_factory_runs_total`, `agentos_factory_trigger_sync_total`).

## Design decisions (no new table, no migration)
- **Durable home of pack triggers = the workflow definition.** The loader copies a workflow's
  armable triggers (`schedule`, `ticket`; not `chat`/`handoff`) into `definition["triggers"]`
  → stored in `workflows.definition_json` AND the immutable `workflow_versions` row (versioned with
  the definition, survives archive/unarchive and restarts; no pack file read at runtime §5.1).
  Packs without armable triggers keep their definition hash (no version churn).
- **Materialised state = existing tables:** ticket → `trigger_cursor` (status active|disabled,
  watermark kept); schedule → `workflow_schedules` (id `trg_<sha256(wf)[:16]>_schedule<i>` — the
  `trg_` prefix marks pack rows, the route only mints `sched_`; `created_by` = worker owner;
  `enabled` = armed; Temporal id `agentos-<row id>`, action id `sched-run-<row id>`,
  `ScheduledRunWorkflow` via `temporal_schedule.build_scheduled_run_schedule`).
- **ONE arming path** `triggers/arming.py::sync_workflow_triggers(client, store, wf)`: desired =
  `status == 'published'`; every declared trigger create-or-update (deterministic ids ⇒ re-install
  never duplicates), every other row of the workflow disarmed (Temporal schedule deleted first,
  row kept). Callers: (1) publish door post-commit — new `register_post_publish_hook` in
  `workflow_versions/published.py`, run by `refresh_published_examples` (the post-commit half every
  `set_published` caller already calls — no second publish path); (2) archive
  (`api/_workflow_lifecycle.archive_workflow`, step 4b); (3) worker boot
  `reconcile_all_triggers` (backstop). A publish of a workflow with no triggers costs one query,
  no Temporal connection. Temporal down/unconfigured ⇒ publish stands, ERROR + metric
  `deferred|error`, armed at next worker boot (degrade-to-resolvable).

## Orchestrator fixes (round 2, 2026-10-24)
1. **P1 R-18 — pack schedules + ticket polls act as the worker owner.** ONE owner rule
   `triggers/targets.py::OWNER_SQL` / `worker_owner()` (worker row `owner_sub` — for an HO-shared
   instance its own `<id>.<tenant>` worker row — else `workflows.owner_sub`); `load_target` (ticket,
   handoff) uses the same SQL. Existing schedule path reused: `schedule_identity.apply_schedule_identity`
   detects a pack firing from the SERVER-side action id (`arming.pack_schedule_firing`:
   `activity.info().workflow_id` starts `sched-run-trg_` and matches a `trg_` row of that workflow —
   never from run inputs a person could set) ⇒ gate subject + `_on_behalf_of` = owner; no owner ⇒
   non-retryable `OwnerMissing`. Person schedules keep the creator rule. Arming: no owner ⇒ nothing
   armed (`refused="owner_missing"`, ERROR log, audit `trigger.arm_refused`, metric `refused`).
2. **P2 readiness scope.** ONE function `missing_credentials(..., scope=)`: `all` (default — status
   view `_mcp_credentials_view` unchanged, reports trigger usages), `workflow` (step usages only —
   default of the gate's `missing_for` / `assert_bindings_ready` / `assert_run_ready` ⇒ publish,
   activate, chat, schedule, handoff), `trigger:<id>` (steps + that trigger — the poll and the arming
   of that trigger). Unknown scope ⇒ `ValueError`. Effect: an unbound/revoked trigger credential no
   longer blocks publish or chat; that ticket trigger is not armed (`blocked`) and its poll refuses
   before any call.

## Files
New: `services/runtime/triggers/pack_triggers.py` (pure naming), `triggers/arming.py`,
`triggers/run_metrics.py`, `workforce_seed/pack_checks.py` (skill-step/degrade/ticket checks moved
out of loader §6.2), `services/runtime/workflow_step_policy.py` (verbatim move from workflow.py),
tests `services/tests/_dwf_wire_support.py`, `test_dwf_wire_triggers.py` (9),
`test_dwf_wire_trigger_creds.py` (6), `test_dwf_wire_handoff_metrics.py` (6),
`test_dwf_wire_tool_hints.py` (4), `test_dwf_wire_owner.py` (4).
Edited (owned): `workforce_seed/{loader,pack_v2,pack_tools,writers}.py`,
`workflow_versions/published.py` (post-publish hook registry + loads `triggers.arming`),
`triggers/{ticket_poll,ticket_schedule}.py`, `workflow.py`, `ai/spec_workflow.py`,
`tools/mcp_credentials_resolve.py`, `worker.py`.
Edited OUTSIDE my list (minimal, please review):
- `services/api/_workflow_lifecycle.py` — 3 lines: archive disarms ticket polls (`sync_after_transition`).
- `services/runtime/schedule_identity.py` (B-gate) — pack firing ⇒ worker owner (fix 1).
- `services/runtime/tools/mcp_credential_gate.py` (B-gate) — `scope` pass-through, default `workflow` (fix 2).
- `services/tests/test_dwf_trigger_ticket_poll.py` (C-run) — the hub test's definition declares the
  trigger; expected `usage_id` is now `trigger:ticket0`.
- `services/tests/fixtures/pack_lint/worker-good.json` (B-lint) — the "good" pack's ticket trigger
  polled `jira_search` without `allow_tools` listing it and without a `ticket` input; both are now
  install errors (the poll could never run). Added the tool + a `ticket` object input.

## Contracts (field by field)
- `definition.triggers[]` = pack trigger objects verbatim (`WorkerPackTriggerTicket|Schedule`).
  `trigger_id` = `<kind><i>` (per-kind index); ticket cursor key `<wf>#ticket<i>` (unchanged C-run);
  Temporal `tpoll:<tenant>:<key>` (unchanged).
- **Trigger usage**: `definition_usages()` appends `{usage_id: "trigger:<trigger_id>", server_key,
  skill_id: None, trigger_id, label: "quét ticket <tool>"}` per ticket trigger ⇒ `bind_credential`,
  `bind_credential_for_server`, `missing_credentials`, `assert_bindings_ready` (publish hook) and
  `assert_run_ready` (all run doors incl. the poll's `assert_target_runnable`) all see it. Binding row
  = `skill_credential_bindings(tenant, workflow_id, usage_id='trigger:ticket0', server_key)`.
  Refusal sentence head: "Bộ kích hoạt '<label>' của quy trình '<name>' …". Which usages count
  depends on `scope` (see fixes above).
- **Poll**: `poll_usage(definition, trigger_key, server)` → the trigger's own usage; undeclared ⇒
  `TicketPollNoUsage`. Unbound ⇒ `CredentialNotReady` before any hub call.
- **Loader**: `published_definition` = `compile_handoff_steps(compile_mcp_steps(steps))` + `triggers`.
  Offline checks: ticket needs server/tool/query, `interval_s` int 120–300; schedule 5-field cron;
  ticket tool must be a declared READ tool of the pack; the workflow must declare input `ticket`.
  Shared packs: `target_workflow` / trigger `from` naming a pack workflow → `<id>.<tenant>`.
- `spec_workflow.build_workflow_definition`: same wrap at its compile point (1051 = ceiling).
- **Tool hints (orchestrator add-on)**: `pack_tools._from_contract` keeps `annotations`;
  `catalog_lookup` selects `annotations`; `writers._seed_tool` writes/updates
  `mcp_server_tools.annotations`; `loader._pack_tool` passes `destructive=is_destructive(annotations)`.
- **Run-end metric**: `set_run_status` activity wraps the store write in
  `run_metrics.recording_run_end` → `record_run(worker, workflow, trigger, outcome)` once, only on a
  non-terminal → terminal transition. trigger from `runs.initiator` (`ticket_poll`→ticket,
  `handoff`→handoff, `scheduler`→schedule) else inputs `plan_hash`→chat else manual; outcome
  `succeeded`, else (`failed|cancelled|degraded`) `failed`.
- New metric `agentos_factory_trigger_sync_total{outcome=ok|error|deferred}`.

## Tests (PG :5434, mutex, `-n 0`)
- **Round 2:** wire + C-run poll suites `39 passed`; regression (139 files, + chat/intent/MCP suites)
  `2272 passed, 3 failed, 8 skipped` — the 3 are the pre-existing reds listed below.
- Wire + lint + C-run poll: `77 passed in 13.30s`.
- Regression (116 files: loader/seed/dwf_lib*/lib2/gate/handoff/trigger/mcp_credentials/mcp_gate/
  workflow*/worker*/spec_workflow/usecase seeds/version_pin/lifecycle/temporal_*/scheduled_run/
  orphan reaper/replay/module split…): `1555 passed, 5 failed, 8 skipped` → 2 were the lint
  fixture (fixed, green above); 3 pre-existing, red identically on a clean detached HEAD worktree
  (removed): `test_workflow_update_owner_gate.py::{test_refused_definition_edit_does_not_reassign_the_owner,
  test_mutable_workflow_gets_definition_and_owner_in_one_put}` (persona-name rule on 'Chủ Ban Đầu'),
  `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output`.
- `pack_lint.py services/runtime/workforce_seed/packs/drafts/*.json --json`: `ERR_MCP_APPROVAL_REQUIRED`
  **4 → 0**; loader findings 32 → 28 (remaining = skill_spec invalid, unrelated); no trigger finding.
- ruff: All checks passed (spec_workflow.py:889 F401 is pre-existing on HEAD). secret-scan: CLEAN.
- Sizes: workflow.py 2217 → 2054 (ceiling 2218 — orchestrator may ratchet the baseline), loader 482,
  spec_workflow 1051 (= ceiling), worker 480, new files ≤ 330.

## Red-on-revert (each reverted, run, restored)
| Revert | Result |
|---|---|
| post-publish hooks not run | 6 failed (arm once, re-arm, archive, removed trigger, cred publish+arm, poll) |
| `definition_usages` without trigger usages | 5 failed (all cred tests) |
| loader without `compile_handoff_steps` | 2 failed · spec_workflow without it: 1 failed |
| `set_run_status` without `recording_run_end` | 1 failed |
| `instance_view` without id retarget | 1 failed |
| random schedule row id (non-deterministic) | 4 failed |
| poll_usage ignores the trigger usage | 1 failed (C-run hub test) |
| archive without `sync_after_transition` | 1 failed |
| `_from_contract` drops annotations + seed drops column | 3 failed |
| fix 1: `schedule_identity` ignores the pack firing (owner = None) | 2 failed (fire acts as owner, OwnerMissing) |
| fix 1: arming without the owner gate | 2 failed (no owner ⇒ never armed ×2) |
| fix 2: `_in_scope` always true (no scope) | 3 failed (publish with unbound trigger, bind arms, chat not blocked) |
| fix 2: poll without the trigger scope | 2 failed (unbound / revoked trigger ⇒ poll refuses) |

## Versions
temporalio 1.30.0 in `.venv` (pin 1.34.0): `ScheduleHandle.delete` raises `RPCError(NOT_FOUND)` for a
missing schedule (inspected source) → treated as already disarmed. prometheus_client 0.26.0,
psycopg 3.3.6. No new dependency. Context7 not used (no new library API) — `unverified` vs latest.

## Open questions / new debt (for the ledger)
- Resolved (orchestrator, round 2): trigger-credential scope; pack schedules act as the worker owner.
- OQ: re-publish re-enables a pack schedule a person paused through the schedule route.
- **Debt P2 (orchestrator: record):** deprecate does not call the disarm
  (`_workflows_lifecycle_state.py` is at 499/500). Mitigation: the poll skips non-published targets
  (no call, no run) and the worker-boot reconcile disarms. Fix: one call
  `arming.resync_triggers(store, [wf_id])` after the deprecate write once that file is split.
- P2: archive is blocked by an enabled pack schedule row (existing `active_blockers` rule) unless forced.
- P3: `trigger_id` is a per-kind index — reordering triggers in a new version re-keys them (new cursor,
  old one disabled, watermark not carried; its binding must be re-done).
- P3: `_post_publish` takes the store from `connection.__self__` (falls back to `Store()`).

## Integration requests
- **C-portal `services/api/routes_mcp_credentials.py`:** after a bind / unbind / revoke that touches a
  `trigger:*` usage (or always — a workflow without triggers costs one query), call
  `services.runtime.triggers.arming.resync_triggers(store, [workflow_id])` so the trigger arms on bind
  without waiting for a publish or worker restart (tested via the same call in
  `test_binding_the_trigger_usage_arms_it`).
- `scripts/.code-health-size-baseline.tsv`: ratchet `services/runtime/workflow.py` ceiling 2218 → 2054.
