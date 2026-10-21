# tax-reconciliation-onboarding — Stage 2c (T-3: Dạy việc device steps) — handoff

> Spec `docs/specs/tax-reconciliation-onboarding.html` · T-3 · R-3, the UI part of R-4, and the R-10 read-only rules view.
> Agent C (vùng C). No commit, no deploy. Reads `tax-reconciliation-onboarding-stage-1b-done.md` (§2.1–2.4 contracts).

## 0. Before coding (rules §13.1)

**Harness components.**
- Context: an analysis `data_source` is grounded into the one device op shape.
- Validation: deterministic repair or rejection of a device op.
- Tool: Teach UI for record, attach, and params.

**Canonical paths reused, no second path.**
- Classic composer `team_compose.compose_team_from_analysis`. This is what chat `build_team` → `propose_team` runs.
- Source factories `_source_adapter.build_source_skill`.
- Spec gate `specs/validator.validate_skill_spec`. This is what chat `edit_skill_operations` → `prepare_spec_edit` runs.
- Repair `operation_synthesizer._normalize_fetch_ops`.
- FE state lives only in `teachReducer`. FE data goes through `lib/*` + TanStack Query.

**Templates followed.**
- `_intake_build_parts.build_portal_skill` was the template for the device skill factory.
- `useTeachSession`'s `draftQuery → HYDRATE` was the template for the recordings query → reducer.
- `DevicesPairDialog` was the template for the copyable deep link.

**Chosen design.**
- A device step is a `data_source` with `access_method: "device_recording"`.
- `fixed_params` gives the step's fixed values. It becomes the op's `dynamic_params`.
- `recording_group` marks steps that replay one recording.
- Grounding comes from the analysis schema, which is shared by `job_analyzer` and the chat refine tool. There is no prompt change.

## 1. Files changed

### Backend

| File | Δ | What |
|---|---|---|
| `services/runtime/ai/_device_source.py` | new | `fixed_params_of` (repair), `is_device_source`, `device_descriptor_fields`, `build_device_skill`, `device_card_config`, `order_for_fan_in` |
| `services/runtime/ai/_source_adapter.py` | M | descriptor kind `device` when `access_method == device_recording`; `build_source_skill` dispatches to `build_device_skill` |
| `services/runtime/ai/team_compose.py` | M (+2 lines, 495 LOC) | card `config_draft` gets `step_key` + `access_method` for device steps; sources ordered by `order_for_fan_in` |
| `services/runtime/ai/_job_analyzer_schema_parts.py` | M | `DATA_SOURCE_ITEM_SCHEMA`: `access_method` description lists `device_recording`; new `fixed_params` (string map) and `recording_group` |
| `services/runtime/ai/portal_detector.py` | M | `device_recording` sources never require a server login session; their text is left out of the catalog haystack |
| `services/runtime/ai/operation_synthesizer.py` | M | `_repair_recording_params`: keeps `device_recording`, maps an unknown recording mode to `browser_recording`, reduces `dynamic_params` to a string map; `dynamic_params` added to allowed keys |
| `services/runtime/specs/validator.py` | M | `_recording_fetch_errors`: a recording `access_method` must be in `RECORDING_ACCESS_METHODS` (`recording_access_method`); at most 1 device op per skill (`device_fetch_count`) |
| `services/tests/test_teach_device_steps.py` | new | 13 tests |

### Orchestrator item: test-harness fix (vùng B regression)

| File | Δ | What |
|---|---|---|
| `services/tests/_pg_admin.py` | M | `migration_fingerprint`, `database_fingerprint`, `set_database_fingerprint`; `ensure_template(..., fingerprint=)` re-migrates a stale template |
| `services/tests/conftest.py` | M | passes the fingerprint; the per-worker DB is rebuilt when its fingerprint differs |
| `services/tests/test_pg_admin_template_fingerprint.py` | new | 2 tests |

### Frontend (`services/ui-v2`)

