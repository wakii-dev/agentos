# teach-recorded-workflow-e2e — Stage 1 DONE (aggregate · S1-I integration)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)
Reads: `…-stage-1-S1{B,C,D,E,F,G}.md` (per-agent detail stays there; this file is the gate + the
cross-owner integration S1-I did after the six parallel agents).

## 1. Scope per task (code is the source of truth — every ✅ below has a test that was run)

| T | Core slice (this stage) | User-usable E2E |
|---|---|---|
| T-2 (R-5, R-3/R-4 core) — typed params, ONE validator, step-list editor API, noise hints, `run_result` card | ✅ `recording_params` facade + `recording_param_checks`; `GET/PUT /recordings/{id}/params` + `/steps` (now in OpenAPI); run form reads the typed schema (`routes_workflows._recording_steps_loader`, S1-I); chat form keeps `number` + resolves relative defaults (S1-I) | ❌ Portal/Cowork editors = Stage 2 (T-9/T-10) |
| T-3 (R-7, R-20 core) — map fan-out, param sets, profile key | ✅ compile fold, run-start expansion, `workflow_param_sets` store + routes, merge `parts_missing`; map items now reach the run stream `running/ok/failed/account_mismatch/awaiting_login` from `edge_dispatch` (S1-I); trial folds a map onto its body (S1-I) | ❌ composer emits no map yet (T-8); Portal param-set form (T-9); kind lane (T-11) |
| T-4 (R-6, R-10, R-13, R-20) — test replay, probes, login wait, profiles, trial evidence | ✅ `replay_test`/`session_probe`/`open_login` kinds + routes + ingest; trial route now passes `teach_session_id` (S1-I — without it every machine step read `device_evidence: missing`); account checks now built by the ONE material builder so a REAL run carries them too (S1-I) | ❌ Portal "Chạy thử bước này" + probe UI (T-9), real Chrome check of the profile hello (T-11) |
| T-5 (R-14 deterministic, R-15, R-18) — notify_send, recipients, run summary, FPT Chat metrics | ✅ notify compiles to `notify_send` (TD-0662 closed in code); idempotent send; recipients routes; `run_summaries` + `run_result` event/card; extras are an L3 external write in the version-pin gate (S1-I); the card rides on its `chat_turn` event (S1-I) | ❌ activation panel recipients (T-9), narrative (T-8), stub lane (T-11) |
| T-6 (R-1, R-16 core) — teach session events SSE, draft_version, door | ✅ `GET /teach/{id}/events`, gapless seq, 409 `draft_version_stale`, `mine=1`; run frames validated by ONE publisher, now also on the `Store.audit` path (S1-I); BFF stamps `X-AgentOS-Door: portal` (S1-I); v2 facade returns the current `draft_version` (S1-I) | ❌ Portal reducer + Cowork subscriber (T-9/T-10) |
| T-7 (R-6, R-8, R-13, R-20 machine) — gateway kinds, host profiles/test replay/probes, extension checks | ✅ gateway 91 · host 398 · extension 206 green; account check `op` (`equals`/`contains`) now honoured end-to-end (S1-I) | ❌ real-Chrome check of AD-S1G-1 (`bridge.hello` from an isolated profile) — Stage 3 |

No ❌ is a stub: every ❌ is a consumer that Stage 2/3 owns (spec §Tasks T-8…T-11).

## 2. What S1-I executed (every REQUEST / deviation of the six handoffs)

