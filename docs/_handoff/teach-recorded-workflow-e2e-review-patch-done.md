# teach-recorded-workflow-e2e — review patch: integration (PI) + consolidated done

> Agent `teach_pi` · 2026-10-22 · Owner KhoiPD@fpt.com · branch `feat/v3-teach-recorded-workflow`
> (worktree `tmp/wt-teach`, base d339ccd). Nothing committed, no push, no kind.
> Inputs: the five patch handoffs `…-review-patch-teach_{pa,pb,pc,pd,pe}.md` and their REQUESTS.
> The orchestrator writes the ledger (`docs/techdebt/TECHDEBT.md`, ids from TD-0900) and syncs
> the spec §Design / §Tasks from §3 and §4 below.

## 1. Requests executed (root fix → test red-when-reverted)

| # | From | Request | Root fix (layer) | Test (all mutation-checked RED, §5) |
|---|---|---|---|---|
| 1 | PA P1 | rule step with no executable params composed as `drop_rows False + dedupe` | **Validation/Context.** New `ai/_rule_params.py`: `rule_params` compiles the op's structured `rule` into executor params (`filter` → structured `keep_rows` conditions; `dedupe` → key/whole-row; `rename` → map), header-spelled; operands that are a column / `RUN_DATE` / multi-valued / unsupported operators are not compiled. `is_uncompiled` (params == the kind's scaffold, `transform`/`aggregate`) ⇒ the step is **not composed** and a `rule_questions` card (`reason: rule_not_executable`, analysis `op_index`) asks. ONE rule in both composers (`team_compose._build_op_chain`, `_compose_sources._prep_chain`). | `test_teach_rec_pi_compose.py` (6) |
| 2 | PC NE-7 / NE-11 | extras gated at activation, one transaction | `_teach_activation_extras.persist_activation_extras`: param sets (`replace_rows(conn=…)`), owner rows and extra recipients in ONE transaction, closed by `workflow_versions.publish._assert_mcp_gate` on that cursor; `PublishRefused` ⇒ `ActivationExtrasInvalid(notifyExtras, approval_required)` ⇒ everything rolls back, workflow reverted. `row["definition"]` for both uses. | `test_teach_rec_pi_activation.py::test_extras_without_a_guarded_approval…`, `…owner_only_notify_needs_no_approval` |
| 3 | PB MAP-10 OQ | row keys across re-activation | **AD-PI-1.** `workflow_param_sets_store.profile_scope` (lineage = `teach-session:<activated_by_session>`, else `workflow_id`) keys every isolated profile (map expansion, test replay row, probe targets); `lineage_rows` + `adopt_row_keys` (same values first, then same label, once each) + `replace_rows(adopt_keys=…)` carry the keys into a re-activation. | `…pi_activation::test_a_re_activation_keeps_row_keys_and_the_profile_lineage`, `…without_a_session_is_its_own_lineage`, `…adopt_row_keys…`, `…expansion_keys…scope` |
| 4 | PD UI-5 | activate with `draft_version` | BE: `TeachActivateBody.draft_version` (optional) ⇒ `409 draft_version_stale` before anything (PATCH already returns `draft_version`). FE: `useTeachSession` remembers the version it WROTE (ref, I/O handle) and sends `max(written, seen)`; 409 ⇒ `LIVE_DRAFT_STALE` + message. | `…pi_activation::test_activation_from_a_stale_draft_version…`; `useTeachSessionLive.test.tsx` (2 new asserts) |
| 5 | PB REQ 5 | MCP door clock + run-start check | `run_param_check.run_start_clock` (ONE step: schedule-zone now → typed check → frozen clock) used by `POST /runs` and `intent/dispatch.start_run` (`_stamp_param_clock`; client `_param_clock` dropped; `ParamInvalid` ⇒ `clarify` frame). | `test_teach_rec_pi_dispatch.py` (2) |
| 6 | PC debt | run list shows scheduled runs to the workflow owner | `store.list_runs(initiator=)`: OR unattended initiator (`run_owner.NON_PERSON_INITIATORS`) AND workflow owner = caller. | `…pi_dispatch::test_the_run_list_shows_a_scheduled_run…` |
| 7 | PD UI-8 | `step_id` in `run.login_resolved` | `session_resume.resolve_login_wait` reads the task's `step_id` (both doors). | `…pi_dispatch::test_login_resolved_names_the_parked_step` |
| 8 | PE R-1 | devices_gc tenant scope | `reap_once` passes `tenant_ids` to `probe_upcoming_firings`. | `test_devices_gc.py` (stub records tenant_ids) |
| 9 | PE R-2 | `schedule_run_actor` = runner rule | `session_probe.workflow_runner(tenant_id=None)` (RUNNER_SQL) is the actor. | `…pi_dispatch::test_a_scheduled_run_acts_for_the_runner…` |
| 10 | PE R-4 | one owner rule for editing a recording | `load_caller_recording` calls `_device_recording_access.require_recording`. | `test_teach_rec_pi_access.py::test_an_orphaned_provisional_recording…` |
| 11 | PE R-3 / DEV-14 | `open_login` linkage | Narrowed: `open_login` ⇒ `probe_id NOT NULL AND run_id IS NULL` (migration CHECK + `edge-job.schema.json` description). | `test_teach_recorded_migrations.py` (bad case added) |
| 12 | PD REQ 6 / CW-4 | server refuses unreachable account check | `replay_test.create`: a check at/after `stop_before_seq` ⇒ 422 `recording_invalid` (`key`, `reason: check`), no job. | `…pi_access::test_an_account_check_past_the_commit_point…` |
| 13 | PD REQ 4 / UI-9 | artifacts by id | `RunSummary.artifacts` + `run_result` card = `{artifact_id, name}` (storage key never to a client); legacy stored rows resolved by exact key on read (`run_summary._artifact_refs`). Portal `downloadUrl(artifact)` → `/artifacts/{id}/download-url`; Cowork keys by id. | `…pi_access::test_a_summary_names_its_files_by_artifact_id…`; `teachRunResultApi.test.ts`, card tests |
| 14 | PD REQ 2 / UI-3 | typed columns post-activation | GET/PUT param set carry `iterate_params` (unreadable recording ⇒ `[]`); FE `paramSetColumns` uses them. | `…pi_access::test_a_param_set_carries_the_typed_columns…`; `workflowSettings.test.tsx` |
| 15 | PB REQ 2 / MAP-11 | preview paths contracted + teach preview inputs | OpenAPI `POST /workflows/{wf_id}/schedule/preview-dates`, `POST /v2/setup/schedule/preview-dates`, schemas `SchedulePreviewRequest` / `SchedulePreview`; FE hand-copied `SchedulePreview` type (`lib/types.ts`; ui-v2 does not import generated), `draftRelativeDefaults(draft)` (proposal relative defaults) → `TeachActivatePanel.previewInputs` → `SchedulePicker`. | `teachSchedulePreview.test.tsx`, `scheduleModel.test.ts`, `SchedulePicker.test.tsx` |
| 16 | PB REQ 2 tail | UI follows a forked recording id | `RecordingEditor` params save: `view.recording_id ≠ current` ⇒ follow it. | `RecordingEditor.test.tsx` (new case) |
| 17 | PB REQ 1 | contract text | `put_workflow_param_set` (MAP-8 truth + lineage), `put_recording_params` (fork), `get_workflow_param_set` (iterate_params). | contracts-check |
| 18 | PD REQ 5 / CW-3 | e2e mock sites out of images | `.dockerignore` += `scripts/e2e`. | `test_teach_rec_pi_image.py` |
| 19 | PD REQ 7 / CW-6 | probe tab leak | `probe.ts` failure path detaches + removes the tab it opened (best-effort, real reason kept). | extension `teach-replay.test.ts` (new case) |
| 20 | PB debt | schedule rows stamped `tenant_id=''` | `activate_flow` schedule INSERT stamps `tenant_id`. (Seed `builtin_usecase_teams` left — ledger.) | `test_teach_rec_s2l_schedule.py` (assert) |

