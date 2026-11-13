# teach-compose-v2 — r45 (stage-3 rc1 findings R4 + R5)

> 2026-10-23 · agent r45 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · nothing committed · no kind used.
> Source: `docs/_handoff/teach-compose-v2-stage-3-rc1.md` §R4, §R5. Parallel agent gw1 owns config_llm / llm_* / extract.py / values-local / rules.md / spec — untouched here.

## R5 — an extraction that grounds nothing is no longer a silent empty draft

| Layer | Change |
|---|---|
| Contract | `contracts/schemas/process-ir.schema.json` `ProcessIrPendingReason` += `nothing_extracted` (description says: kind-level question on `step`, blocks activation). `make contracts-gen` → py/ts/rs regenerated, `git add contracts`, `make contracts-check` = OK. |
| Enum | `process_ir/enums.py` `PendingReason.NOTHING_EXTRACTED = "nothing_extracted"` (metric label set follows the enum automatically). |
| Compose (Validation, degrade-to-resolvable) | `process_ir/compose.py::_nothing_extracted_question` — when the IR has no source, no step and no output AND no question already asks for one of those kinds, `compose_from_ir` derives ONE question `{id: q_step_nothing_extracted, element_id: "step", reason: nothing_extracted, text: <platform vi copy>}`. It is a DERIVED question (like the dry-run ones): recomputed on every compose (propose AND clarify recompose), stored in `process_ir.derived_questions`, never baked into the IR; disappears once a step exists. |
| Activation | No new gate: a kind-level question compiles to a `kind: pending` rule_question (`compile_dag.kind_questions`) → `_teams_contract.open_rule_questions` holds activation (test: 422 `OPEN_RULE_QUESTION`). |
| Answer path | No new path: `clarify.open_questions` includes derived questions; `locate` maps `element_id "step"` to a kind-level STEP re-extraction with the person's answer as a new turn. |
| Portal | `services/ui-v2/src/components/teach/teachPendingModel.ts` `PENDING_REASON_COPY.nothing_extracted`. Guides: `docs/guide/user-guide.html` (#teach-pending-steps) + `docs/guide/agentops-user-guide.html` (#s3-pending-steps) one sentence each. |

AD-R45-1: implemented in `compose.py` (not `assemble.prepare_ir`) because only `compose_from_ir` runs on BOTH propose and clarify-recompose; an IR question from `prepare_ir` would not be re-evaluated after a clarify answer that still yields nothing.
AD-R45-2: condition = no source AND no step AND no output (a source-only or output-only draft is not "nothing"; its gaps are asked by validation). Skipped when a source/step/output kind question already exists (e.g. kind `schema_invalid`) — the person is already being asked; never two questions for one gap.

## R4 — teach_recorded lanes are protocol-aware

- `scripts/e2e/teach_recorded_v2.py` (new, 196 LOC): `protocol_of` reads the stamp `team_sessions.data.compose_version` of the D-1 session (the product's R-14 decision — the lane never decides it); `compose_v2` drives v2 like a person, REUSING the golden runner (`teach_compose_run.TeachClient` subclass on the lane's own Keycloak session, `call_retrying`, `_dependency_blip`, `_stale_analysis`, `_wait_analyzed`, `_json`; `teach_compose_run_v2.new_record`, `snapshot`, `answer_rounds`): `POST /teach/from-requirement` with the description the fixture's analysis double was written from (`_description`) → the person's sample files uploaded AS-IS (portal = first account's xlsx named `portal_filename`, report = report file named `report.filename`) through the Portal's two calls → wait analyzed → propose → scripted answer rounds (max 3). Extra v2 checks: stamped v2 + uploads 2xx; no unmatched question; no pending node left.
- `teach_recorded_teach.compose`: branch on the stamp; v1 path byte-identical in behaviour. Shared structural checks (8 top nodes, 1 map, map body card, 1 single device card, 1 notify, list proposal, notify config) are unchanged and already id-agnostic. `clean_steps` grades through `V2.stream_steps_ok`: v1 = exact op-kind sequence (unchanged), v2 = one cleaning step per stream that has cleaning (none otherwise), ≥ 1 op, op→op input_ref chain (op kinds are the compiler's, not the double's). Expected structure still derived by `STEPS.expected_draft(analysis, draft_structure, rules)`. File held at 500 LOC (budget).
- `teach_recorded_e2e.load_variant`: keeps `variant["description"]` = analysis `_description` before stripping `_` keys; docstring notes the two protocols.
- `scripts/e2e/mock_sites/sites_config.json`: `<variant>.v2_answers` (golden answer format `{match:{about,reason?},text}`): `buoc xu ly` (nothing_extracted ⇒ the person retells the steps), `danh sach` (the list rows with codes), cleaning rules, `khoa`, `cot`, `lech`.

## Tests (real numbers)

- PG private template (`agentos_v2_r45_tmpl`, port 5434, `-n 0`): `test_process_ir_*.py` + `test_teach_compose*.py` + `test_teach_rec_fin_question_gate.py` → **408 passed**. Template + worker DB dropped afterwards.
- New: `test_process_ir_compose.py::test_extraction_that_grounds_nothing_asks_for_the_steps_and_holds_activation` (propose door, all-empty model answers ⇒ 200 + one pending `nothing_extracted` card on `step` + derived question stored + activate 422 `OPEN_RULE_QUESTION`) and `::test_nothing_extracted_is_derived_once_and_not_when_the_steps_are_already_asked` (pure `compose_from_ir`). **Red when reverted**: with `_nothing_extracted_question` unwired both FAIL (2 failed).
- Pins updated (contract change): `test_process_ir_metrics.py::test_pending_reasons_match_d6`, `test_process_ir_schema.py::test_pending_reason_enum_matches_spec_d6`.
- ui-v2: `npm run check:fe` OK; `npm run test` **140 files / 1229 tests passed**; red when reverted: removing the copy key fails `teachPendingModel.test.tsx` (contract-vocabulary test).
- Lane scripts: `ruff` clean, `py_compile` OK; offline smoke (scratchpad `r45_smoke.py`): both variants load, description + answers present, sample files exist, expected structure `top 8 / maps 1 / single 1 / server 6`, the `nothing_extracted` question text matches the `buoc xu ly` answer, `stream_steps_ok` v1/v2 truth table, `LaneTeachClient.headers`.
- Secret scan of touched files: CLEAN.

## NOT verified (needs kind — not allowed for this agent)

- The lanes `teach_recorded` / `teach_recorded_generic` were NOT run in either protocol. Unknown until run: whether the sample-columns route parses the fixtures as-is (xlsx with a title row; UTF-16 CSV), whether the model's v2 draft reaches 8 top nodes with these descriptions, and whether the scripted answers cover every question (an unmatched one fails `T-1 (v2) mọi câu hỏi…` loud, by design).
- The T-1 list-proposal check (3 rows, `login: fresh`) under v2 depends on the description/answers naming the list values.

## Requests (orchestrator)

1. Run both lanes on kind with `teach.compose_v2` ON and OFF (`make e2e-local -- --only teach_recorded --only teach_recorded_generic`); tune `v2_answers` from the `rec.questions.unmatched` output if needed.
2. Spec sync (owner of `docs/specs/teach-compose-v2.html`): §Design D-6 reason list += `nothing_extracted`; AD-R45-1/2 above; §Tasks R4/R5 rows.
3. Optional DRY follow-up: `teach_compose_run_v2.upload_samples` could take raw file bytes so `teach_recorded_v2.upload_files` (same two calls, file bytes instead of a generated CSV) collapses into it — P3 debt candidate.

## Files changed (r45)

`contracts/schemas/process-ir.schema.json`, `contracts/generated/{python/schemas.py,ts/schemas.ts,rust/schemas.rs}` (staged), `services/runtime/ai/process_ir/{enums.py,compose.py}`, `services/tests/test_process_ir_{compose,metrics,schema}.py`, `services/ui-v2/src/components/teach/teachPendingModel.ts`, `docs/guide/{user-guide.html,agentops-user-guide.html}`, `scripts/e2e/{teach_recorded_v2.py (new),teach_recorded_teach.py,teach_recorded_e2e.py}`, `scripts/e2e/mock_sites/sites_config.json`, this handoff.