| File | Δ | What |
|---|---|---|
| `src/lib/deviceStepApi.ts` | new | `listSessionRecordings`, `attachRecording`, `setFixedParams`, `coworkRecordLink` |
| `src/lib/teachApi.ts` | M (498 LOC) | `TeachSkillCard.config_draft` and `skill_spec` (read); `TeachSpecOperation` |
| `src/components/teach/teachDeviceReducer.ts` | new | the pure `DEVICE_*` slice. `teachReducer` delegates to it, so it stays the only writer |
| `src/components/teach/teachReducer.ts` | M (469 LOC) | `state.device`; `DEVICE_*` actions; a draft change through a device action marks the trial as stale |
| `src/components/teach/teachDeviceModel.ts` | new | `deviceSteps`, `reusableRecordings`, `effectiveParams`, `isDeviceOp` |
| `src/components/teach/teachRulesModel.ts` | new | `ruleSentences`, `draftRuleSteps` (R-10, read-only) |
| `src/components/teach/useTeachDeviceSteps.ts` | new | the recordings query (polls every 4 s while a step waits for a recording) → reducer; attach and save-params actions |
| `src/components/teach/TeachDeviceStepCard.tsx` | new | "Ghi trên Cowork", "Đã ghi: N bước", reuse, fixed params |
| `src/components/teach/TeachDeviceStepsPanel.tsx` | new | panel "Bước làm trên máy của bạn" |
| `src/components/teach/TeachRulesPanel.tsx` | new | panel "Quy tắc xử lý file" (read-only) |
| `src/pages/TeachWorkflow.tsx` | M | wires both panels into the right column |
| `src/components/teach/teachDeviceSteps.test.tsx` | new | 11 tests |
| `src/components/teach/teachRulesModel.test.ts` | new | 4 tests |
| `src/components/teach/useTeachDeviceSteps.test.tsx` | new | 1 test |

### Guides

| File | What |
|---|---|
| `docs/guide/user-guide.html` | new section `#teach-device-steps` + TOC entry |
| `docs/guide/agentops-user-guide.html` | new section `#s3-device-steps` |

## 2. Contracts

### 2.1 Cowork record request (fixed with vùng D)

`rai-cowork://record?teach_session_id=<id>&step_key=<key>[&start_url=<encodeURIComponent(url)>][&label=<encodeURIComponent(step label)>]`

**How the link is built**
- Function: `coworkRecordLink` in `src/lib/deviceStepApi.ts`.
- The parameter order is fixed.
- Spaces are encoded as `%20`, not `+`.
- `start_url` is sent only when it is `http(s)`. It comes from the device op's `params.target_url`.
- `label` is the step name, cut to 200 characters.

**How the Portal opens it**
- A plain `<a href>`, commented as an external scheme. This is not in-app navigation, so rules §3.7 do not apply.
- The same string is shown in a read-only field as the copyable fallback code, with a "Copy mã" button.

**What Cowork must do**
- When the recording is saved, Cowork posts to `POST /devices/recordings` with `teach_session_id` + `step_key` (stage 1b §2.1).

**How the Portal sees the result**
- The UI polls `GET /devices/recordings/sessions/{id}` every 4 s while a step's record panel is open, to show "Đã ghi: N bước".
- The panel closes by itself once that step appears in the list.

### 2.2 Analysis `data_source` (written by both LLM doors)
`{name, type, role:"input", access_method:"device_recording", fixed_params?: {<name>: "<string>"}, recording_group?: "<id>", target_url?, description}`

### 2.3 Composed device skill
- Op shape is stage 1b §2.4: `{source:"recording", access_method:"device_recording", recording_id:"rec_pending_<skill_id>", dynamic_params?, target_url?}`.
- `filename` is **not** emitted. See §4.3.
- Card: `config_draft = {step_key: <skill_id>, access_method: "device_recording", recording_id}`.
- Ordering: sources that share a `recording_group` go last. The composer's ">2 sources" rule then reconciles the other source against a merge of the group.

### 2.4 Fixed-params edit
- `PATCH /teach/{sid}/skills/{skill}/operations/{op}/fetch-source` with `{source:"recording", config:{dynamic_params}}`.
- This is the existing validated whole-spec edit. `canonical_fetch_params` keeps `device_recording`.

### 2.5 Attach
`POST /devices/recordings/{rid}/attach {teach_session_id, step_key}` (stage 1b §2.3).

## 3. Tests (real output)

### Backend
Command: `AGENTOPS_TEST_PG_URL=…@127.0.0.1:5434/agentos … -n 0`

```
test_teach_device_steps.py: 13 passed
test_pg_admin_template_fingerprint.py: 2 passed
services/tests -k chat_worker: 44 passed, 2 skipped        (orchestrator repro — was 3 failed)
32 related files (compose/coherence/synth/portal/validator/fetch/recording/device/edge_dispatch/chat_worker…): 512 passed, 1 skipped
```

Broad run: 127 files (`test_{teams,intake,spec,routes_teams,propose,activate,trial,analysis,chat,portal,job,coherence,generic,refine,d4,rc6,provisional,recording}*` + the new ones) gave **19 failed, 1817 passed, 14 skipped**. The 19 failures were checked against a clean `HEAD` worktree (`git worktree add --detach … HEAD`):