Not done (with reason): **409 RECORDING_FROZEN in OpenAPI** — the legacy `POST /v2/setup/teach/{sid}/recordings/{rid}/params` is not contracted at all (ledger row). **Teach activate in OpenAPI** — `/teach/{session_id}/activate` is not contracted (ledger row); the `draft_version` field is documented in the route model.

Integration fixes found by the regression (not requests): the store double in `test_dataset_read_access.py` gets an `audit()` method, because PB MAP-5 now audits schedule edits. In `test_teach_rec_{params_api,steplist_api}.py` the session-store double is also patched on the canonical `teams_session_store`, which R-4's single owner rule reads. Composer fixtures/tests whose transform ops had NO rule were the bug the P1 names — given compilable rules (or the asked op asserted): `compose_analysis.json` (einvoice + warehouse; also the lane analyses — every stream keeps one prep step for `apply_rules`), `test_teach_rec_{compose,r2x_placement,r4b_normal_form,s3m_compose}.py`; the LLM_MOCK analyzer double declares `rule: {type: dedupe}` (AD-PI-3) so `test_coherence_p6b` keeps its original assertions.

## 2. Contracts / shapes changed
* `RunSummary.artifacts[]` and chat card `run_result.artifacts[]`: `{artifact_id: integer ≥1, name}` (was `{name, object_key}`).
* `WorkflowParamSet.iterate_params?: RecordingParam[]` (GET + PUT).
* New paths `POST /workflows/{wf_id}/schedule/preview-dates`, `POST /v2/setup/schedule/preview-dates`; schemas `SchedulePreviewRequest`, `SchedulePreview`.
* `edge_jobs` linkage CHECK + `edge-job.schema.json` `probe_id`: `open_login` is probe-only.
* `POST /teach/{id}/activate` body: optional `draft_version` ⇒ `409 draft_version_stale` (route not in OpenAPI).
* `run.login_resolved` audit payload gains `step_id`. `rule_questions[]` gains `reason: rule_not_executable`.
* `make contracts-gen && git add contracts && make contracts-check` ⇒ OK (contracts staged, not committed).