| Source | Item | Result (generic tier · red-when-removed test) |
|---|---|---|
| S1-B R1 | `GET/PUT /recordings/{id}/steps` in OpenAPI | ✅ `RecordingStepsView`, `RecordingStepListPut`, `RecordingStepListSaved`, `RecordingStepNoiseHint`; boundary test `test_teach_rec_steplist_api::test_the_step_list_routes_match_their_published_contract` (GET/PUT/422 validated against the YAML) |
| S1-B R2 | regenerate `chat-card.schema.json` | ✅ dumped from `chat_card_schema()` (no separate generator exists; the dump IS the generator), then `make contracts-gen`. The `if/then` S1-B used broke the Rust generator (typify panic) ⇒ see AD-S1I-2 |
| S1-B R3 | `chat_cards.py`: drop `number→integer`, coerce number/datetime, resolve relative defaults | ✅ moved field-value code to new `ai/chat_card_values.py` (budget: chat_cards was at 500) — `number` stays number (`float` alias kept), min/max float for number, `{relative,format}` default resolved by CODE to ISO, malformed ⇒ empty field. Test `test_chat_cards_schema::test_a_typed_recording_form_keeps_number_and_resolves_relative_defaults` |
| S1-B R4 | legacy keys `from_Date` vs contract pattern | ✅ DECIDED: widen to `^[A-Za-z][A-Za-z0-9_]{0,63}$` (validator + both contract copies) — AD-S1I-1. Tests: pattern parity + legacy GET→PUT round-trip within the closed `RecordingParamsView` |
| S1-B R5 | `routes_workflows._recording_steps_loader` returns the row | ✅ (ceiling 532 kept). Test `test_teach_rec_params_api::test_the_run_form_loader_reads_the_typed_schema` |
| S1-B R6 | replay_payload uses the typed validator | already done by S1-D (verified in `_resolve_params` / `_typed_params`) |
| S1-B R7 | merge with MCP `4e55923` | NOT here (orchestrator, before push) — open item §7 |
| S1-B R8 | recorder emits `dom_changed:false` | NOT built — deferred to debt (see §6 D-25); no evidence ⇒ no hint (safe degrade) |
| S1-B R9 / S1-C R3 / S1-D R4 / S1-F R5 / S1-G T-10 | Portal / composer / Cowork consumers | Stage 2 open items §7 |
| S1-C R1 + S1-F R2 | `edge_dispatch` publishes `map_item` through the validated publisher | ✅ `edge_dispatch_kinds.map_item_progress` (running at queue, ok, awaiting_login on first sighting, failed / account_mismatch on any non-retryable end); `map_step.publish_map_item` → `run_frames.publish_run_frame` (a bad shape raises, never swallowed). Child ids `x[i]` are S3-safe (`safe_filename` ⇒ `x_i`, distinct). Tests in `test_teach_rec_replay_dispatch.py` (4 new) |
| S1-F R2 (other emitters) | `awaiting_login` / `run_result` used `store.audit` → raw publish with `actor`+`run_id` extras (breaks the closed `RunAwaitingLoginEvent`) | ✅ generic: new `services/api/run_frames.py` (validator + `publish_run_event`); `Store.audit` routes the 3 contract kinds through it (only contract keys; `RunFrameInvalid` re-raised). `routes_streams` re-exports. Test: the awaiting_login frame equals the contract keys exactly |
| S1-C R4 | trial with an unexpanded map | ✅ new `ai/trial_map.fold_maps_onto_bodies`, applied in `_topological_order` and `run_real_trial` — the body runs once on its own evidence and BEFORE the map's consumers (was: consumer could run first on a sample frame). Tests in `test_teach_rec_trial.py` |
| S1-C R5 | S1-E notify reds | fixed by S1-E's own test edits (verified green) |
| S1-D R1 | `routes_teams_trial` → `teach_session_id=session_id` | ✅ (critical). AST test `test_teach_rec_trial::test_the_trial_route_hands_the_teach_session_to_a_mode_b_trial` |
| S1-E R1 | notify extras = L3 external write in the R-5 gate | ✅ `mcp_gate.db_notify_extra_levels` + `assert_mcp_gate(external_writes=)`; wired into `workflow_versions.publish._assert_mcp_gate` (publish AND the run-start snapshot pin). NOT in `activation_block_reason`: activation mints a NEW workflow id so no recipient row can exist yet (FK) — AD-S1I-4, open item §7. Test `test_teach_rec_notify::test_pinning_a_version_treats_extra_recipients_as_an_l3_write` (3 cases) |
| S1-E R2 | card on `chat_turn` | ✅ `teams_chat_store._chat_turn_event` carries the last `tool_calls[].card` as `TeachChatTurnPayload.card` (redacted with the content). Test `test_teach_rec_events::test_a_chat_card_rides_on_its_chat_turn_event` |
| S1-E R4 | env default for the Portal base URL | not built (optional; tenant key `integration.portal_url` exists) — debt D-17 |
| S1-F R1 | `test_replay.started/done` | already done (route emits `started`, ingest `done`) — verified |
| S1-F R3 | `X-AgentOS-Door` in contracts; 403 vs 404 | ✅ `components/parameters/AgentOSDoor` on PATCH `/teach/{id}` + `/teach/{id}/events`; GET/PATCH `/teach/{id}` now document `403` (other tenant / other owner) + `404` unknown — the code's behaviour (AD-S1I-5) |
| S1-F R4 | BFF stamps the door | ✅ `services/bff/src/proxy.ts`: cookie session ⇒ `portal` (overrides the client), native Bearer ⇒ the client's own header. 2 vitest |
| S1-F R6 | v2 facade `draft_version` one behind | ✅ `routes_v2_setup.v2_patch_draft` returns the second write's version; `test_v2_v1_draft_isolation` updated + asserts it |
| S1-G §4.1 | screenshot JPEG | ✅ server mints `failed-step.jpg`, signs `image/jpeg`; host test fixtures follow |
| S1-G §4.2 / 4.3 | check before the bound step; whitespace+NFC compare | ✅ host behaviour adopted (AD-S1I-3); server docs aligned (`replay_payload.account_checks`) |
| S1-G §7 | `account_checks` on `replay_web` inside a map | ✅ built by `replay_payload.replay_web_material` (ONE builder for test replay and real run); `replay_test` no longer builds its own |
| (found by S1-I) | `RecordingParamCheck.op` was dropped: server sent no `op`, host hard-coded `equals`, extension refused `contains` | ✅ `op` travels server → host (`extension_body`, unknown op refused) → extension (`accountMatches`, `readChecks` accepts `contains`). Tests: pytest + cargo + vitest |
| S1-E (confirm) | `ai/activity_graph.py` `notify→notify_send` + `activities/__init__` import | ✅ correct: the canonical registry for activity-backed kinds; the API-side import is needed because the trial runner calls `activities.get()` in the API process |