- **18 are pre-existing** — they fail the same way on HEAD:
  - `test_intake_builder` ×2
  - `test_intake_extractor` ×1
  - `test_intake_fetch_columns` ×6
  - `test_intake_sheet_pick_route` ×4
  - `test_intake_zip_upload` ×1
  - `test_rc6_recording_bind_trial` ×1
  - `test_spec_generator::TestDeterministicCodeHash` ×1
  - `test_spec_workflow::…divergent_input…` ×1
  - `test_trial_sample_grounding` ×1
- **1 is new and comes from vùng B, not this slice:** `test_teams_session_store_dsn_guard.py::TestTeamSessionsSqlInventory::test_raw_sql_touchpoints_are_a_known_closed_set`. The extra touchpoint is `runtime/devices/step_recordings.py`. See §5.7.

### Frontend
```
npm run check:fe → eslint 0 warnings · tsc · tsc e2e: clean
npm run test     → Test Files 61 passed · Tests 580 passed
```

### Red-when-reverted (run for real)

| Change reverted | Result |
|---|---|
| device branch in `_source_adapter` | 3 failed |
| `order_for_fan_in` | 1 failed |
| `_recording_fetch_errors` | 3 failed |
| `_repair_recording_params` | 2 failed |
| `DEVICE_*` branch in `teachReducer` | 3 failed |
| fingerprint check in `ensure_template` | 1 failed |

## 4. Orchestrator item: root cause of the 3 `chat_worker` failures

**Failure**
- 3 tests failed with `psycopg.errors.UndefinedTable: relation "teach_step_recordings" does not exist`.
- The error comes from `step_recordings.bindings_for_session`, called from `bind_teach_step_recordings` ← `reconcile_provisional_recordings` ← `_contract_issues_for_session`.
- `contract_feedback` swallowed it. As a result, `contract` was missing and the receipt flag was false.

**Root cause**
- The cause is in the test harness, not vùng B's runtime code.
- The template DB `agentos_flip_tmpl` has a fixed name and outlives the process that migrated it.
- `ensure_template` treated "`schema_migrations` exists" as "migrated", so a template built before the new migration was reused forever. Every per-test clone lacked the new table.
- Vùng B's own tests passed because they call `ensure_pairing_schema` themselves.
- In production `migrate.py` runs on every deploy, so production is not affected.

**Fix (generic)**
- The template is stamped with a sha256 of the migration sources (`COMMENT ON DATABASE`).
- A mismatch re-runs the idempotent production migrate sequence.
- The per-worker DB is re-cloned when its stamp differs.

## 5. Open issues

1. **OQ (R-10, for B).** `ui-v2` has no per-skill op edit surface (ADR `adr-v2-experience-layer-no-opchain-surface`, rules §3.5).
   - Rules are shown **read-only** as Vietnamese sentences (`TeachRulesPanel`) and are changed through chat (`edit_skill_operations`, validated).
   - Do we want an editable rules form? It would have to follow INV-2: one shared core and a deepEqual round-trip gate.
2. **Cowork side (vùng D).** It must handle the `record` host on `rai-cowork://` (today only `pair` is parsed in `device.rs::pairing_code_from_deep_link`), and accept the pasted link as a code.
3. **`filename` vs the op schema.** Stage 1b's §2.4 shows `params.filename`, but `operation_kinds.schema.json#/$defs/params_fetch` (`additionalProperties:false`) has no `filename`, so a spec carrying it fails `validate_skill_spec`. I did not emit it. Either add it to the schema or drop it from the contract (owner: B / orchestrator).
4. **Grouping depends on the model.** The merge-group-vs-other reconcile relies on the analysis setting `recording_group`. Without it, the composer keeps the old positional rule: `sources[0]` vs a merge of the rest. The user can correct this by chat.
5. **Test harness.** `migration_fingerprint` hashes only `services/runtime/migrat*` + `migrate.py`. DDL that lives outside those modules is not covered. One extra migrate pass ran on the shared `agentos_flip_tmpl` (idempotent).
6. **Not done.** No Playwright lane change (the spec puts it in T-5), no deploy, no commit. Spec §Tasks, tracker and TECHDEBT are left to the orchestrator. Suggested ledger rows: items 3, 5.
7. **Vùng B: `team_sessions` SQL inventory.** `step_recordings.py` adds a raw `team_sessions` touchpoint, so `test_teams_session_store_dsn_guard` is red. Either route `require_session` through `teams_session_store` or add the file to the inventory with its justification (owner: vùng B / orchestrator). I did not touch it.