## 3. Autonomous decisions (all agents — orchestrator: spec §Design "Autonomous Decisions")

**PA (composer)**
* AD-PA-1 — schema field descriptions (`quote`, `rule`, `applies_to`, `target_url`) stay one-line definitional contract text, outside "no prompt tuning" (B sign-off requested).
* AD-PA-2 — a quoted notify request naming only an outside address composes an owner-only notify (the outside address is dropped, never proposed/stored/sent).
* AD-PA-3 — CMP-3 partial: "same written (exact-host) address + same declared keys" stays a compose-time fold (visible param-set proposal); name templates / name-derived values / empty-address groups removed.
* AD-PA-4 — the sample-file rule reads structure only (acquisition method, file named on an instruction line, fan-in); stored analyses without `instructed` count as not instructed.
* AD-PA-5 — an unmappable key rule is asked, never a stream step.

**PB (map, params, schedules)**
* AD-PB-1 (MAP-1) — freeze a run parameter CLOCK (`_param_clock` = instant + IANA zone of the schedule), not resolved values; manual run without schedule ⇒ ICT default.
* AD-PB-2 (MAP-3) — only frozen (`active` + skill) recordings fork on a params PUT; drafts edit in place; the fork is a draft promoted by the existing lifecycle.
* AD-PB-3 (MAP-4) — legacy v1 POST merges additively into a v2 row; frozen ⇒ 409.
* AD-PB-4 (MAP-6) — fail closed at the interpreter collapse seam (`PartsMissing`), not lineage-stamping downstream merges.
* AD-PB-5 (MAP-12) — schedule zone from the DB row (tenant-scoped, enabled first), not Temporal action args.

**PC (notify, summary, streams)**
* AD-PC-1 (NE-5) — FPT Chat carries deterministic numbers + link only; the verified narrative stays on the run page / chat card.
* AD-PC-2 (UI-1) — no `Last-Event-ID` (or 0 / unreadable) replays the whole retained run log, as the teach stream.
* AD-PC-3 (NE-2) — no blanket `workflow.view` access to runs; the owner of an unattended run is the workflow owner.
* AD-PC-4 (UI-1) — `run_stream_events` has no FK to `runs` (publishers may name a run before its row commits); 30-day retention; counter rows kept so a seq is never reused.