Mutation check (S1-I, 15 mutations, each reverted after): every fix above turned its named test red. The map-item publisher test (`test_a_map_item_goes_through_the_one_validated_publisher`) was added afterwards and not mutation-run.

## 3. Files changed by S1-I

- Contracts: `contracts/openapi/agentos-core.yaml` (steps routes + 4 schemas, `AgentOSDoor`, `/teach/{id}` 403 docs, key pattern), `contracts/schemas/recording-param-schema.schema.json` (key pattern), `contracts/schemas/chat-card.schema.json` (dump), `contracts/generated/{ts,python,rust}/*` (`make contracts-gen`; Rust names stable — only additions `ChatCardNarrativeStatus`, `ChatCardNumbers*`, `ChatCardArtifactsItem`).
- Runtime: `recording_param_checks.py`, `ai/chat_card_schema.py`, `ai/chat_cards.py`, **new** `ai/chat_card_values.py`, **new** `ai/trial_map.py`, `ai/trial_runner.py` (500 = budget), `map_step.py` (500 = budget), `activities/edge_dispatch.py`, `activities/edge_dispatch_kinds.py`, `devices/replay_payload.py`, `devices/replay_test.py`, `tools/mcp_gate.py`, `workflow_versions/publish.py`, `workflow_versions/store.py`, `store.py` (954 ≤ ceiling 956).
- API: **new** `services/api/run_frames.py`, `routes_streams.py`, `routes_workflows.py` (532 = ceiling), `routes_teams_trial.py`, `routes_v2_setup.py`, `teams_chat_store.py`.
- BFF: `services/bff/src/proxy.ts`, `test/proxy.test.ts`.
- Host: `apps/cowork/src-tauri/src/job_kinds.rs`, `job_kinds_tests.rs`, `test_replay_tests.rs` (+ `cargo fmt`).
- Extension: `apps/cowork-extension/src/host-input.ts`, `src/account-check.ts`, `tests/teach-replay.test.ts`.
- Tests: `test_teach_rec_{params,params_api,replay,replay_dispatch,trial,notify,events,steplist_api}.py`, `test_chat_cards_schema.py`, `test_v2_v1_draft_isolation.py`.

## 4. Contracts / shapes for Stage 2 consumers (Portal T-9, Cowork T-10, composer T-8)

