# teach-recorded-workflow-e2e — review patch PB (map, typed params, schedules)

Agent `teach_pb` · area MAP-1..MAP-17 (`scratchpad/rev_map.md`, review Pass 1) · 2026-10-22 ·
no commit, no kind.

## Finding → fix → test → status

| ID | Sev | Root (layer) | Fix | Test (red when reverted, mutation-checked) | Status |
|---|---|---|---|---|---|
| MAP-1 | P1 | Context: the send (`replay_payload._typed_params`) resolved relative values with `now()` in UTC; no run-level instant existed | **Run parameter clock.** `run_param_check.param_clock/clock_of` + `PARAM_CLOCK_KEY="_param_clock"` = `{at: ISO+offset, tz: IANA}`. Taken ONCE at run creation in the workflow's schedule zone and frozen into the run inputs (both snapshots): scheduled door `workflow.create_scheduled_run` (after `default_inputs` descriptors; a client/default value is overwritten), manual door `assert_recording_params` returns the clock it checked with → `build_run_inputs(param_clock=…)` (client value dropped). Every send (`_typed_params` v2 path and the v1 `resolve_param_config` path) resolves on that clock; all map children + retries + re-runs therefore get the same period. No clock (test replay, old run) ⇒ now in the DEFAULT zone (ICT), not UTC. Malformed clock ⇒ `param_invalid`, never "now". | `test_teach_rec_pb_clock.py`: `test_send_resolves_last_month_on_the_run_clock_in_the_schedule_zone` (2026-11-01 05:00 ICT ⇒ 01/10/2026, also given as the UTC instant), `test_a_legacy_relative_resolves_on_the_same_clock`, `test_a_malformed_clock_fails_the_send_by_name`, `test_a_scheduled_firing_freezes_its_clock_in_the_schedule_zone`, `test_post_runs_freezes_the_server_clock_and_drops_a_client_one`, `test_build_run_inputs_freezes_the_given_clock_into_both_snapshots` | ✅ fixed |
| MAP-2 | P1 | Validation/Context: `spec_inputs.recording_fetch_ops` walked `steps[]` only | ONE walker `map_step.skill_steps(steps)` (each step + a `kind: map` step's `map.body.skill`); `recording_fetch_ops` uses it ⇒ run-start check (`POST /runs`, schedule), run form and schedule preview all see map bodies | `test_recording_fetch_ops_descends_into_a_map_body`, `test_a_required_runtime_param_of_a_map_body_is_checked_at_run_start`, `test_the_run_form_lists_a_map_bodys_typed_inputs` | ✅ fixed |
| MAP-3 | P1 | Governance/versioning: PUT params bypassed `copy_on_write` | `PUT /recordings/{id}/params` on a frozen (`active`, with skill) recording forks through `recording_lifecycle.copy_on_write(param_config=schema, effect=<stored>)`; the response view names the NEW recording/version; the active row is byte-identical. Audit payload gains `copy_on_write` + `parent_recording_id`. **Also fixed (found here):** `copy_on_write` copied `dynamic_param_config` through `_as_steps`, i.e. a v2 dict became `[]` on every steps-only fork (legacy `PUT /skills/{id}/recordings/{rid}`) — now `_as_param_config` keeps dict/list as stored. | `test_teach_rec_pb_routes.py`: `test_put_params_on_an_active_recording_forks_a_version`, `test_a_steps_only_fork_keeps_the_v2_schema` | ✅ fixed |
| MAP-4 | P1 | Validation: legacy v1 POST wrote a v1 list over a v2 schema (second write path) | v1 POST on a v2 row: `recording_params.merge_v1_params` applies the v1 items ADDITIVELY (fixed/relative set mode+value, relative turns a non-date param into `date` with the step's captured format; `runtime` only reverts fixed/relative; iterate/type/enum/bind/check/expectations kept; unknown key added like a legacy read; omitted params kept) then `validate_schema`, writes v2, answers the v1 view. v1 POST on a frozen recording ⇒ `409 RECORDING_FROZEN` (no mutation). A row still stored as v1 keeps the old v1 behaviour (no forced upgrade). | `test_a_legacy_v1_write_on_a_typed_schema_merges_and_keeps_iterate`, `test_a_legacy_v1_relative_turns_a_runtime_param_into_a_date`, `test_a_legacy_v1_write_on_an_active_recording_is_refused` | ✅ fixed (UI callers may move later — REQUEST 3) |
| MAP-5 | P2 | Observability: no audit | `_audit_schedule` → `schedule.created` (cron, timezone, enabled, `default_input_keys` names only) / `schedule.updated` (`changed` columns; `default_inputs` as key names) / `schedule.deleted`; tenant = caller's. Create INSERT now stamps `tenant_id` (was always `''`). | `test_schedule_create_update_delete_are_audited` | ✅ fixed |
| MAP-6 | P2 | Validation: holes reached `_collapse_to_frame` silently; `_set_expected_parts` crashed on a non-dict op and ignored list refs | Interpreter seam: `_collapse_to_frame` raises `PartsMissing(expected, got)` when a list it would collapse for a single-frame op/reconcile has a `None` part (net 0 lines, ceiling 748 kept). `_set_expected_parts`: guards the op type; stamps a merge whose LIST `input_ref` contains a map-fed name (sum of totals). (Lineage stamping of downstream merges was rejected: a non-merge first op collapses the list to ONE frame, so a later merge with `expected_parts=N` would fail wrongly.) | `test_teach_rec_pb_map.py`: `test_a_hole_in_a_collapsed_list_is_parts_missing`, `test_a_merge_fed_through_a_list_ref_gets_expected_parts_and_odd_ops_are_skipped` | ✅ fixed |
| MAP-7 | P2 | Validation: rows not re-checked at run start | `expand_maps_for_run` validates every active list with `iterate_schema` + `validate_rows` (body recording's CURRENT schema) before expansion ⇒ `MAP_EXPANSION_FAILED: param_invalid: …`, non-retryable, no child, no `map_item` event | `test_a_stale_row_fails_expansion_before_any_child_or_event` | ✅ fixed |
| MAP-8 | P2 | Integration: no server→machine "delete profile" channel exists (no job kind, gateway frame or host handler); host side is TD-0907 | **Not fixed here (cross-area).** Building a new edge job kind touches contracts + gateway + Cowork (PE/cowork owners). Removed row keys stay in the `param_set.updated` audit (profile key = sha256 of ids, derivable). | — | ❌ REQUEST 1 (contract text) + ledger (extend TD-0907) |
| MAP-9 | P2 | Orchestration: no per-list writer serialisation | `replace_rows` takes `pg_advisory_xact_lock(hashtextextended(lock_key(tenant, workflow, step)))` before reading the active row; the second writer waits, then archives the first list (no 500). | `test_a_second_writer_of_one_list_waits_for_the_first` | ✅ fixed |
| MAP-10 | P2 | Validation: activation trusted the stored draft shape | `_validated_param_sets` re-validates each non-empty draft with the SAME `_clean_param_sets` / `ParamSetPutBody` (label 1..120, values typed, rows 1..50) ⇒ `ActivationExtrasInvalid` `param_invalid` instead of `KeyError`/`AttributeError` 500 / >50 rows. | `test_a_malformed_activation_draft_is_a_coded_refusal` (4 cases) | ✅ fixed; row_key carry-back on re-activation = OQ (REQUEST 4) |
| MAP-11 | P2 | Context: preview showed only `default_inputs` descriptors | Owned-workflow preview (`POST /workflows/{id}/schedule/preview-dates`) merges `_schedule_preview.schema_relative_defaults` (relative defaults of every bound recording's typed schema, map bodies included, same loader/walker as the run check) under the body's `default_inputs` (body wins). | `test_the_owned_preview_shows_a_bound_recordings_relative_default` | 🟡 server side fixed; contract + teach panel = REQUEST 2 |
| MAP-12 | P2 | Context: silent ICT fallback; no tenant/status filter | `run_param_check.schedule_zone(store, wf, tenant)`: tenant-scoped through `workflows`, enabled row first then newest; no schedule ⇒ documented default; DB error propagates; non-IANA zone ⇒ `ScheduleZoneError` (scheduled: non-retryable `InvalidScheduleTimezone`; manual: 422 `param_invalid`). `schedule_now(store, wf, tenant)`. Decision: zone from the DB row, not from the Temporal action args (editing the zone in place cannot rewrite the args reliably; one enabled schedule per workflow is enforced by `SCHEDULE_CONFLICT`). | `test_teach_rec_s2l_runstart.py::test_schedule_now_uses_the_schedule_zone_and_refuses_a_bad_one` (updated: behaviour changed on purpose) | ✅ fixed |
| MAP-13 | P3 | budget | `publish_map_item` + counter → new `services/runtime/map_events.py` (stdlib-only at import); `map_step.publish_map_item` is a lazy wrapper (sandbox import rule kept). `map_step.py` 500 → 489. | `test_map_step_stays_under_its_size_budget` + existing `test_map_step_module_level_imports_are_sandbox_safe` | ✅ fixed |
| MAP-14 | P3 | drift | `over.param_set_id` documented in `_map_config` as INFORMATIONAL (expansion reads the ACTIVE list so a row edit applies to the next run without re-activating). Not dropped: compiled definitions already carry it. | — | ✅ documented |
| MAP-15 | P3 | tenancy | Read-backs now filter `tenant_id` (`workflow_param_sets_store.replace_rows`, `routes_recording_params` PUT). | covered by the existing route tests (no leak was possible) | ✅ fixed |
| MAP-16 | P3 | Orchestration | `compile_map_steps` rewrites body-output refs in EVERY step, not only direct dependents. | `test_a_two_hop_consumers_ref_to_a_body_output_is_rewritten_to_the_map` | ✅ fixed |
| MAP-17 | P3 | Orchestration | **Not fixed; corrected analysis:** the Schedule starts `ScheduledRunWorkflow`, which returns as soon as it has started the DETACHED `RunWorkflow` child — so any Temporal overlap policy (default or explicit `ScheduleOverlapPolicy.SKIP`, temporalio 1.30.0 `SchedulePolicy(overlap=…)`) never sees an overlapping run. A real skip needs a "previous scheduled run still running" check in `create_scheduled_run` + a notice. Raise the ledger row (D-3) to P2 with this cause. | — | ❌ ledger |

All 18 mutations (one per fix, script `scratchpad/teach_pb/mutate.py`) turn their test RED.

## Files changed (mine)

`services/runtime/run_param_check.py` · `services/runtime/devices/replay_payload.py` (date-resolution call site only) ·
`services/runtime/workflow.py` (`create_scheduled_run`) · `services/api/_run_start_service.py` · `services/api/routes_runs.py`
(2 lines: clock hand-off) · `services/runtime/ai/spec_inputs.py` (`recording_fetch_ops` walker) · `services/runtime/map_step.py` ·
`services/runtime/map_events.py` (new) · `services/runtime/workflow_param_sets_store.py` · `services/runtime/specs/interpreter.py`
(`_collapse_to_frame`) · `services/runtime/recording_params.py` (`merge_v1_params`) · `services/runtime/skills/recording_lifecycle.py`
(`copy_on_write` `param_config` + `_as_param_config`) · `services/api/routes_recording_params.py` · `services/api/routes_workflows_schedule.py` ·
`services/api/_schedule_preview.py` · `services/api/_teach_activation_extras.py` · tests: NEW `test_teach_rec_pb_clock.py`,
`test_teach_rec_pb_map.py`, `test_teach_rec_pb_routes.py`; EDITED `test_teach_rec_s2l_runstart.py` (zone test: behaviour changed by MAP-12).

## Contracts / shapes

* Run input `_param_clock = {"at": "<ISO 8601 with offset>", "tz": "<IANA>"}` — server-owned (client value dropped at both doors),
  persisted in `runs.inputs_json`, threaded to activities via `ctx.inputs`/`_inputs` (no consumer change needed).
* `assert_recording_params(store, definition, inputs, tenant_id, *, workflow_id) -> dict` (returns the clock);
  `build_run_inputs(..., param_clock=None)`; `schedule_now(store, wf, tenant_id="")`; `schedule_zone(...)`;
  `ScheduleZoneError`, `ParamClockInvalid`; `map_step.skill_steps`; `recording_params.merge_v1_params`;
  `copy_on_write(..., param_config=None)`; `workflow_param_sets_store.lock_key`.
* `PUT /recordings/{id}/params` on an active recording: `RecordingParamsView` unchanged in shape, `recording_id`/`version` = the fork.
* Legacy `POST /setup/teach/{sid}/recordings/{rid}/params`: new `409 {"error":"RECORDING_FROZEN"}`; on a v2 row the answer is the v1 view of the merged schema.
* Audit events `schedule.created|updated|deleted` (new), `recording.params.updated` (+ `copy_on_write`, `parent_recording_id`).

## Gates (real numbers)

* PG port 5434, `-n 0`, worker `teach_pb`: new PB files 31/31 pass. Broad set (all `test_teach_rec*.py` + migrations, run params,
  relative date, scheduled dispatch, v2 recording contracts, perf transport, er2, version pin, byot audit, service session,
  session gate, orphan reaper, uc10, phase3 crud, lifecycle api, unschedule, skills lifecycle): **918 passed, 5 failed** —
  4 × `test_teach_rec_pc_streams.py` (another agent's in-progress durable run-stream work, `sse_bus`/`run_stream_events`, not touched
  by PB) + `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` (**pre-existing**: red on the
  baseline run before any PB edit — `routes_v2_setup_recordings.py:31` `.strip()` on a `Query` default).
* ruff: clean on all changed files. Budgets: map_step 489/500, run_param_check 169, replay_payload 341, recording_params 348,
  routes_recording_params 236/400, routes_runs 397/400, routes_workflows_schedule 599 (ceiling 664), spec_inputs 1459 (ceiling 1460),
  interpreter 747 (ceiling 748), workflow 2215 (ceiling 2218), tests ≤ 181. No env reads added.
  `error_contract_inventory --check-baseline`: passed.
* Freshness: no new dependency. temporalio 1.30.0 `SchedulePolicy`/`ScheduleOverlapPolicy` inspected locally (MAP-17 analysis only, not used).

## Decisions (for spec §Design "Autonomous Decisions")

1. MAP-1: freeze a CLOCK, not resolved values — one validator still resolves at send (typed + formatted per recording), the clock makes it
   deterministic per run; the zone is the workflow's schedule zone for both doors (manual run without a schedule ⇒ ICT default).
2. MAP-3: fork only frozen (`active` + skill) recordings; drafts/provisional edit in place (unchanged); the fork is a draft — promotion is the
   existing lifecycle (no upgrade proposal sent from the params route, same as the legacy steps route).
3. MAP-4: merge, not refuse, so the two live Portal callers keep working; frozen ⇒ 409.
4. MAP-6: fail closed at the interpreter collapse seam (generic) rather than lineage-stamping downstream merges (wrong after a collapse).
5. MAP-12: zone from the DB row (tenant-scoped, enabled first), not Temporal action args.

## Debt (orchestrator: ledger, ids from TD-0900)

* P2 — MAP-17 corrected: overlap SKIP is ineffective by construction (bootstrap returns at once); add a running-run check + notice in `create_scheduled_run`.
* P2 — MAP-8: no server→machine profile-delete signal (extend TD-0907; contract text currently promises it).
* P2 — `services/runtime/intent/dispatch.py::start_run` (MCP/chat door) creates runs without `check_run_params` and without `_param_clock`
  (its device sends resolve "now" in ICT per send, not per run). Owner: MCP area.
* P3 — other `workflow_schedules` writers (`ai/activate_flow.py:514`, `ai/builtin_usecase_teams.py:210`) still insert `tenant_id=''`.
* P3 — pre-existing red `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` (baseline-proven, not PB).
* P3 — MAP-10 PLAUSIBLE part: a re-activation from a form draft mints new `row_key`s (draft drops them by design) ⇒ isolated sign-ins lost.

## REQUESTS TO OTHER OWNERS

1. **Contracts (orchestrator)** — `agentos-core.yaml` `put_workflow_param_set` description: replace "its isolated profile is scheduled for
   deletion on the machine" with the truth until TD-0907 lands ("the removed row keys are audited; deleting the machine profile is not automatic yet").
   Add `409 RECORDING_FROZEN` to the legacy params POST if it is contracted; note in `put_recording_params` that an active recording answers a NEW `recording_id`/`version`.
2. **Contracts + UI (MAP-11)** — add `POST /workflows/{wf_id}/schedule/preview-dates` and `POST /v2/setup/schedule/preview-dates`
   (`count` 1..5; response `{resolved, next_fire, timezone, firings[{at, resolved}]}`) to OpenAPI + regenerate; `TeachActivatePanel.tsx:110`
   `SchedulePicker` should pass `defaultInputs` from `recording_params.workflow_inputs` relative defaults (the workflow-less teach route
   cannot read recordings), and `scheduleModel.ts` should use the generated type. UI must follow `recording_id` from a PUT params response (fork).
3. **UI (optional, MAP-4)** — `PortalSourceCard.tsx:86`, `RecordingDatePrompt.tsx:67` can move to `PUT /recordings/{id}/params`; the v1 POST is now safe (additive) but legacy.
4. **UI/teach (MAP-10 OQ)** — to keep isolated sign-ins across a re-activation, the form draft would need to carry the server `row_key`s
   (PATCH currently drops them by design); needs a B decision.
5. **MCP owner** — stamp `_param_clock` (`run_param_check.param_clock(schedule_now(store, wf, tenant))`) and run `check_run_params` in `intent/dispatch.start_run`.