**PD (Portal + Cowork)** (labels assigned here; decisions stated in teach_pd's table)
* AD-PD-1 (CW-10) — a `submits` marker is not a commit; no refusal of `submits:true` without a stop; the guarantee stays the server's `stop_before_seq`.
* AD-PD-2 (UI-1) — run-stream dedupe by `seq` only within one connection; a new connection resets it.
* AD-PD-3 (UI-2) — the first connection reads from `0`: the durable replay is the run's read model (rebuilds `awaiting_login`).
* AD-PD-4 (UI-4) — a live `chat_turn` from the other door triggers a transcript refetch instead of rendering the redacted payload.
* AD-PD-5 (CW-2) — a connection the host cannot place is `Unidentified` (never served, never evicts Default); a hello timeout is refused.
* AD-PD-6 (CW-7) — enforcer Deny/Ask leaves no refusal report ("decide, then act"); the host's per-kind ceiling refusal does.

**PE (devices)**
* AD-PE-1 (DEV-9) — a pre-firing probe checks the owner's freshest capable machine; a run leasing elsewhere and meeting a sign-in page parks `awaiting_login` (the probe is an early warning, not placement).
* AD-PE-2 — an expired `session_probe` settles `offline`; probe notices go through the sweep's outbox, at most once per reason.
* AD-PE-3 — the owner of a provisional recording whose teach session is gone = `recorded_by`.
* AD-PE-4 — a step-list save may change only `effect` and `submits` of a kept step (plus delete / reorder).

**PI (integration)**
* AD-PI-1 (MAP-10) — an isolated profile is keyed on the workflow LINEAGE: every workflow activated from one teach session (`activated_by_session`) is one lineage (`teach-session:<sid>`), else the workflow id. A re-activation inherits row keys from the newest active list of the same step in the lineage, matching rows by identical values, then by label, each key once; unmatched rows get new keys. Pre-go-live consequence: profiles of already-activated session workflows get a new directory once (no production profiles exist).
* AD-PI-2 (PA P1) — compile-or-ask: the composer builds a rule step only from params compiled out of the op's structured `rule`; vocabulary today = `filter` (keep rows whose ONE column compares to literal value(s): eq/ne/gt/gte/lt/lte/contains/not_contains/between), `dedupe`, `rename`. Everything else (normalize, derive, sort, flag, aggregate, unary/`in`/`not_in`, column-vs-column, `RUN_DATE`) is asked, never a scaffold. `detect` keeps its no-op scaffold (the activate gate already refuses it). A `filter` rule means "keep the matching rows" (taxonomy `compare`).
* AD-PI-3 — the LLM_MOCK analyzer double declares `rule: {type: dedupe}` on its cleaning op — exactly what its composed step always ran (behaviour unchanged).
* AD-PI-4 (NE-7) — the version-pin gate runs on the activation transaction always (with or without extras); it equals the activate-time gate plus the extras just written.
* AD-PI-5 (UI-5) — `draft_version` on activate is optional (older clients unchecked, as PATCH); the Portal sends max(version it wrote, version it saw).
* AD-PI-6 — the chat/MCP door stamps the clock only when the definition replays recordings (nothing to resolve otherwise); a typed refusal is a `clarify` frame (asked), a bad stored zone a `DispatchError`.
* AD-PI-7 (UI-9) — summaries store and answer artifact ids; rows stored before are resolved by their exact key on read, an unresolvable one is dropped (never matched by name).
* AD-PI-8 (UI-3) — `iterate_params` empty when the recording is unreadable (rows still shown; save refused by name).
* AD-PI-9 (DEV-14) — `open_login` narrowed to the probe link (no producer exists for a run link; implementing one = gold-plating).
* AD-PI-10 — `schedule_run_actor` follows RUNNER_SQL: a schedule row without creator now acts for the workflow `owner_sub` (was `created_by`).
* AD-PI-11 (CW-4) — the server refusal uses the existing `recording_invalid` code with `reason: check` (no new code).

## 4. Debt for the ledger (consolidated; orchestrator assigns TD ids)

| Sev | Area | Source | Description | Fix | Status |
|---|---|---|---|---|---|
| P1 | ai/teach | PA | Rule op with no executable params composed as `drop_rows False + dedupe` | `_rule_params` compile-or-ask (§1 #1) | Done (PI) |
| P2 | ai/teach | PI | Rule compiler covers filter/dedupe/rename only; normalize/derive/sort/flag/aggregate/unary rules are asked (more questions, possible BR-uncovered activation refusals) | Extend `_rule_params` per rule type with the executor vocabulary (normalize ops, derive expr from quote, aggregate needs a function in the rule schema) | Open |
| P2 | ai/teach | PA CMP-11 | `analyzer.consensus_samples` has no admin UI; cost delta unmeasured; `LLMService` thread safety unverified | Admin UI + audit; measure tokens/latency; one instance per sample | Open |
| P2 | process | PA CMP-10 | Golden no longer held out | Independent agent writes ≥20-case synthetic held-out; report strict | Open |
| P3 | ai | PA CMP-15 | Fused skills built after `op_to_skill` (second construction path) | Rebuild fused skill through `op_to_skill` (multi-op) | Open |
| P3 | ai | PA CMP-16 | `llm_service.py` at 500 LOC | Split the module | Open |
| P3 | test | PA CMP-17 | Route→worker `actor_email` hop not asserted | Record kwarg in `test_routes_teams_chat` double + assert | Open |
| P2 | runtime | PB MAP-17 | Overlap SKIP ineffective by construction (bootstrap returns at once) | Running-run check + notice in `create_scheduled_run` | Open (raise D-3) |
| P2 | devices | PB MAP-8 | No server→machine profile-delete signal (contract text now says so) | Extend TD-0907: job kind + gateway frame + host handler | Open |
| P2 | intent | PB | `dispatch.start_run` without clock/check | `run_start_clock` (§1 #5) | Done (PI) |
| P3 | runtime | PB | Seed `builtin_usecase_teams` schedule rows still `tenant_id=''` (activate_flow fixed) | Stamp the seeded workflow's tenant | Open |
| P3 | test | PB | Already failing before this branch (fails on d339ccd): `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` (`.strip()` on a `Query` default, `routes_v2_setup_recordings.py:31`) | Fix the default | Open |
| P3 | test | PI | Already failing before this branch (fails on d339ccd): `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` (unexpected `_fetch_receipt` input wired) | Fix the wiring expectation or the producer | Open |
| P3 | test | PI | Flaky under CPU load: `test_temporal_governance_gate.py::test_temporal_governance_gate_escalate_approve_proceeds` ("Workflow timed out") | Make its time-skipping wait robust | Open |
| P3 | api/ui | PB MAP-10 | Re-activation lost row keys | Lineage keys (§1 #3) | Done (PI) |
| P3 | api | PC | `GET /runs` hid scheduled runs from the workflow owner | §1 #6 | Done (PI) |
| P3 | api | PC | `drain_durable` chases `last_seq+1` for ≤3 s on a seq-less wake-up | Carry the seq in the wake-up envelope | Open |
| P3 | notify | PC | Lost commit-ack on the claim leaves `sending` ⇒ next attempt reports ambiguous (at-most-once by design, audited) | — | Deferred (by design) |
| P3 | ui | PD | Post-activation param table value-typed | `iterate_params` (§1 #14) | Done (PI) |
| P3 | ui | PD | `lib/kbDebounce.ts::useDebouncedValue` is a generic hook used outside KB | Move to `lib/useDebouncedValue.ts` | Open |
| P3 | devices | PE DEV-9 | Multi-machine probing (only if B wants it) | Widen probe index by device + notice policy | Open (B decision) |
| P3 | contracts | PE DEV-14 | `open_login` + `run_id` without producer | Narrowed (§1 #11) | Done (PI) |
| P3 | devices | PE DEV-15 | `devices/jobs.py` 498/500, `ai/trial_runner.py` 500/500 | Split `create_runless`/`to_wire` → `jobs_runless.py`; trial evidence wiring out of `trial_runner` | Open |
| P3 | devices | PE R-2 | `schedule_run_actor` own runner rule | RUNNER_SQL (§1 #9) | Done (PI) |
| P3 | api | PE | Other `_devices_internal` async handlers do light sync DB I/O inline | Thread-offload sweep of the internal router | Open |
| P2 | runtime | PI | `activate_flow` stores `workflow_schedules.created_by = supervisor` (free-text "người giám sát", may be blank/another person) — RUNNER_SQL reads `s.created_by` first, so a scheduled run / probe may act for the supervisor string instead of the activating owner | Store `created_by` (the caller) on the schedule row; keep supervisor elsewhere | Open |
| P3 | contracts | PI | `POST /teach/{session_id}/activate` (incl. `draft_version`) not in OpenAPI | Contract the route + regenerate | Open |
| P3 | contracts | PI | Legacy `POST /v2/setup/teach/{sid}/recordings/{rid}/params` (409 `RECORDING_FROZEN`) and the BFF alias `/v2/setup/workflows/{wf}/schedule/preview-dates` (what the Portal calls) not contracted | Contract or retire the legacy routes | Open |

## 5. Mutation check (each fix reverted in place, its test run, restored)
* Backend `scratchpad/pi/mut.py`: **23/23 RED** (NE-7 gate, NE-7 one txn, MAP-10 adopt / scope / expand, UI-5 BE, PA ask / compile / operand, MCP clock, list_runs owner, UI-8, R-1, R-2 runner + SQL, R-4, CW-4, UI-9 writer + legacy read, UI-3, DEV-14, schedule tenant, CW-3). (UI-9 writer was GREEN at first — masked by the read-side legacy resolver; the test now also asserts the stored row ⇒ RED.)
* Frontend/extension `scratchpad/pi/mut_fe.py`: **8/8 RED** (UI-5 send + 409, MAP-11 helper + panel, MAP-3 fork follow, UI-3 typed columns, UI-9 by id, CW-6).

## 6. Full regression (real numbers)
* **PG `-n 0`, port 5434, worker `teach_pi`**, 264 test files (every `services/tests` file importing a module changed since d339ccd, plus `test_teach_rec*.py`, `test_teach_recorded*.py`, `test_guard_surfaces.py`, migration / registry / contract / stream tests, and every changed test file), 12 chunks: **3,897 tests, 3,891 passed, 6 failed, 8 skipped** on the first pass. All 6 failures were then handled:
  * **3 integration fixes** (now green): `test_dataset_read_access.py::test_enabling_schedule_reauthorizes…`. The store double had no `audit()`, which PB MAP-5 now calls. `test_teach_rec_params_api.py::test_another_persons_teach_recording_is_a_404` and `test_teach_rec_steplist_api.py::test_get_returns_the_steps…`. Their session-store double was patched only on `routes_device_recordings`; it is now also patched on the canonical `teams_session_store`, which R-4's single owner rule reads. Re-run: 41 passed.
  * **2 already failing before this branch**, checked on a clean detached worktree at d339ccd (removed afterwards), where both fail: `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` (an extra `_fetch_receipt` input) and `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` (`.strip()` on a `Query` default). For the ledger: the existing PB row, plus a new P3 row for `spec_workflow`.
  * **1 flaky under load**: `test_temporal_governance_gate.py::test_temporal_governance_gate_escalate_approve_proceeds` ("Workflow timed out" while cargo and vitest were running at the same time). It passes on the branch alone (16/16) and in its own chunk 3 times in a row (214/214 each). It passes on the base.
* PI tests: `test_teach_rec_pi_*.py` **23 passed**.
* `make contracts-gen` OK (ts/py/rs, tsc, pydantic, rustfmt), then `git add contracts` and `make contracts-check`: **OK, in sync**.
* `services/ui-v2`: `npm run check:fe` exit 0, `npm run test` **136 files / 1176 tests passed**.
* `services/bff`: `npm run check` exit 0 (**13 files / 231 tests**).
* `apps/cowork`: `vitest` **21 files / 180 passed**, `npm run build` OK.
* `apps/cowork/src-tauri`: `cargo fmt --check` OK, `cargo test` **416 passed, 0 failed**, `cargo clippy --all-targets -D warnings` OK.
* `services/edge-gateway`: `cargo fmt --check` OK, `cargo test` all `ok` (56+9+5+14+5+2), clippy `-D warnings` OK.
* `apps/cowork-extension`: `npm test` **12 files / 222 passed**, typecheck and lint OK.
* `ruff check` on every changed or new `.py`: clean. The 15 whole-tree errors are in files this branch did not touch.
* `scripts/lint-guardrails.sh` (whole repo): **PASSED WITH WARNINGS** (exit 0; the warnings are test-file env reads that were already there). `error_contract_inventory --check-baseline docs/reports/error-contract-inventory.json`: passed.
* Size budgets: every changed file is within its budget or baseline ceiling. `team_compose.py` 499/500, `store.py` 956/956, `activate_flow.py` 674/675, `map_step.py` 491/500, `_teach_activation_extras.py` 314. `bridge.rs` counts non-test LOC (497).

## 7. Requests to the orchestrator
1. Write §4 into the ledger and §3 into spec §Design; mark the §1 items in spec §Tasks.
2. **Run the live golden + `teach_recorded*` lanes** before claiming R-2: PA's analysis-time fixes (N, R, S, CMP-6/7/8) and PI's compile-or-ask (#1) change composed teams; offline re-compose cannot measure them. Expect more `rule_not_executable` questions where the model's rule is outside the compiler vocabulary (debt row P2), and BR-coverage activation refusals for those ops. The lane analyses (`compose_analysis.json` einvoice + warehouse) now carry compilable rules, so `apply_rules` still finds one prep step per stream.
3. B sign-off: AD-PA-1, AD-PA-2, AD-PI-1 (lineage = teach session), AD-PI-2 (filter = keep matching rows).
4. Commit-time: stage `contracts/**` with the yaml (already staged by `git add contracts`).

## 8. Files (PI)
New: `services/runtime/ai/_rule_params.py`; tests `services/tests/test_teach_rec_pi_{activation,compose,dispatch,access,image}.py`, `services/ui-v2/src/components/teach/teachSchedulePreview.test.tsx`; this handoff.
Edited (backend): `services/api/{_teach_activation_extras,routes_teach,_run_start_service,routes_recording_versions,routes_workflow_param_sets,devices_gc}.py`, `services/runtime/{workflow_param_sets_store,map_step,run_param_check,store,session_resume,session_runner_gate,run_summary}.py`, `services/runtime/devices/{replay_test,session_probe}.py`, `services/runtime/intent/dispatch.py`, `services/runtime/ai/{team_compose,_compose_sources,chat_card_schema,job_analyzer_mock,activate_flow}.py`, `services/runtime/migrations/edge_jobs_teach_kinds.py`, `.dockerignore`.
Edited (contracts): `contracts/openapi/agentos-core.yaml`, `contracts/schemas/{chat-card,edge-job}.schema.json`, `contracts/generated/**` (regenerated).
Edited (FE/apps): ui-v2 `lib/{api,types,teachApi,teachParamSetApi,teachRunResultApi,teachRunResultApi.test}.ts`, `components/teach/{useTeachSession.ts,teachActivationFollowUp.ts,TeachActivatePanel.tsx,TeachRunResultCard.tsx,useTeachSessionLive.test.tsx,teachRecordedCards.test.tsx}`, `components/wizard/schedule/{scheduleModel.ts,scheduleModel.test.ts,SchedulePicker.test.tsx}`, `components/recording/{RecordingEditor.tsx,RecordingEditor.test.tsx}`, `components/workflows/{workflowSettingsModel.ts,workflowSettings.test.tsx}`, `pages/TeachWorkflow.tsx`; Cowork `src/ui/{RunResultView.tsx,liveViews.test.tsx}`, `src/test/samples.ts`; extension `src/probe.ts`, `tests/teach-replay.test.ts`.
Edited (tests/fixtures): `services/tests/{test_teach_rec_params_api,test_teach_rec_steplist_api,test_teach_rec_s2l_activation,test_teach_rec_compose,test_teach_rec_r2x_placement,test_teach_rec_r4b_normal_form,test_teach_rec_s3m_compose,test_teach_rec_params,test_teach_rec_pc_streams,test_teach_rec_s2l_schedule,test_teach_recorded_migrations,test_devices_gc,test_dataset_read_access}.py`, `services/tests/fixtures/teach_recorded/{compose_analysis.json,generic_warehouse/compose_analysis.json}`.

Versions: no new dependency (npm, crate or pip); stdlib/psycopg/pydantic as pinned. Context7 not needed.