- **Routes** (all in `agentos-core.yaml`): `GET/PUT /recordings/{id}/params`, `GET/PUT /recordings/{id}/steps` (save keeps ORIGINAL `seq`; 422 `CodedError` `recording_invalid`), `GET/PUT /workflows/{wf}/param-sets/{step}`, `POST/GET /devices/test-replays[/{id}]`, probes (S1-D), `GET/PUT /workflows/{wf}/notify-recipients`, `GET /runs/{id}/summary`, `GET /teach?mine=1`, `GET/PATCH /teach/{id}` (`draft_version`, `last_event_seq`, 409 `draft_version_stale`, **403** non-owner / **404** unknown), `GET /teach/{id}/events` (404 non-owner).
- **Teach events** (`/teach/{id}/events`, `Last-Event-ID` = `last_event_seq`): `chat_turn {turn_id, role, content, phase, card?}` (card now present for a `run_result` row), `draft_patch {draft_version, changed}`, `recording.saved {recording_id, version, step_key}`, `test_replay.started|done {test_replay_id, step_key, verdict}`. Reducer de-dups chat by `turn_id`+`role`; reload `GET /teach/{id}` on the others / on 409.
- **Run stream** (`/runs/{id}/events`): `map_item {step_id, index, total, status, child_step_id?, row_label?}` (`pending` at run start, then `running` → `ok|failed|account_mismatch|awaiting_login`), `awaiting_login {step_id, origin, profile_mode, job_id?, row_label?, profile_key?}`, `run_result {run_id, narrative_status}` — every one validated by `services/api/run_frames.py`.
- **Door header**: Cowork MUST send `X-AgentOS-Door: cowork` on `/teach/*` (the BFF stamps `portal` for cookie sessions).
- **Chat cards**: 10 kinds; `run_result {card, run_id, numbers{counts, rules?}, narrative (non-null only when narrative_status=verified), narrative_status, artifacts[{name, object_key}]}`; form field types include `number`, `datetime`.
- **Composer DSL for a map** (T-8): see S1-C handoff "DSL shape"; consumer input named like the body output.
- **Account check** in a recording schema: `check: {step_seq, op: equals|contains}` on the badge/`read_text` step BEFORE the download (host checks before the step acts).

## 5. Tests (real numbers, PG 5434, `-n 0`, chunked)

- Combined regression: 285 test files (every file any Stage-1 agent touched, every test importing a module changed vs `5f65119`, plus area globs: mcp/sse/teams/teach/device/edge/trial/notify/worker/v2/contracts/guard_surfaces/skill_types_registry) → **4188 passed, 16 skipped, 10 failed**. Of the 10: 2 were regressions found here and fixed (`test_teach_device_steps::test_activation_publishes_the_recordings_the_contract_gate_bound` — my first activation-gate wiring opened a DB read for a fresh workflow id; `test_teach_rec_params::test_unverified_narrative_never_rides_a_run_result_card` — the published-schema rule, AD-S1I-2), 8 pre-existing (§5.1). Re-run of the affected chunks after the fixes: 589 passed, 2 failed (both pre-existing). Final Stage-1 + touched suites: **388 passed, 0 failed**.
- `cargo test`: gateway **91 passed** (fmt + clippy `-D warnings` clean); host **398 passed, 1 ignored** (`golden2_host_e2e`, needs kind), fmt + clippy clean.
- Extension `npm test` **206 passed**, typecheck + lint clean. BFF `npm run check` **205 passed**. Cowork app (consumes generated TS) typecheck clean + **130 passed**. ui-v2 `tsc --noEmit` clean.
- `make contracts-gen` OK (3 languages); `make contracts-check` OK (run against a temporary index so the shared index is untouched — the script diffs against the index).
- `ruff` on every changed `.py`: clean except the pre-existing F401 `spec_workflow.py:889` (also red on `5f65119`). `scripts/lint-guardrails.sh --staged` (temporary index of all 146 changed files): PASSED WITH WARNINGS — size budgets all PASS, 14 `except Exception` warnings all on pre-existing lines. `scripts/secret-scan.sh --staged`: BLOCK=0 WARN=0 INFO=0 CLEAN.

### 5.1 Pre-existing reds (proved in a clean detached worktree at `5f65119`, same assertion text, worktree removed)

