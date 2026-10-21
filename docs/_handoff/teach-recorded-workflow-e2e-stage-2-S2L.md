# teach-recorded-workflow-e2e — Stage 2 · S2-L (integration: core + Portal requests of S2-H/I1/I2/J)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_s2l` · branch `feat/v3-teach-recorded-workflow` (uncommitted; only `contracts/**` staged, as the contract-gen gate needs)
Run as a DAG: S2-L fixed the contract + design (`scratchpad/s2l-design.md`), then 5 parallel sub-agents with disjoint files —
`s2l_a` (B-1 test-replay routes), `s2l_b` (B-2 preview + timezone), `s2l_c` (B-3 run-start params), `s2l_d` (B-4 durable draft +
activation door), `s2l_fe` (F, Portal) — then S2-L integrated, gated, and closed the remaining Portal requests (Cowork link, cron).

## 0. Harness location
Context (R-5/R-7 typed values + param sets durable before activation) · Validation (R-5 typed params at run start + at firing; D-2
map without rows refused at activation) · Governance (R-15 extra recipients: permission precheck, L3 gate at first pin unchanged) ·
Orchestration (R-12 preview of 3 firings, schedule zone stored) · Observability/Evidence (R-6 latest replay per step, failing-step
screenshot through the API).

## 1. Request outcomes (every open request of the Stage-2 handoffs, Cowork excluded)

