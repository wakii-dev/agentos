# teach-compose-v2 — rf1 (v3 fix round 1 of B's 2-round rule)

> 2026-10-23 · agent rf1 · worktree `tmp/wt-golden` @ `81da3f77` + uncommitted · only editor · no kind (orchestrator measures) · nothing committed.
> Input: `teach-compose-v2-stage-9-k9.md` (groups G1–G6, run dirs `scratchpad/tcv3k9/runs/`). k9's Playwright `teach-lesson` spec + config are kept unchanged and are in the gates.

## §13.3 write-up (before any fix)

| Group | n (k9) | Reproduced by | Root (layer · file:line) | Why not caught before |
|---|---|---|---|---|
| **G1** silent-wrong sample | 92 (+4 G1′) | `test_teach_lesson_api::test_a_skill_test_runs_on_every_row_of_the_uploaded_sample` (red on HEAD: `(5, 5, …)` vs 7 rows) | **Context**. `process_ir/compose.py:100-117` `session_samples` built every lesson sample from the picker preview `row_sample` (`api/_intake_sampling.py:27 SAMPLE_ROW_LIMIT = 5`). Used by skill tests (`skill_test._Bench`), the exam (`routes_teach_lesson._run_exam` → `exam.grade`) and grounding. `truncated` only meant "table cut at EXPLAIN_MAX_ROWS", so a cut sample said `false`. **Note: k9 wrote "the exam reads the full file" — it did not; the exam ran on the same 5 rows.** | Offline fixtures and the s8i smoke have ≤ 5 rows; no test had an upload longer than the preview |
| **G2** pending without a way out | 15 | `test_process_ir_derive::test_two_unsourced_inputs_bind_…` (hv3-04/13/18 shape), `…first_reader_has_no_located_span` (hv3-15 shape, from the run's `propose.rule_questions`), `test_process_ir_validate::test_reference_rules[…input_arity1]` (hv3-12 shape) | Three roots, one component (**Context / Validation** of the plan):<br>(a) `derive.py::_source_from_upload` bound only the 1 target ↔ 1 upload case — two dangling refs `stp_don_dat_hang`/`stp_phieu_nhap` with two alike-named uploads stayed unsourced;<br>(b) the same function took the evidence of the FIRST reader only — hv3-15's first reader had `evidence_missing`, so the single upload never bound;<br>(c) hv3-12: a one-input `merge_concat` compiles pending (`compile_steps.py:175`) but the validator's own arity table (`validate.py:285`) lacked `merge_concat` ⇒ **pending with no question** (two tables had drifted). | The derive tests covered only 1↔1 and "two files, no evidence ⇒ ask"; no test pinned the two arity tables together |
| **G3** reconcile keys never extracted | 3 | not reproduced offline (needs the real model) | Rule correction `clarify.reextract`; the scripted line omits the key column name | — (**not fixed; re-measure after G1** — out of rf1's reach without kind) |
| **G4** HTTP 500 | 3 (+3 long) | `test_process_ir_skill_loop::test_a_step_after_a_three_way_outer_join_is_tested_not_crashed` (red on HEAD: `ValueError: cannot convert NA to integer`), tc11 shape from the run record (3-way outer join → derive) | **Validation/explain**. `explain_frame.row_input` kept `__row` whenever present; after a ≥ 3-input merge pandas leaves the LAST input's `__row` unsuffixed next to `__row_x/_y`, with NA on rows that input lacks ⇒ `explain.py:277 astype(int)` raised; `explain_step` caught only `_Mismatch/KeyError/IndexError` ⇒ 500 | No explain test with ≥ 3 fan-in inputs or an NA row id |
| **G5** UNMAPPED_SKILL | 9 | k9 records | hv3-10/11: **harness** — the product merged compute+filter into one clean skill; `eval/teach_compose_student.py:298-303` `wiring_text` has no merged-skill handling. hv3-21: extraction returned a 0-skill plan (the `nothing_extracted` question is asked; the script has no answer) | — (**reported, not fixed**: student/fixture granularity, see OQ-RF1-2) |
| **G6** columns/rows corrections cannot fix | 15 | `test_process_ir_extract::test_output_columns_are_labels_never_narrowed_to_the_sample_headers` (red on HEAD) | Split:<br>• **tc15 output D ×3 — platform**: `prompts.element_schema` narrowed `Output.columns` (`ProcessIrColumnName`) to the sample headers. Under json_schema decoding a label such as "Kết quả" is unwritable, so the output correction could never change the report (AD-ORCH-3 maps labels at compile — `compile_dag.labelled_columns`).<br>• **hv3-06/07/23/24 — harness granularity + G1**: hv3-06 verified from the run. The system's B = "tính Trễ + giữ Trễ > 0" (one clean skill); the case scripts them as two skills, so the student compares B with the compute-only table ⇒ `rows_missing` forever. The skill's own test is correct (3 of 5 kept). | — |

Totals: 92 + 15 + 3 + 3 + 9 + 15 + 4 = 141 (k9's numbers).

## Fixes (one per group, generic tier, no per-case code, no prompt text tuning)

| Group | Fix | Files |
|---|---|---|
| G1 | **AD-ORCH-4.** New `process_ir/sample_rows.py`: the lesson's rows come from the slot's durable `upload_bindings`, the same slot → binding resolution as v2 full validate (`_v2_full_validate._slot_full_refs`), read through the ONE upload reader (`specs.upload_data._read_one_ref`, MinIO key under the session tenant, else local under `UPLOAD_DIR`). Cells are cleaned like the preview (`_intake_sampling._clean_row`). The cache is an lru keyed on (tenant, refs).<br>• `SAMPLE_MAX_ROWS = 500` (documented). A longer file runs on its first 500 rows with `truncated:true` + `total_rows`.<br>• No readable file ⇒ the preview is used, and is called truncated when it is as long as the preview cap. It is never silently "whole".<br>• `compose.session_samples` returns `{file, columns, rows, total_rows, truncated}`. Every lesson consumer reads it: tests, exam, grounding, wiring, router.<br>• `skill_test`: Source `rows_before` = rows of the file, `rows_after` = rows tested. `truncated` = table cut OR sample cut, propagated downstream (`SkillRun.cut`).<br>• `exam.grade`: a cut sample ⇒ `truncated:true` and never `pass`.<br>• Contract: description of `TeachSkillLoopSkillTest.truncated` widened, then `make contracts-gen`; no shape change. | `sample_rows.py` (new), `compose.py`, `skill_test.py`, `exam.py`, `contracts/schemas/teach-skill-loop.schema.json` + `contracts/generated/{python,ts,rust}` |
| G2 | (a)+(b) `derive._source_from_upload` pairs EVERY unresolved step input with an unclaimed upload through the platform binder `bind_upload_inputs` (AD-5 rules: evidence only, never position; the 1↔1 case is its rule 4). Each pair gets an `upload` source evidenced by the located spans of ALL its readers (AD-F15-5). An answer that names the file later also binds (binder rule 3 reads the readers' words).<br>(c) ONE arity table, `enums.STEP_INPUT_ARITY`, read by `validate._kind_issues` and `compile_steps.step_ops`. The map fan-in exemption (a `merge_concat` whose only input is a `map_over` source) mirrors `compile_dag:341`. | `derive.py`, `enums.py`, `validate.py`, `compile_steps.py` |
| G4 | `explain_frame.row_input` renumbers a CREATED table: no `__row`, per-side origins present (fan-in), or a row number missing, repeated or not whole. The teacher's numbers survive otherwise. `explain.run` raises `_Mismatch` (not `ValueError`) on a bad `__row`, and `explain_step` maps `ValueError`/`TypeError` to a typed `explain_mismatch` (withheld reasons), never a 500. | `explain_frame.py`, `explain.py` |
| G6 (tc15) | `prompts.element_schema(OUTPUT)`: `columns` items are free labels (read columns stay narrowed, as `rule_schema`). Evidence and grounding still bind them to the teacher. | `prompts.py` |
| Lanes | `scripts/e2e/teach_recorded_v2.py`: `protocol_of` accepts `v3`. `compose_lesson` = the shared v2 session start (`_start`, refactored out of `compose_v2`), then `teach_compose_run.run_lesson` (the golden student, reused) on the variant's lesson script `sites_config.json <variant>.v3_lesson` (cases_v3 dialect). `record_lesson`: the lane passes only on exam PASS. A missing script fails loud.<br>`teach_recorded_teach.py`: v3 takes the v2 compose branch. T-5 on v3 keeps the plan / `prep_rules` (so R-8 still grades rows per stream against the golden) but makes **no spec-form PATCH** around the IR SoT. `rule_ops` was moved to `teach_recorded_steps.py` to hold the 500-LOC budget. Covers `teach_recorded` and `teach_recorded_generic` (same driver). | `teach_recorded_v2.py`, `teach_recorded_teach.py`, `teach_recorded_steps.py` |

### Red-when-reverted (each checked by restoring the HEAD file)
- G1: `session_samples` back on `row_sample` ⇒ 2 API tests red; `exam` `cut` disabled ⇒ `test_an_exam_on_a_cut_sample_is_truncated_and_never_a_pass` red.
- G2: HEAD `derive.py` ⇒ 2 derive tests red; HEAD `validate.py` ⇒ `test_reference_rules[input_arity1]` + `test_the_validator_and_the_compiler_read_one_arity_table` red.
- G4: HEAD `explain.py` + `explain_frame.py` ⇒ 3 tests red.
- G6: HEAD `prompts.py` ⇒ `test_output_columns_are_labels_never_narrowed_to_the_sample_headers` red.

## Gates (real numbers)

| Gate | Result |
|---|---|
| PG private template (`agentos_v2_rf1_tmpl`, 5434, `-n 0`): `test_process_ir_*.py`, `test_teach_compose_*.py`, `test_teach_lesson_api.py`, `test_guard_surfaces.py`, `test_teach_recorded_v2_lane.py`, `test_teach_skill_loop_schema.py`, `test_intake_row_sample_heal.py` | **1357 passed**. Baseline on HEAD before edits: 1180 for the first four sets |
| Neighbour suites (`test_teach_rec_*`, `test_v2_full_validate`, `test_sample_source_binding`, `test_llm_json_schema_output`, column-flow / grounding) | **947 passed** |
| ui-v2 `npm run check:fe` (lint + tokens + tsc + `check:e2e`) | pass |
| ui-v2 `npm run test` | 150 files, **1326 passed** |
| `npx playwright test --list --project=teach-lesson` | 3 tests listed (k9 spec) |
| ruff on every changed `.py` | clean |
| `lint-guardrails.sh --staged` (temp index, nothing staged in the repo) | ALL CLEAN, 0 BLOCK |
| `make contracts-gen` | ok |
| `make contracts-check` | fails only because the regenerated files differ from HEAD (uncommitted). Generated output = the edited files |
| DB cleanup | `agentos_v2_rf1_tmpl` + `agentos_flip_v2_rf1` dropped (exact names); none left |

LOC after the change:

| File | LOC | Budget |
|---|---|---|
| compose.py | 469 | 500 |
| derive.py | 271 | 500 |
| validate.py | 461 | 500 |
| skill_test.py | 210 | 500 |
| sample_rows.py | 102 | 500 |
| teach_recorded_teach.py | 491 | 500 |
| teach_recorded_v2.py | 265 | 500 |

## Decisions
- **AD-RF1-1 · counts.** The skill test reports the cut through the existing contract fields: Source `rows_before` = rows of the file and `truncated:true`; no new field.
  - The Portal line reads "Dòng mẫu: 900 → 500 dòng · bảng chỉ hiện một phần" (existing copy).
- **AD-RF1-2 · exam on a cut sample.** It is `fail` + `truncated:true`. A partial sample cannot prove the whole expected table.
- **AD-RF1-3 · no readable file.** With no binding, or a file that cannot be read, the preview is used and `truncated` = (preview length ≥ 5).
  - Offline sessions with ≤ 4 preview rows stay whole.
  - The read failure is logged as a warning.
- **AD-RF1-4 · one sample set everywhere.** The full rows feed every `session_samples` consumer, prompts included.
  - Prompt rows stay capped by the existing caps: `context.MAX_SAMPLE_ROWS` = 3 and `extract.MAX_CANDIDATES`.
  - `input_hash` moves once per session, so the first propose after deploy recomputes.

## Requests / OQ / debt
- **R-RF1-1 (independent author, rules §7.3).** Lesson scripts `v3_lesson` for `einvoice` and `warehouse`, in the cases_v3 dialect. They need per-skill expected tables, wiring and an exam `expected_result` over the samples the lane uploads, plus a `sites_config.json` key per variant.
  - Until then the v3 lane fails loud at T-1 ("no v3 lesson script").
  - I did not derive the expected tables; that would mean grading the product with its own output.
- **R-RF1-2 (orchestrator, kind).** Deploy api + worker, then re-measure T-26 golden/held-out v3 ×3 + integrity + the v3 lanes.
  - Watch the exam: it now runs on full samples.
  - Watch device-recording saves in the v3 lane. If they move the IR digest after the exam, activation answers `EXAM_REQUIRED`. Not verified.
- **OQ-RF1-1 (B, quota).** The per-session chat limit is 30/h (`routes_teams_chat.py:270-274`), against long lessons of 50–150 turns (D-27 "no turn cap").
  - I did not change product quotas.
  - Pacing: the integrity runner should pace, or B decides a lesson-specific quota (data, admin UI).
- **OQ-RF1-2 (B / fixture owner).** Granularity: the product may compose one skill for two scripted ones (hv3-06/10/11/24: compute + filter).
  - The student cannot accept a merged skill, which accounts for G5 (6) + G6 (12).
  - Options: (a) the student accepts a skill whose table equals the LAST of ≥ 2 consecutive scripted skills (harness); (b) the case fixtures allow both granularities; (c) the product splits by default. I recommend (a).
- **Debt (orchestrator → ledger):**
  - **P2 · G3 reconcile keys.** `reconcile.keys` cannot be produced by a correction that omits the key name. Re-measure after G1.
  - **P2 · hv3-21 empty plan.** A 0-skill plan with only the `nothing_extracted` question.
  - **P3 · `sample_rows` cache.** In-process LRU (64 entries, rows ≤ 500 each). Per pod, not shared.
  - **P3 · v3 lane T-5.** It grades only the exam pass and the R-8 rows. There is no spec-form round trip on v3, by design.

## Files changed (uncommitted)
`services/runtime/ai/process_ir/{sample_rows.py (new), compose.py, skill_test.py, exam.py, explain.py, explain_frame.py, derive.py, enums.py, validate.py, compile_steps.py, prompts.py}` · `contracts/schemas/teach-skill-loop.schema.json` + `contracts/generated/{python/schemas.py, ts/schemas.ts, rust/schemas.rs}` · `scripts/e2e/{teach_recorded_v2.py, teach_recorded_teach.py, teach_recorded_steps.py}` · tests: `test_process_ir_{skill_loop,explain,exam,derive,validate,extract}.py`, `test_teach_lesson_api.py`, `test_teach_recorded_v2_lane.py` · kept from k9: `services/ui-v2/e2e/teach-lesson.spec.ts`, `services/ui-v2/playwright.config.ts`.