1. `test_column_flow_gate::TestNoFalseBlockOnShippedFlows::test_shipped_templates_and_packs_carry_no_column_ops` (hr-leave-request pack carries MCP fetch ops)
2. `test_dataset_store_coverage::test_recording_fetch_receipt_reports_parameters_actually_sent_to_replay` (date_from `2026-09-02` vs `-01`)
3. `test_delete_sample_file::TestDeleteSampleFileLegacyShape::test_legacy_shape_clears_on_delete`
4. `test_er2_operation_provenance::test_concat_join_and_reconcile_union_all_contributing_sources` (IndexError)
5. `test_rc6_recording_bind_trial::TestRC6TrialReplaysTaughtRecording::test_mode_b_trial_replays_taught_recording` (`not_ready`)
6. `test_spec_workflow::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` (`_fetch_receipt` key)
7. `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes` (`SimpleNamespace.strip`)
8. `test_sse_streams::test_run_events_envelope_shape` — order-dependent: passes alone, fails when the whole file runs, identically on `5f65119`.

## 6. Decisions (for spec §D-19 "Autonomous Decisions")

- **AD-S1I-1** Parameter keys: `^[A-Za-z][A-Za-z0-9_]{0,63}$` (validator + JSON Schema + OpenAPI, parity test). Upper case is accepted only so legacy placeholder keys (`from_Date`) stay readable AND editable — otherwise GET broke the closed `RecordingParamsView` and an untouched GET→PUT was refused. New keys are still proposed snake_case.
- **AD-S1I-2** `run_result` "narrative only when verified" is enforced by `validate_card` (every card leaves through it) and DESCRIBED (field description) in the published schema. JSON Schema `if/then` crashes typify; splitting `run_result` into two exclusive `oneOf` branches works but renames every generated Rust ChatCard type (`ChatCardPhase` → `ChatCardVariant6Phase`, host stops compiling). S1-B's test now pins: producer refuses, published schema has no `if`, documents the rule, accepts a verified card.
- **AD-S1I-3** Account check: the host's behaviour is the contract — read the bound step's element BEFORE it acts, compare after trim + whitespace collapse + NFC (case counts), `op` = `equals|contains` from the schema; built once in `replay_payload.account_checks` for test replays AND real runs. Failure screenshot = `failed-step.jpg`, `image/jpeg`.
- **AD-S1I-4** Notify extras as L3: enforced where a definition becomes a pinned runnable version (`workflow_versions.publish._assert_mcp_gate`: publish + run-start snapshot) and at send time (`notify_send.extras_approved`). Not in `activation_block_reason`: activation mints a new workflow id, no recipient row can exist yet.
- **AD-S1I-5** `GET/PATCH /teach/{id}` keep **403** for another tenant's / another owner's session (pinned by `test_tenant_isolation.py` ×6 + `test_routes_teams_drafts.py`); OpenAPI now says so; the new events route stays 404. Ledger item to converge (D-23).
- **AD-S1I-6** Run frames: ONE validated publisher `services/api/run_frames.py` (light, no FastAPI — the worker imports it); `Store.audit` routes `map_item|awaiting_login|run_result` through it with contract keys only (audit row keeps the full payload). An emitter bug raises `RunFrameInvalid` (fail-loud); a bus failure stays best-effort.
- **AD-S1I-7** Trial of a map: fold the map onto its body (graph view only); the body runs once on its own evidence; production expansion untouched.
- **AD-S1I-8** Door header: BFF stamps `portal` only for cookie sessions (only the Portal holds one) and forwards a native client's own header.

## 7. Open items for Stage 2 / orchestrator

