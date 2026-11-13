# teach-recorded-workflow-e2e — Stage 2 DONE (aggregate · S2-L integration)

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` (uncommitted; `contracts/**` staged for the gen gate)
Reads: `…-stage-2-S2H.md` (T-8), `…-S2I1.md` + `…-S2I2.md` (T-9), `…-S2J.md` (T-10 webview), `…-S2K.md` (T-10 host),
`…-S2L.md` (integration of every non-Cowork request). Per-agent detail stays there; this file is the gate + the ledger feed.

## 1. Scope per task (code is the source of truth — every ✅ has a test that was run; real E2E on kind = T-11)

| T | Deliverables | Code + unit/integration tests | Usable E2E |
|---|---|---|---|
| T-8 (R-2, R-9, R-14; TD-0931/0932) — composer | map DSL from `iterate` (body inside map, merge consumer, param-set + typed-param proposals), per-source prep ops via `op_to_skill`, notify `{channel: fptchat, recipients:[owner]}`, `proposed_effect` read/write, chat tool `check_rule` (dry run on the sample, ask ≤ 3, `rule_gaps[]`), verified run narrative (redact + guard in/out fail-closed, number verifier, default OFF per tenant), TD-0932 `_keep_stored_effect` | ✅ (S2-H: 38 new, 15/15 mutations, 1759 regression) | ❌ T-11 lane |
| T-9 (R-1, R-3–R-7, R-10, R-12, R-14–R-16) — Portal | live teach events → reducer (INV-1), ONE recording editor two hosts, typed params + expectations, typed run form, test replay + diff + **screenshot** + latest-per-step list, param-set table (**durable before activation**, composer proposal prefill), recipients (**durable**, server-persisted at activation), activation gate on device evidence, schedule picker (**3 firings, also before activation**, zone stored), run-result card, live run view (map i/N, login box, summary), map body inside the map node, rule gaps, "Mở trên Cowork" link, guides VN/EN | ✅ (S2-I1 + S2-I2 + S2-L; vitest 99 files / 817) | ❌ T-11 Playwright |
| T-10 (R-1, R-6, R-8, R-16) — Cowork | webview: open by id / deep link / "Phiên dạy của tôi", live events, read-only step list + "Chạy thử", run live + per-row login box + "Xoá hồ sơ"; host: 10 IPC commands + `teach` deep link + door header | ✅ (S2-J 174 + S2-K: vitest 177, cargo lib 383 / ipc_surface 19 / native_bridge 8) | ⚠ not driven on a real desktop build (T-11) |
| Integration (S2-L) — core asked by Stage-2 consumers | run-start typed-param validation (POST /runs + scheduled firing), schedule preview `count`/`firings[]` + workflow-less preview, activation timezone, test-replay list + screenshot routes, form_draft merge + durable `paramSets`/`notifyExtras`/`timezone` persisted by the ONE activation door (map without rows refused, revert on failure, permission precheck) | ✅ (53 new backend tests in `test_teach_rec_s2l_*.py`, all mutations red: A 5, B 5, C 4, D 4, FE 18) | ❌ T-11 |

S2K: see `-stage-2-S2K.md` (host side of T-10; closes S2-J requests 1–11).

## 2. Contracts changed in Stage 2 (all in `contracts/openapi/agentos-core.yaml`, regenerated, `make contracts-check` OK)
`POST /runs` 422 = CodedError (typed params) · NEW `GET /devices/test-replays?teach_session_id=` (`DeviceTestReplayList`) ·
NEW `GET /devices/test-replays/{id}/screenshot` (`image/jpeg`) · `TeachSessionPatch.form_draft` = shallow merge, whitelist +
`timezone` / `paramSets` / `notifyExtras` typed. Non-contract (code + FE types): preview `count`/`firings[]`,
`POST /v2/setup/schedule/preview-dates`, `ActivateBody.timezone`, activation `data.param_sets` / `data.notify_extras`.
Composer shapes (S2-H §Contracts): map node `{type:"map", data:{body,…}}`, body card `config_draft.{param_set_proposal,
param_proposals, proposed_effect}`, notify `config_draft`, `check_rule` tool I/O, `rule_clarify` / `rule_gaps` session keys.

## 3. Tests (real numbers, this stage)
- Backend PG 5434 `-n 0`: `test_teach_rec*.py` **358 passed, 0 failed**; touched-module regression (99 files) **1610 passed,
  1 skipped, 3 failed (pre-existing §5.1 of stage 1)**; S2-H regression **1759 passed, 8 skipped, 0 failed**.
- Whole `services` suite (one accidental full run): 14598 passed, 77 skipped, 36 failed — 35 red on the clean `2d04f15`
  worktree (or already in stage-1 §5.1), 1 order-dependent flake (`test_llm_concurrency…pool_full_before_first_event`, green
  alone 3/3) ⇒ **no net-new failure** (S2-L §4.1).
- Portal: `npm run check:fe` exit 0; `npm run test` **99 files / 817 passed** (Stage-1 baseline 77 / 689).
- Cowork: vitest **20 files / 177 passed**, `npm run build` clean; `cargo test` lib 383 · ipc_surface 19 · native_bridge 8,
  clippy `-D warnings` + fmt clean.
- `ruff` clean on changed `.py`; `lint-guardrails.sh --staged` PASSED WITH WARNINGS (pre-existing `except` lines only);
  `secret-scan.sh` CLEAN on every agent's paths and on the S2-L temporary index.

## 4. Decisions for spec §D-19 "Autonomous Decisions"
- S2-H: AD-S2H-1 map signal = `iterate` (legacy `recording_group` kept for the `device_recon` lane) · AD-S2H-2 per-source rules =
  `detailed_operations[].applies_to` · AD-S2H-3 list + typed params are proposals on the body card, not DSL · AD-S2H-4
  `check_rule` read-only, apply via `apply_requirement_change` · AD-S2H-5 3 ask-backs per (skill, sentence) · AD-S2H-6 narrative
  default OFF per tenant · AD-S2H-7 new guard surface `run_summary` fail-closed · AD-S2H-8 TD-0932 keep stored class.
- S2-I1: AD-S2I1-1 events from `last_event_seq` (superseded by S2-L: latest replay comes from the list route) · AD-S2I1-2 new
  evidence marks the trial stale · AD-S2I1-3/4 superseded by AD-S2L-2 (server persists at activation) · AD-S2I1-5 `form.schedule`
  (cron + tz) is the activation value · AD-S2I1-6 test sample of a loop step = row 1.
- S2-I2: AD-S2I2-1 Studio keeps its save path, teach host keeps seq · AD-S2I2-2 params locked while steps unsaved · AD-S2I2-3 param
  type proposed from the value's shape, never the name · AD-S2I2-4 empty relative field omitted (server resolves) · AD-S2I2-5
  preview server-only · AD-S2I2-6 open-login via matching probe · AD-S2I2-7 live stream only while non-terminal.
- S2-J: AD-S2J-1 host command contract module · AD-S2J-2 own pure reducer in Cowork · AD-S2J-3 "Chạy thử" without sample/row ·
  AD-S2J-4 login box closes on server events only · AD-S2J-5 "Lượt chạy" tab only while watching · AD-S2J-6 (superseded by S2-K
  "Xoá hồ sơ").
- S2-K: AD-S2K-1 `ipc_teach_live.rs` · AD-S2K-2 door header also on session-bound writes · AD-S2K-3 refuse deleting a profile in
  use · AD-S2K-4 "Xoá hồ sơ" only on a waiting row.
- S2-L: AD-S2L-1 form_draft shallow merge · AD-S2L-2 server door persists pre-activation values · AD-S2L-3 revert + clear session
  activation on failure · AD-S2L-4 extras to every notify step, L3 gate at first pin · AD-S2L-5 run-start check runtime/relative
  only, skip pending/legacy · AD-S2L-6 `proposed_effect` as a hint button · AD-S2L-7 screenshot streamed, server-minted key only ·
  AD-S2L-8 list reuses single-read shaping · AD-S2L-9 FE saves only edited keys, typed strings, labelled rows.

## 5. Consolidated DEBT (orchestrator writes the ledger rows, ids from TD-0900; rows CLOSED inside Stage 2 are listed last)

| Src id | Sev | Area | Source | Description | Fix |
|---|---|---|---|---|---|
| D-S2H-1 | P2 | ai/teach | S2-H | `recording_group` (N copied device steps) still composes alongside `iterate` (map) | migrate `device_recon` lane fixture to `iterate` + param-set PUT, fold `recording_group` onto the map |
| D-S2H-2 | P2 | ai/teach | S2-H | `apply_requirement_change` does not verify the op was `check_rule`-ready | bind apply to a stored `rule_key` + re-check at apply |
| D-S2H-3 | P3 | ai/teach | S2-H | ask-back counter keys on sentence text (paraphrase restarts) | key on (skill, rule slot) |
| D-S2H-4 | P3 | config | S2-H | `run_summary.narrative_enabled` has no admin UI | admin settings panel |
| D-S2H-5 | P3 | ai | S2-H | `teach_rule_tool` reuses private api helpers `_slot_frames_and_index` / `_slot_map` | promote a public sample-rows reader |
| D-S2H-6 | P3 | ai | S2-H | `chat_worker_tools.py` 497/500 LOC | split mutating executors out |
| D-4 (S2-I1) | P3 | ui | S2-I1 | `lib/teachApi.ts` 451 LOC (budget 500) | split types into `teachTypes.ts` |
| D-1 (S2-I2) | P3 | ui | S2-I2 | Studio host still saves via `/skills/{id}/recordings/{rid}` (renumbering) — two save routes for one table | move Studio onto `/recordings/{id}/steps` |
| D-2 (S2-I2) | P3 | ui | S2-I2 | `paramRules.ts` mirrors server constants by hand | generate from `recording-param-schema.schema.json` or a constants route |
| D-3 (S2-I2) | P3 | ops | S2-I2 | overlap SKIP is Temporal's default — no notice when a firing is skipped (D-10 "có báo") | emit a notice on skipped firings |
| D-4 (S2-I2) | P3 | ui | S2-I2 | finished runs show no map progress | read map item state from a run-steps route |
| D-S2J-2 | P3 | cowork | S2-J | "Chạy thử" has no "Thử với dòng" picker | host command for param sets + picker |
| D-S2J-4 | P3 | cowork | S2-J | result files on `run_result` not downloadable from Cowork | host download command |
| D-S2J-5 | P3 | cowork | S2-J | a Portal assistant turn landing during this door's stream can blank the draft text briefly | correlate by `turn_id` once `teach_send` returns it |
| D-S2K-1 | P2 | cowork | S2-K | new host commands unit-tested only at validator/request-builder level | T-11 desktop lane / host E2E on kind |
| D-S2K-2 | P3 | cowork | S2-K | `lib.rs` 503 — baseline ceiling 520 can be lowered | edit size baseline |
| D-S2K-3 | P3 | cowork | S2-K | no list of all isolated profiles (`profiles_list`) to delete outside a waiting row | host command + settings view |
| D-S2L-1 | P2 | api | S2-L | failed activation leaves an orphan `draft` workflow row and (auto) a registered Temporal schedule | persist extras before schedule registration, or delete the schedule on revert |
| D-S2L-2 | P3 | api | S2-L | owner-bind failure path does not clear the session activation | reuse the extras-revert helper |
| D-S2L-3 | P3 | api | S2-L | `param_set.updated` audit payload built twice (PUT route + activation) | one audit helper in `workflow_param_sets_store` |
| D-S2L-4 | P3 | ui | S2-L | activation 403 (`notifyExtras` needs `workflow.edit`) shows generic 403 copy | map problem `part` in `formatApiError` |
| D-S2L-5 | P3 | ui | S2-L | param editor not pre-filled from composer `param_proposals` (S2-H request) | pass `config_draft.param_proposals` into `RecordingEditor host="teach"` as unsaved rows |
| D-S2L-6 | P3 | cowork | S2-L | Cowork draft view does not render a map node with its body inside (S2-H request 2) | T-10 follow-up |
| D-S2L-7 | P3 | ui | S2-L | pre-activation preview has no relative-date inputs | pass the draft's relative params |
| D-S2L-8 | P3 | ui | S2-L | `teachParamSetApi.put` / `notifyRecipientsApi.put|get` have no production caller; no workflow-page editors for lists/recipients after activation | add workflow-page editors (R-7/R-15) or delete the clients |
| D-S2L-9 | P3 | test | S2-L | `scripts/ci/tests/test_contract_shapes.py` looks for `update_workflow` in `routes_workflows.py` (lives in `_workflows_update.py`) — red on `2d04f15` | point the test at `_workflows_update.py` |
| D-S2L-10 | P3 | ops | S2-L | size-baseline ceilings can ratchet down: `routes_workflows_schedule.py` 664→579, `workflow.py` 2218→2208, `routes_workflows.py` →505, cowork `lib.rs` 520→503 | edit `scripts/.code-health-size-baseline.tsv` |
| D-S2L-11 | P2 | test | S2-L | 28 tests red on `2d04f15` not in the stage-1 list (config_owner_split_4p ×2, deploy_render_helm ×9, diagnosis_goals_api ×3, doc_parser ×1, intake_fetch_columns ×6, jwks_cache ×2, provision_ain_realm ×2, retrieval_eval ×1, session_remediation_revoke_pg ×1, time_utils_sot ×1) — red before Stage 2 | triage per file |
| D-S2L-12 | P3 | test | S2-L | `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` order-dependent (fails only in the full suite) | isolate pool state in a fixture |
| *closed* D-1 (S2-I1) | P2 | ui | S2-I1 | param-set rows + notify extras not durable before activation | **Done in Stage 2** (S2-L B-4/F: form_draft keys + server door; `test_teach_rec_s2l_activation.py`, `teachFormDraft.test.ts`) |
| *closed* D-2 (S2-I1) | P3 | ui | S2-I1 | activation gate does not block an empty/invalid param set | **Done** (S2-L: map without rows ⇒ 422 + revert) |
| *closed* D-3 (S2-I1) | P3 | ui | S2-I1 | `teachReducer.ts` 497/500 | **Done** (`teachFormReducer.ts`; reducer 417) |
| *closed* D-S2J-1 | P1 | cowork host | S2-J | T-10 unusable until host commands land | **Done** (S2-K, 10 commands + door header) |
| *closed* D-S2J-3 | P2 | cowork | S2-J | no "Xoá hồ sơ" | **Done** (S2-K `profile_delete` + `ProfileReset.tsx`) |

## 6. Open items for Stage 3 (T-11 lane / T-12 golden)
1. Deploy api + worker + ui-v2 + bff (kind mutex) before the lane; the lane asserts: map list typed BEFORE activation survives
   F5 and is persisted by activation; activation with a map and no rows ⇒ 422 + draft; POST run with a bad typed value ⇒ 422
   `param_invalid` (no run row); 3 firings shown before activation; failing test replay shows the screenshot; "Mở trên Cowork"
   opens the same session; Cowork turns land with `door=cowork`.
2. Lane tenant: `tenant_config run_summary.narrative_enabled=true`; "wrong number ⇒ held" needs a model double or a tolerant check.
3. T-12 golden: count top-level nodes with the map body inside the map; analyzer schema has `iterate`, `params`, `applies_to`.
4. Orchestrator: ledger rows above; size-baseline ratchet (D-S2L-10).