| Source | Request | Outcome |
|---|---|---|
| S2-I1 D-1 / AD-S2I1-3 | param-set rows + extra recipients typed before activation lost on F5 | ✅ `form_draft.paramSets` / `notifyExtras` / `timezone` (PATCH = shallow merge, validated 422) → hydrated into `teachReducer.state.form` (`teachFormDraft.ts`, `useTeachFormDraft.ts`, debounced 500 ms with `draft_version`, flushed before activate); the ONE activation door persists them (`_teach_activation_extras.py`) |
| S2-I1 D-2 | empty / invalid param set not blocked | ✅ server: every map step of the stored definition needs ≥ 1 row, rows validated by the ONE validator (`iterate_schema` + `validate_rows`) BEFORE writes; failure ⇒ workflow back to `draft`, session activation cleared, 422 naming `paramSets.<step>` |
| S2-I1 R1 | failing-step screenshot route | ✅ `GET /devices/test-replays/{id}/screenshot[?seq]` streamed (`image/jpeg`, `Cache-Control: private, no-store`), owner only, key only from the stored row and equal to the server-minted key; Portal `TeachTestScreenshot.tsx` (blob → object URL, revoked) |
| S2-I1 R2 | per-session latest replay list | ✅ `GET /devices/test-replays?teach_session_id=` (newest per `step_key`, `stale` via the single-read path); Portal reads it on open; events stream resumes from `last_event_seq` (no replay from 0) |
| S2-I1 R3 | `hasNotifyStep` | ✅ `pages/TeachWorkflow.tsx` |
| S2-I1 R4 | WizardFlow writes with `draft_version` | ✅ `teach.patchDraft(…)`, 409 ⇒ reload |
| S2-I1 R5 / S2-I2 R4 | activation timezone | ✅ `ActivateBody.timezone` (IANA, 422 `timezone`), explicit zone wins over tenant zone for `next_run`, `workflow_schedules.timezone`, Temporal spec; teach door fills it from `form_draft.timezone` |
| S2-I1 D-3 | `teachReducer.ts` 497/500 | ✅ form cases → `teachFormReducer.ts` (reducer 417) |
| S2-I2 R1 | preview `count` + `firings[]` | ✅ `_schedule_preview.preview_schedule` (count 1..5, each firing resolved by `resolve_run_inputs` at its own instant); `routes_workflows_schedule.py` 664 → 579 |
| S2-I2 R2 | preview before activation | ✅ `POST /v2/setup/schedule/preview-dates` (same body/response, signed-in user, no workflow); SchedulePicker uses it without `workflowId` |
| S2-I2 R3 | typed params at run start | ✅ `run_param_check.check_run_params` (runtime + relative only; iterate/fixed excluded; pending/legacy/unreadable skipped) from `POST /runs` (422 CodedError, `loc ["body","inputs",key]`, no run row) and `create_scheduled_run` (`ApplicationError type=ParamInvalid`, non-retryable, no run row) |
| S2-I2 R5 | one client mirror of value rules | ✅ `teachParamSetModel` uses `paramRules.checkParamValue`; `htmlInputType` only in `paramRules.ts` |
| S2-H 1 | map body inside the map node; param-set prefill from `param_set_proposal`; `proposed_effect` pre-select; `rule_gaps[]` | ✅ map node lists its body inside and counts as one step; proposal prefills only when the server has no list; `proposed_effect` = hint + "Dùng gợi ý" button (still the person's click, AD-S2L-6); `rule_gaps[]` listed verbatim. ❌ param editor not pre-filled from `param_proposals` (debt D-S2L-5) |
| S2-H 2 | Cowork map rendering | not Portal — T-10 Cowork owners (S2-K did not cover; debt D-S2L-6) |
| S2-H 3 / S2-K T-11 | lane notes: `run_summary.narrative_enabled=true` for the lane tenant; "wrong number ⇒ held" needs a model double; assert `door=cowork` rows | recorded for T-11 (no code) |
| S2-H 4 | golden counts top-level nodes (map body inside) | recorded for T-12 |
| S2-J Portal | "Mở trên Cowork" link exactly `rai-cowork://teach?id=<session_id>` | ✅ `deviceStepApi.coworkTeachLink` (id must match Cowork's `[A-Za-z0-9_-]{1,128}`, else no link) + header link on `/workflows/new/:id`; guides VN/EN |
| S2-J Portal | "Tôi đã đăng nhập" uses `POST /devices/jobs/{job_id}/retry` | ✅ already (S2-I2 `LoginWaitCard`) |
| S2-I2 D-3/D-4, S2-I1 D-4, S2-H D-*, S2-J D-*, S2-K D-* | debt | ledger (stage-2-done §5) |
| S2-L FE debt | cron chosen in the activation panel not durable before activation | ✅ fixed by S2-L: `formDraftPatch` writes `schedule` (cron) + `scheduleMode` when edited in auto mode |

## 2. Contracts (edited by S2-L; `make contracts-gen` + `make contracts-check` OK; `git add contracts`)
- `POST /runs` 422 = CodedError (typed params, description).
- NEW `GET /devices/test-replays` (`list_device_test_replays`, `DeviceTestReplayList {items}`), NEW
  `GET /devices/test-replays/{id}/screenshot` (`get_device_test_replay_screenshot`, `image/jpeg`).
- `TeachSessionPatch.form_draft`: shallow-merge semantics, `null` removes; whitelist + typed `timezone`, `paramSets`
  (map step id ⇒ WorkflowParamSetPut, ≤ 20), `notifyExtras` (≤ 50 emails).
- Not in the contract (code + FE types only, as before): preview `count`/`firings[]`, `/v2/setup/schedule/preview-dates`,
  `ActivateBody.timezone`, activation response `data.param_sets {step: wps_…}` / `data.notify_extras <int>`.
- Activation failure shapes: 422 `VALIDATION_ERROR` problem, `detail` names the part, `errors[]` per item, extensions `part`,
  `param_errors[]`; 403 `PERMISSION_DENIED` `part: "notifyExtras"` (adding anyone but yourself needs `workflow.edit`), nothing created.
- PATCH form_draft bad typed key ⇒ `422 {"detail":{"error":"VALIDATION_ERROR","fields":{<key>:"invalid"}}}`.

## 3. Files
Backend (new): `services/api/_schedule_preview.py` (105), `services/api/_teach_activation_extras.py` (259),
`services/runtime/run_param_check.py` (121); tests `services/tests/test_teach_rec_s2l_{replays,schedule,runstart,activation}.py`.
Backend (edited): `routes_device_test_replays.py` (176), `runtime/devices/replay_test.py` (282), `routes_workflows_schedule.py`
(664→579), `routes_v2_setup.py` (318), `routes_teams_activate.py` (343), `runtime/ai/activate_flow.py` (675, net 0),
`routes_runs.py` (396), `_run_start_service.py` (471), `runtime/workflow.py` (2218→2208), `routes_workflows.py` (532→505, loader
moved to `run_param_check.recording_steps_loader`), `routes_teams_drafts.py` (398), `routes_teach.py` (179),
`routes_notify_recipients.py` (196, extra-row write = one shared helper used by PUT and activation).
Portal: `components/teach/{teachFormDraft,teachFormReducer,useTeachFormDraft}.ts`, `TeachTestScreenshot.tsx`, edits to
`teachReducer/teachReducerHydrate/teachDeviceReducer/teachDeviceModel/teachDraftModel/teachRulesModel/teachParamSetModel/
teachActivationFollowUp/useTeachSession/useTeachEvents/useTeachDeviceSteps`, `TeachActivatePanel/TeachDeviceStepCard/
TeachDeviceTestPanel/TeachDeviceEffectField/TeachDraftPanel/TeachNotifyRecipients/TeachParamSetTable/TeachRulesPanel`,
`wizard/WizardFlow.tsx`, `wizard/schedule/SchedulePicker.tsx`, `recording/{paramRules.ts,ParamSchemaRow.tsx}`,
`runs/TypedRunField.tsx`, `lib/{api,teachApi,deviceTestReplayApi,teachParamSetApi,deviceStepApi}.ts`, `pages/TeachWorkflow.tsx`;
tests `teachFormDraft.test.ts`, `teachComposerHints.test.tsx`, `TeachWorkflow.activate.test.tsx` + edited existing teach tests.
Guides: `docs/guide/user-guide.html` + `agentops-user-guide.html` (screenshot on fail, 3 firings before activation, durable
lists/recipients/zone, map body inside, rule gaps, "Mở trên Cowork").

## 4. Tests (real numbers)
- PG 5434 `-n 0`, worker `teach_s2l`: `services/tests/test_teach_rec*.py` **358 passed, 0 failed**.
- Touched-module regression (99 test files grepped for every changed module/route): **1610 passed, 1 skipped, 3 failed** —
  all 3 pre-existing (stage-1-done §5.1 #3 `test_delete_sample_file…legacy_shape`, #5 `test_rc6…mode_b`, #7
  `test_v2_setup_recording_contracts…exact_envelopes`). A second invocation ran the WHOLE `services` suite by mistake (zsh
  word-split; common.md says area tests only) — its result is used as extra evidence: see §4.1.
- Sub-agent gates: s2l_a 8 new + 83 related passed; s2l_b 16 new + 252 + 36 passed; s2l_c 12 new + 469 passed; s2l_d 326 passed.
- Mutations (each reverted, each red): A 5/5 (list owner, screenshot owner, newest-per-step, no-store, minted key);
  B 5/5 (count, firings at own instant, explicit zone wins, invalid zone, zone passed); C 4/4 (iterate excluded, check at start,
  check at firing, loc rewrite); D 4/4 (merge, map rows, revert, permission precheck); FE 18/18; S2-L: cron persistence,
  Cowork link id rule.
- `scripts/ci/tests/test_contract_shapes.py`: 1 failed (`update_workflow not found` in `routes_workflows.py`) — pre-existing:
  `git show 2d04f15:services/api/routes_workflows.py` has no `update_workflow` (it lives in `_workflows_update.py`); not ours.
- Portal: `npm run check:fe` exit 0; `npm run test` **99 files / 817 passed, 0 failed** (baseline 96 / 786).
- `make contracts-check` OK. `ruff` clean on every changed `.py`. `lint-guardrails.sh --staged` (temporary index of services +
  contracts + guides): PASSED WITH WARNINGS (12, all `except Exception` on pre-existing lines); size budgets PASS.
  `secret-scan.sh --staged`: BLOCK=0 WARN=0 INFO=0 CLEAN. No `tax|hoadon|reconciliation` in new production files.

### 4.1 Whole `services` suite (accidental full run, PG 5434 `-n 0`, 33 min)
**14598 passed, 77 skipped, 36 failed.** Classification (lastfailed cache, then a clean detached worktree at `2d04f15`,
removed after):
- 7 already proven pre-existing in stage-1-done §5.1 (column_flow_gate, dataset_store_coverage, delete_sample_file, er2,
  rc6, spec_workflow cross-step, v2_setup_recording_contracts).
- 28 red on the clean `2d04f15` worktree with the same ids ⇒ pre-existing, not ours: `test_config_owner_split_4p` ×2,
  `test_deploy_render_helm` ×9, `test_diagnosis_goals_api` ×3, `test_doc_parser` pdf parity ×1, `test_intake_fetch_columns`
  ×6, `test_jwks_cache` ×2, `test_provision_ain_realm` ×2, `test_retrieval_eval` real-provider ×1,
  `test_session_remediation_revoke_pg` legacy-scope ×1, `test_time_utils_sot` ×1 (+ `scripts/ci/tests/test_contract_shapes`
  update_workflow, also red on baseline).
- 1 order-dependent: `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` — passes on the branch
  alone 3/3 (7 passed each) and on the baseline; it fails only inside the full-suite order. No changed module is on its path.
⇒ **the branch adds no net-new failure.** Ledger rows for the 28 newly-seen pre-existing reds + the flaky one: D-S2L-11/12.

## 5. Decisions (for spec §D-19)
- AD-S2L-1 form_draft PATCH is a SHALLOW MERGE (sent key replaces, `null` removes, absent kept): two surfaces (wizard, activation
  panel) write different keys of one draft; replace-semantics silently dropped the other surface's keys (INV-1).
- AD-S2L-2 Pre-activation values are persisted by the SERVER activation door from the durable draft (not by client PUTs after
  activation): a client crash between activation and PUT can no longer publish a map without its list. Values typed are checked
  by the ONE validator at activation (needs the definition); PATCH checks shape only (fail-loud 422 per key).
- AD-S2L-3 Any failure persisting the extras ⇒ workflow back to `draft` + session activation cleared + 422 naming the part
  (no published workflow without its list; a retry through the v2 facade does not see a stale "activated").
- AD-S2L-4 Extra recipients go to EVERY notify step; the first version pin still gates them as L3 (unchanged
  `workflow_versions.publish._assert_mcp_gate`); no notify step ⇒ count 0, not a failure.
- AD-S2L-5 Typed params are validated at run start for `runtime`/`relative` only (iterate = param set, fixed = constant);
  pending/legacy/unreadable schemas are skipped (the replay still fails closed); `schedule_now` resolves the firing zone on
  every firing.
- AD-S2L-6 `proposed_effect` is shown as a hint with "Dùng gợi ý" (not pre-ticked — a pre-ticked radio cannot be clicked to save,
  and nothing may write `skill_recordings.effect` without the person's click, TD-0931).
- AD-S2L-7 Screenshot streamed through the API (no presigned URL leaves the server); key accepted only when it equals the
  server-minted key for that replay+step.
- AD-S2L-8 Latest-replay list reuses the single-read shaping (`get` per row) — one shaping path, small N.
- AD-S2L-9 FE saves only keys the user edited that differ from the server; values go up as typed strings, rows without a label
  are dropped mid-typing (no 422 while typing); the activation flush includes unsaved composer proposals.

## 6. Debt (S2-L; consolidated with the others in stage-2-done §5)
| # | Sev | Area | Description | Fix |
|---|---|---|---|---|
| D-S2L-1 | P2 | api | a failed activation leaves an orphan `draft` workflow row and (auto mode) a registered Temporal schedule | activate inside one unit (persist extras before the schedule is registered) or delete the schedule on revert |
| D-S2L-2 | P3 | api | owner-bind failure path in `routes_teach` does not clear the session activation (extras path does) | reuse the extras-revert helper for the owner-bind failure |
| D-S2L-3 | P3 | api | `param_set.updated` audit payload built in two places (PUT route + activation) | one audit helper in `workflow_param_sets_store` |
| D-S2L-4 | P3 | ui | activation 403 (`notifyExtras` needs `workflow.edit`) shows the generic 403 copy, not the part | map `part` of a 403 problem in `formatApiError` |
| D-S2L-5 | P3 | ui | param editor not pre-filled from composer `param_proposals` (proposals carry no `bind`; editor has no card context) | pass `config_draft.param_proposals` into `RecordingEditor host="teach"` as unsaved rows |
| D-S2L-6 | P3 | cowork | Cowork draft view does not render a map node with its body inside (S2-H request 2) | T-10 follow-up |
| D-S2L-7 | P3 | ui | pre-activation preview sends no relative-date inputs (no workflow inputs yet) | pass the draft's relative params once the draft exposes them |
| D-S2L-8 | P3 | ui | `teachParamSetApi.put` / `notifyRecipientsApi.put|get` have no production caller after the server door took over (grep 2026-10-22); the workflow page has no recipients / param-set editor yet (after-activation edits = REST only) | either add the workflow-page editors (R-7/R-15 "sửa ở trang quy trình") or delete the clients |
| D-S2L-9 | P3 | test | `scripts/ci/tests/test_contract_shapes.py` expects `update_workflow` in `routes_workflows.py` (moved to `_workflows_update.py` before this branch) — red on 2d04f15 | point the test at `_workflows_update.py` |
| D-S2L-11 | P2 | test | 28 tests red on `2d04f15` not in the stage-1 list (config_owner_split_4p ×2, deploy_render_helm ×9, diagnosis_goals_api ×3, doc_parser ×1, intake_fetch_columns ×6, jwks_cache ×2, provision_ain_realm ×2, retrieval_eval ×1, session_remediation_revoke_pg ×1, time_utils_sot ×1) — "red before my change" | triage per file (most look like MCP-merge / env drift) |
| D-S2L-12 | P3 | test | `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` is order-dependent (fails only inside the full suite) | isolate the shared pool state in a fixture |
| D-S2L-10 | P3 | ops | size-baseline ceilings can ratchet down: `routes_workflows_schedule.py` 664→579, `workflow.py` 2218→2208, `routes_workflows.py` →505, cowork `lib.rs` 520→503 (S2-K) | orchestrator edits `scripts/.code-health-size-baseline.tsv` |

## 7. Versions
No new dependency (croniter, pydantic, FastAPI, React 19 / TanStack Query v5 as locked). Context7: n/a (no new library API).