1. **Orchestrator, before push:** merge MCP `4e55923` (not an ancestor of this branch). Then (S1-B R7) `recording_lifecycle.save_step_list` must also write `skill_recordings.effect = step_recordings.derive_effect(steps)`; expected conflicts only in `routes_recording_versions.recording_update` / `recording_lifecycle.copy_on_write`. Re-run `test_mcp_gate.py`, `test_teach_rec_steplist*.py`, `test_teach_rec_notify.py` after the merge (the gate gained `external_writes`).
2. **T-9 activation panel / activate route:** notify extras collected BEFORE activation are not seen by the activation gate (new workflow id). Either PUT recipients after activation (then the first version pin gates them) or extend the activate request to carry them and pass `external_writes` to `assert_mcp_gate` — owner decision; today a run with ungated extras fails at the pin (`approval_required`) or, for an already-pinned version, drops the extras at send time (audited).
3. **T-9 Portal:** step editor saves through `PUT /recordings/{id}/steps` (keeps `seq`); param form for `number`/`datetime`/relative; param-set table; test-replay button + diff + `device_evidence` badge; recipients; run-result card; teach-events reducer (INV-1: events are reducer actions); door header via BFF (done).
4. **T-10 Cowork:** send `X-AgentOS-Door: cowork`; subscribe `/teach/{id}/events`; render `run_result` (generated `ChatCardNumbers*` types now exist); "Xoá hồ sơ" needs a new IPC (S1-G).
5. **T-8 composer:** emit the map DSL (S1-C); propose `LAST_MONTH_START/END` defaults; `run_summary.attach_narrative` for the verified narrative.
6. **T-11 lane:** FPT Chat stub (`AGENTOS_FPTCHAT_BASE_URL`), real-Chrome check of the isolated-profile `bridge.hello` (AD-S1G-1), `mcp_onboarding` golden expects `notify_0: succeeded`.

## 8. Consolidated DEBT (orchestrator writes the ledger rows, ids from TD-0900)

| # | Sev | Area | Source | Description | Proposed fix |
|---|---|---|---|---|---|
| D-1 | P3 | runtime | S1-B | `recording_lifecycle.next_provisional_version` duplicates `routes_device_recordings._next_provisional_version` | fold the route onto the lifecycle helper when touched |
| D-2 | P3 | runtime | S1-B | `recording_param_checks` imports private `relative_date._ALLOWED_FORMATS` | export a public name |
| D-3 | P3 | api | S1-B | two concurrent step-list saves from one parent create sibling versions | optimistic `base_version` check if the Portal shows it matters |
| D-4 | P3 | api | S1-B | legacy `/setup/teach/{sid}/recordings/{rid}/params` POST overwrites a typed v2 schema with a v1 list | retire once the wizard uses `/recordings/{id}/params` |
| D-5 | P3 | runtime | S1-C | `map_step.py` and `trial_runner.py` sit exactly at the 500-LOC budget | split publish/metric (map_step) / a trial helper when next touched |
| D-6 | P3 | runtime | S1-C | `contract_validate` does not re-check the folded body skill inside `map.body` | validate body ops at activate |
| D-7 | P3 | api | S1-C | concurrent first PUT on a map with no list can hit `uq_workflow_param_sets_active_step` → 500 | map to 409 (+ contract) |
| D-8 | P2 | runtime/host | S1-C, S1-G | machine-side profile deletion for removed rows / deleted workflows not triggered (`ProfileStore::delete` unused) | server signal or Cowork "Xoá hồ sơ" IPC |
| D-9 | P2 | worker | S1-D | stale-run reaper (4 h from `started_at`) can fail a run inside its 4 h login wait / overnight wait | skip runs with a live machine job / `awaiting_login` |
| D-10 | P3 | config | S1-D | `devices.session_probe_lead_minutes` / `devices.login_wait_minutes` have no admin UI | admin settings panel (memory: admin UI for config) |
| D-11 | P3 | notify | S1-D | no user ↔ e-mail directory; manual probes without an owner row notify inbox only | directory lookup |
| D-12 | P3 | db | S1-D | `edge_test_replays.param_schema_hash` default `''` only for S0-B raw-insert tests | drop the default, fix the tests |
| D-13 | P3 | contracts | S1-D | no `$defs` for the `replay_test`/`session_probe`/`open_login` payloads in `edge-job.schema.json`; no `GET /devices/probes/{id}` | add when a consumer needs them |
| D-14 | P3 | db | S1-E | `chk_notify_sends_status` inline | fold into `_status_vocab.VOCAB` |
| D-15 | P3 | api | S1-E | `GET /notify-recipients` writes the owner claim row (side effect on read) | move to activation (T-9) |
| D-16 | P3 | worker | S1-E | `config_tunables._tenant_config_value` imports `services.api.app` on the worker path | lighter tenant-config reader |
| D-17 | P3 | config | S1-E | Portal base URL only via tenant key `integration.portal_url`; no env default | `AGENTOS_PORTAL_BASE_URL` in `config_integrations.py` as default |
| D-18 | P2 | runtime | S1-E | per-rule impact counted per step, not per op | interpreter records op-level row counts |
| D-19 | P2 | ops | S1-F | teach-events retention purge has no scheduler | k8s CronJob / Temporal schedule |
| D-20 | P3 | api | S1-F | door bound only on drafts + chat routers ⇒ directive/spec/recording-binding events `door=null` | bind `bind_teach_door` on those routers |
| D-21 | P3 | api | S1-F | `routes_teams_chat.py` exactly at 400 LOC | split when touched |
| D-22 | P2 | host | S1-G | Windows: no isolated profiles / `open_login` (`chrome_launch_unsupported`) | bridge on Windows (DE O-7) |
| D-23 | P2 | api | S1-F, S1-I | `/teach/{id}` answers 403 for a non-owner (id-existence oracle) while the events route answers 404 | converge on 404 + update the 8 pinned assertions |
| D-24 | P3 | host | S1-G | lower size baselines: `jobs.rs` 787→784, `runtime.rs` 692→643 (ratchet); `bridge.rs`/`enforcer.rs`/`sw.ts`/`lib.rs` at their limits | update `.code-health-size-baseline.tsv` |
| D-25 | P3 | extension | S1-B, S1-I | recorder never emits `dom_changed:false`, so the `click_no_effect` hint never fires | deferred mutation check after a click in `RECORDER_SOURCE` |
| D-26 | P3 | host | S1-G | macOS parent cmdline read depends on `ps` output; real-Chrome check pending | verify in T-11 |
| D-27 | P2 | contracts | S1-I | the "narrative only when verified" rule cannot be encoded in the published chat-card schema (typify) — clients rely on the producer | revisit when typify supports `if/then` or ChatCard variants get titles |
| D-28 | P3 | runtime | S1-I | `edge_dispatch` publishes no `map_item` for a child refused BEFORE queuing (`profile_missing`, capability) — the item stays `pending` in the UI while the run fails | wrap the pre-queue refusals too |
| D-29 | P3 | runtime | S1-I | an `awaiting_login` audit with an empty `origin` now raises `RunFrameInvalid` (closed contract) after the run is parked | guarantee `origin` in `on_awaiting_login` or degrade |
| D-30 | P2 | test | S1-B…S1-I | 8 pre-existing reds §5.1 | fix in a test-health batch |
| D-31 | P3 | runtime | S1-C | pre-existing F401 `spec_workflow.py:889` (`_BUILD_HARD_CONTRACT_CODES`) | remove the import |

## 9. Versions

No new dependency. Python: jsonschema 4.26.0, PyYAML (tests), prometheus_client 0.26.0, temporalio 1.30.0 (unchanged). Rust: unchanged lockfiles (typify 0.8.0 is the contract generator — the `if/then` limitation is in it). TS: vitest 4.1.11 (BFF), unchanged. Context7: n/a (no new library API).

## 10. MCP merge (4e55923)

`git merge feat/v3-mcp-enablement` (4e55923 — R-13 read/write classification, earliest commit
point, standing perms) onto a27ff86. Resolved by M1 (teach_m1); merge left staged, **not committed**.

**Conflicts and resolution**

| File | Resolution |
|---|---|
| `services/runtime/activities/edge_dispatch.py` | Kept our split (`resolve_run`, `assert_capability_reachable`, `job_payload`, `job_profile`, `_replay_material` live in `edge_dispatch_kinds` / helper). MCP's logic ported into `_replay_material`: `effect = material.pop("effect")`; `effect == recording_effect.EFFECT_WRITE` ⇒ level ≥ `CONFIRMABLE_LEVEL` + `confirm_block` (was `expects_result`). MCP's `caps_module` / `session_runner_gate` imports dropped (they live in `edge_dispatch_kinds` on our side). 315 LOC. Only `replay_web` reaches `_replay_material`; `replay_test` is a RUNLESS kind refused by `edge_dispatch` and is queued by `devices.replay_test` — it never takes the confirm path. |
| `apps/cowork-extension/src/sw.ts` | both imports: `runProbe` (ours) + `classifyRecording` (MCP). |
| `contracts/generated/**` | sources auto-merged; regenerated with `make contracts-gen`; `make contracts-check` OK. |
| `docs/project/tracker.md` / `.html` | both log rows kept (ours above MCP's, same date); header identical on both sides; html regenerated. |
| `docs/techdebt/TECHDEBT.md` | MCP TD-0689…0694 then ours TD-0900…0930, no duplicates (the older TD-0328 disorder exists on both parents). |

**Semantic follow-ups made (auto-merged areas)**

1. `devices/replay_test.create` — `replay_web_material` now returns `effect`; it is popped (the
   edge-job payload is closed). **Decision:** a test replay stops before `commit_point` when the
   recording's `effect` column is `write` or NULL (MCP fail-closed, the same rule a production
   `replay_web` confirms on) instead of S1-D's own guess (`submits` / `read_text`). Consequence:
   an unclassified download recording with filter fields stops before its download click — the
   teacher must classify it "Chỉ đọc" first (MCP `TeachDeviceEffectField`) to get a full test
   replay. `_is_write` removed.
2. `recording_lifecycle.save_step_list` writes `skill_recordings.effect = prepared["effect"]`
   (`step_recordings.derive_effect(steps)`); never inherits the parent's (NULL ⇒ write, as MCP
   `copy_on_write`). The R-13 fingerprint (`write_approvals.workflow_fingerprint`) already hashes
   `effect`, so a read/write change via a step-list save invalidates standing approvals (R-4).
3. New `step_recordings.recording_effect_of(stored, steps)` — the stored column wins when set,
   else `derive_effect`; used by `GET /recordings/{id}/steps` and by `prepare_step_list(old_effect=)`
   (a recording the recorder/Teach form classified `read` has no commit point to protect).
   `step_recordings.EFFECTS` is now the `recording_effect.EFFECTS` import (one vocabulary).
4. Commit point: `write_approvals.commit_point` is a re-export of MCP's
   `write_commit_point.commit_point` — S1-B / `replay_test` already go through it; one canonical path.
5. Test fixtures: `_teach_rec_device_support.seed_recording(effect="read")` default (mirrors MCP
   `_de_support.seed_recording`); form recordings in `test_teach_rec_replay` /
   `test_teach_rec_steplist_api` seed `effect=None`.

**New tests (red when the fix is removed — verified by reverting each fix)**
`test_teach_rec_steplist_api.py::test_a_save_stores_the_steps_class_as_the_recording_effect` (×3:
write / read / NULL), `::test_the_stored_effect_wins_over_the_steps_own_marks`,
`test_teach_rec_replay.py::test_an_unclassified_recording_is_a_write_and_stops_at_its_commit_point`
(+ `effect`/`confirm` absent from a test-replay payload).

**Gates (PG 5434, `-n 0`, 4 chunks)** — 38 files (`test_teach_rec*`, `test_teach_recorded_migrations`,
`test_mcp_gate`, `test_device_write_approvals*`, all tests touched by 4e55923, `test_de_*`,
`test_edge*`, `test_spec_workflow`, `test_step_vocab`, `test_device_action_step`):
**672 passed, 1 failed** — the failure is the known pre-existing
`test_spec_workflow::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` (§5.1 item 6).
cargo: edge-gateway 91 passed, cowork src-tauri 402 passed. npm: cowork-extension 221 passed +
typecheck OK; cowork 131 passed + typecheck OK; ui-v2 tsc OK + vitest `src/components/teach src/lib`
270 passed. `make contracts-check` OK. ruff on changed .py clean. `lint-guardrails.sh --staged`
ALL CLEAN. `secret-scan.sh --staged` CLEAN.

**Debt (orchestrator: ledger)**
- P2 ux/teach: under MCP fail-closed, a recorder-classified `write` download-with-filters recording
  pauses for confirmation on every map row and its test replay stops before the download until the
  teacher flips it to "Chỉ đọc". Stage 2 Portal (T-9) must surface "Loại thao tác" before "Chạy thử".
- P3 api/teach: a step-list save of a `read` recording whose steps carry no per-step `effect`
  re-classifies it NULL (write) — consistent with MCP `recording_update`, but the step editor should
  pre-fill per-step `effect` from the stored class (or the contract should carry a recording-level
  `effect`) so deleting a noise step does not silently tighten it.
