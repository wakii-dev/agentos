# teach-compose-v2 — rf2 (v3 fix round 2: the LAST round under B's 2-round rule)

> 2026-10-23 · agent rf2 · worktree `tmp/wt-golden` @ `e93b5b50` + uncommitted · only editor · no kind · nothing committed.
> Input: `teach-compose-v2-stage-9-k9b.md` (groups K1–K11), `teach-compose-v2-rf1.md`.
> Orchestrator decisions applied:
> - AD-ORCH-5: lessons read TEXT; a value is cast only where the Rule IR uses it as a number or date.
> - AD-ORCH-6: the BI source in the lanes stays a device step. Not changed here, see the L-3 note.

## §13.3 write-up (before any fix)

| Group | n (k9b) | Reproduced by | Root (layer · file:line @ HEAD) | Why not caught before |
|---|---|---|---|---|
| **K1** folded merge stays pending | 22 | `test_process_ir_skill_loop::test_a_merge_folded_into_its_map_is_tested_as_the_map_never_pending` (red on HEAD: `pending`) | **Validation / skill test.** `compile_dag.py:341-343` folds a 1-input `merge_concat` over a map into the map's own fan-in, so the step has no node and no spec. `skill_test.py:124-126` (`node is None` ⇒ `PENDING`) cannot see the fold, so the skill is pending forever and no question is asked. | rf1 G2(c) made the validator accept the fold. No test drove a folded merge through `run_tests`. |
| **K2** leading or trailing zeros lost | 12 | `test_teach_lesson_api::test_the_lesson_reads_the_file_as_text_and_casts_only_where_a_rule_needs_a_number` (red on HEAD: `'200.50'` became `200.5`); `test_process_ir_skill_loop::test_number_texts_keep_their_zeros…` (red with HEAD `compile_rules`: `"900" < "1000"` compared as letters) | **Context.** `sample_rows._read` reads through the run reader with native type inference (`upload_data._read_local` / `artifact_data.load_download_frame`, no `dtype`).<br>**Validation (rule lowering).** `compile_rules` had no number-text type. Once samples are text, an ordered compare or arithmetic on number texts would compare letters. | rf1's tests used values whose type survives inference. |
| **K3** output or reconcile skips the transform | 21 | `test_process_ir_derive::test_an_output_reading_the_source_reads_the_one_dead_end_step_of_its_stream`, `…a_reconcile_reading_a_source_reads_its_clean_step…`, `…several_dead_ends_are_asked_never_guessed` (all red on HEAD) | **Context:** the model wires `Output.input` or a step input to the named source, and nothing completes the stream.<br>**Validation:** `validate.reference_issues` has no dead-end rule, so a step whose result nothing reads compiles silently. | Masked by G1 in k9. |
| **K4** executor and plan findings labelled `column_missing` | 21 | `test_process_ir_ground_columns::test_comparing_the_reconcile_key_itself_is_asked_as_such…` (red on HEAD: `column_missing`); `…an_executor_error_is_column_missing_only_when_it_names_a_column_the_input_lacks` (the real reconcile executor message) | **Validation, two places:**<br>(a) `ground_columns.plan_reconcile:347-350` files "the compare field IS the key" (`lft in used`) under `column_missing`, asking «em không thấy cột Mã số BHXH».<br>(b) `dryrun._error_reason:116-118` labels ANY executor error that carries `available_columns` as `column_missing`, and the interpreter attaches that list to every `OperationError` on a frame (`interpreter.py:500`). | Masked by G1. |
| **K11** no-op turns flip a rule | 146 / 191 `noop_ir_changed` · hv3-22 (c) | `test_teach_lesson_api::test_chatter_or_a_bare_yes_never_rewrites_the_cursor_skill` (red with either gate reverted) | **Context / Router + Validation.**<br>`chat_worker_v2._routed` sends every cursor- or explicit-routed turn that is not a question or navigation to `skill_correct._correct`, which re-extracts the element; the re-extraction is not idempotent.<br>Nothing checks that the stored change is grounded in the turn that asked for it. Field grounding (D-34) only checks value leaves, and their values come from older turns. | Long-run doubles only scripted real corrections. |

Not fixed, by design or out of reach:

| Group | Why |
|---|---|
| K4b (k9 G3) | Model / correction re-extract of reconcile keys. |
| K5 / K7 | Harness granularity, OQ-RF1-2. |
| K8 | Separator value on a map source, 2 runs, root unverified (no IR kept). |
| K9 | Mixed. |
| K10 | Output-column correction on kind, unverified which path drops it (no session kept). |

## Fixes (one per group, generic tier, no per-case code, no prompt change)

| Group | Fix | Files |
|---|---|---|
| K1 | **The step's node IS the unit's.**<br>• `CompiledDag.folded` maps step id → the element whose node it is. `compile_dag` sets it at the map fan-in fold.<br>• `skill_test._Bench.steps` tests a folded step as that unit: same verdict, frames and table, with its own `test_digest` over its own element. | `compile_dag.py`, `skill_test.py` |
| K2 | **AD-ORCH-5, one value policy for lessons.**<br>• `sample_rows` reads the uploaded file in the readers' text mode (`dtype=str`). A preview fallback is written back as text (`sample_rows.as_text`).<br>• The canonical readers get an optional `dtype` that defaults to native, so runs are unchanged: `upload_data._read_one_ref` / `_read_local` and `artifact_data.load_download_frame` (JSON: present cells as text; the large-CSV TableRef path only in native mode).<br>• `compile_rules`: a new type `NUMCAP` covers a TEXT column whose every sample cell is a plain number. It stays text, so keys keep their zeros. It is `cast` to number only right before a rule that uses it as one: an ordered or numeric compare, arithmetic, `min`/`max`. Aggregate measures of a `NUMCAP` column are typed number, as the executor coerces them. | `sample_rows.py`, `compile_rules.py`, `specs/upload_data.py`, `specs/artifact_data.py` |
| K3 | **An output or step consumes the last step of its stream** (`derive.rewire_streams`, audit `input_rewired`).<br>• It applies when a consumer reads `X` and exactly one step downstream of `X`, and not downstream of the consumer, is a dead end. A step is rewired only when it leads to an output, so two parallel dead ends are never chained. Steps are re-ordered (`order_steps`).<br>• It runs on model readings only: `prepare_ir`, and `clarify._patch_items` for a corrected step or output. It never runs at compile time, so a wiring the teacher confirmed stands.<br>• **Validator:** `reference_issues` asks `unused_step_output` (`schema_invalid`) on every step whose result nothing reads, when the IR has an output. Helpers: `validate.dead_end_steps` / `downstream`.<br>• **`ir_edit.commit`** closes an `unused_step_output` question once the batch wires that step in. Otherwise it would be pending forever, the K1 class. | `derive.py`, `validate.py`, `assemble.py` (call + question copy + `question_id`), `clarify.py`, `ir_edit.py` |
| K4 | **Typed findings.**<br>(a) The compare field is the key ⇒ `reconcile_compare_is_key` (`business_check_failed`), with its own question.<br>(b) `dryrun.error_reason(meta) → (reason, detail)`:<br>&nbsp;&nbsp;• `column_missing` only when the message names (the trial's own `_QUOTED_COL_RE`, plus a column word) a column the failing op's input lacks. The detail names the column and the input's columns.<br>&nbsp;&nbsp;• A missing date format ⇒ `rule_needs_values`.<br>&nbsp;&nbsp;• Anything else ⇒ the new **`executor_error`**, with the executor's message.<br>The dry-run question quotes the detail (`compose._DRYRUN_QUESTION`).<br>Contract: `ProcessIrPendingReason` += `executor_error` (schema, `make contracts-gen` → py / ts / rs, `PendingReason`, Portal copy `teachPendingModel.ts`). | `ground_columns.py`, `dryrun.py`, `compose.py`, `enums.py`, `contracts/schemas/process-ir.schema.json` + `contracts/generated/*`, `services/ui-v2/src/components/teach/teachPendingModel.ts` |
| K11 | **Only a turn that asks for a change produces an IrEdit.**<br>(1) **Router gate:** a bare yes / no (`topic_router.is_confirmation`, the existing closed `YES ∪ NO`) never reaches correction.<br>(2) **Validation gate** (`skill_correct._turn_grounds`): a re-extracted element that DIFFERS is stored only when the correcting turn grounds the change. Any one of these counts:<br>&nbsp;&nbsp;• the element cites that turn;<br>&nbsp;&nbsp;• an edit grounding entry is `by: turn` for it;<br>&nbsp;&nbsp;• a value or name in the smallest changed subtrees (written or removed) is said in it (`field_grounding.value_evidence`, the one locator).<br>Otherwise the element stays, no edit is made, and Tím says `UNCHANGED_VI`. | `topic_router.py`, `skill_correct.py`, `chat_worker_v2.py` |

### Red-when-reverted (each checked by reverting only that fix)
- **K1:** HEAD `skill_test.py` ⇒ the folded-merge test is red.
- **K2:**
  - `dtype=str` removed in `sample_rows` ⇒ the API test is red (`'200.5'`).
  - HEAD `compile_rules.py` ⇒ the number-text test is red.
- **K3:**
  - The `+ rewire_streams(ir)` call removed ⇒ the output-rewire test is red.
  - The dead-end question disabled ⇒ the several-dead-ends test is red.
  - The step branch made unconditional or outputs-only ⇒ the reconcile test is red.
  - The `commit` prune disabled ⇒ `test_process_ir_ir_edit::test_a_dead_end_question_is_closed_once_a_wiring_edit_reads_that_step` is red.
- **K4:**
  - HEAD `ground_columns.py` ⇒ the compare-is-key test is red (`column_missing`).
  - `error_reason` absent ⇒ the executor-error test is red.
- **K11:**
  - Grounding gate off ⇒ the API test is red (the rule changed).
  - Confirmation gate off ⇒ the API test is red (a model call on "Đúng rồi!").

## Tests adjusted (new behaviour, not loosened)
- `test_process_ir_schema::test_pending_reason_enum_matches_spec_d6` and `test_process_ir_metrics::test_pending_reasons_match_d6` now include `executor_error`.
- `test_process_ir_skill_loop::test_a_confirmed_wiring_unlocks_rewires…`:
  - The fixture's B was a dead end, so propose now completes C → B by itself.
  - B now also feeds a second output (`out_clean`, locked like the others), so the wiring step still has to change C's input.
  - All original assertions are kept.

## Gates (real numbers)
| Gate | Result |
|---|---|
| PG private template `agentos_v2_rf2_tmpl` (5434, `-n 0`): `test_process_ir_*.py`, `test_teach_compose_*.py`, `test_teach_lesson_api.py`, `test_guard_surfaces.py` | **1203 passed**, 0 failed |
| Neighbour suites (rf1's set + readers): `test_artifact_data`, `test_upload_data`, `test_v2_full_validate`, `test_v2_upload_access`, `test_sample_source_binding`, `test_intake_row_sample_heal`, `test_intake_zip_upload`, `test_draft_uploaded_samples`, `test_llm_json_schema_output`, `test_trial_runner`, `test_trial_sample_grounding`, `test_teach_recorded_v2_lane`, `test_teach_skill_loop_schema`, `test_column_flow_gate`, `test_column_flow_live_path`, `test_teach_rec_*` | **1131 passed, 1 failed**. The failure is `test_column_flow_gate::…test_shipped_templates_and_packs_carry_no_column_ops` (`workforce_seed/packs/hr-leave-request.json`, MCP fetch op). It is **pre-existing**: also red on a clean detached worktree at HEAD `e93b5b50` (worktree removed). Not touched here. |
| ui-v2 `vitest src/components/teach` | 30 files, **286 passed** |
| ui-v2 `npm run check:ts` | pass |
| ui-v2 `eslint --quiet teachPendingModel.ts` | clean |
| ruff on every changed `.py` | All checks passed |
| `lint-guardrails.sh --staged` (temp index; nothing staged in the repo) | ALL CLEAN, 0 BLOCK |
| `secret-scan.sh --staged` (temp index) | BLOCK 0, WARN 0, CLEAN |
| `make contracts-gen` | ok (py import / ts / rustfmt). Regenerated files = the committed diff. |
| DB cleanup | `agentos_v2_rf2_tmpl` and `agentos_flip_v2_rf2` dropped by exact name; none left |

LOC (budget 500):

| File | LOC |
|---|---|
| compile_rules | 500 |
| compile_dag | 499 |
| validate | 496 |
| clarify | 493 |
| compose | 472 |
| assemble | 465 |
| artifact_data | 466 |
| upload_data | 322 |
| derive | 310 |
| skill_correct | 256 |
| ir_edit | 310 |
| topic_router | 456 |
| chat_worker_v2 | 437 |

Tests:

| File | LOC | Budget |
|---|---|---|
| `test_teach_lesson_api` | 708 | 800 |
| `test_process_ir_skill_loop` | 587 | 800 |

## Offline effect (not a gate)
No recorded LLM responses were kept by k9b: the runs keep views, not prompts or answers. So no in-process student replay was possible. Instead:
- **K3** on the two recorded v3 lane IR dumps (`tcv3k9b/runs/lane-*.json`) through `rewire_streams`:

  | Lane | Before | After |
  |---|---|---|
  | `teach_recorded_generic` | dead end `stp_clean_ton_kho`; the reconcile read `src_ton_kho_file` | `stp_reconcile_ton_so` reads `stp_clean_ton_kho`; dead ends: none |
  | `teach_recorded` | unchanged (no dead end) | unchanged |

- **K1, K2, K4, K11**: each group's real-run shape is a test above.
  - K1: tc02 shape, map + "Gộp 3 file".
  - K2: "0007" / "200.50" through the real `POST /uploads` → lesson path.
  - K4: tc12 / tc17 compare = key, plus the real reconcile executor message.
  - K11: chatter turn + inverted re-extraction from the double.
- Kind numbers belong to the orchestrator's re-measure.

## Decisions (orchestrator → spec §Design)
- **AD-RF2-1 · lesson values are text, runs unchanged.**
  - The reader's text mode is an opt-in `dtype`, used only by `sample_rows`.
  - Runs, the trial and v1/v2 keep native inference.
  - k9b noted that real runs also strip leading-zero keys. That is a separate decision (OQ-RF2-1).
- **AD-RF2-2 · casts are in place.**
  - A `NUMCAP` column used as a number becomes a float column from that rule on: the report shows `900.0`, the student's `same()` and the golden diff compare numbers.
  - A column never used as a number keeps its text.
- **AD-RF2-3 · `unused_step_output` only when the IR has an output.** With no output, the last step is the flow's end, the same rule as `wiring_checks._dangling`.
- **AD-RF2-4 · rewire scope.**
  - The rewire runs only where a model wrote the reference: propose, and a corrected step or output.
  - A confirmed wiring (`wiring.confirm_*` → `ir_edit`) is never second-guessed.
  - A step is rewired only when it leads to an output.
- **AD-RF2-5 · K11 gate is grounding-based, not a word list.**
  - The only closed vocabulary used is the router's existing `YES ∪ NO`.
  - Known gap: an undo turn that removes a value and names nothing of it is kept unchanged. One case is "Em nói nhầm, không giới hạn số dòng nào cả". Tím then asks the teacher to say what to change.
- **AD-RF2-6 · `executor_error` is a contract value.** Its Portal copy is a generic line; the question quotes the executor's message (English op text, truncated to 300).

## Requests / OQ / debt
- **R-RF2-1 (orchestrator, kind):**
  - Deploy api + worker + ui-v2.
  - Re-measure T-26 v3 golden / held-out ×3, integrity (watch `noop_ir_changed` and hv3-22), and the v3 lanes.
  - **This was the last fix round**: per B's rule, no convergence ⇒ stop and bring B the analysis.
- **R-RF2-2 (docs owner):**
  - `docs/guide/user-guide.html` and `agentos-user-guide.html` should list the new pending reason «Chạy thử trên file mẫu, bước này báo lỗi».
  - New Tím lines: `UNCHANGED_VI`, plus the questions `unused_step_output` and `reconcile_compare_is_key`.
  - Not edited here: outside my files.
- **OQ-RF2-1 (B):** should RUNS also read uploads as text, with the same `NUMCAP` cast rule? K2 says real runs lose leading-zero keys too. This decides one reader policy for preview, lesson and run. I recommend yes, behind the same rule.
- **L-3 / AD-ORCH-6:**
  - On v3 an `api` source without a tool already gets the G-X acquire question (`compile_dag._ACQUIRE_QUESTION`).
  - The v3 lane lesson script (R-RF1-1, independent author) must answer it: device recording.
  - No extraction or prompt change was made (rules §0).
- **Debt (proposed ledger rows):**

  | Sev | Area | Item |
  |---|---|---|
  | P2 | K4 compare pairs | The IR `reconcile.compare_fields` holds single names, so "Số tiền ↔ Doanh thu chưa thuế" cannot be stated when value grounding finds no counterpart. A schema change is needed: compare pairs. |
  | P2 | K11 undo gap | AD-RF2-5. |
  | P2 | K10 | Output-column correction on kind is unverified: keep one session on the next run. |
  | P3 | K8 | Separator value on a map source (tc05): keep the IR on the next run. |
  | P3 | `error_reason` | "Names a column" reads the executor's message (the trial's own regex). A typed `ColumnMissing` exception in `operations` would remove the text read. |
  | P3 | pre-existing | `test_column_flow_gate` HR-leave pack (red on HEAD). |

## Files changed (uncommitted)

**Runtime** (`services/runtime/ai/process_ir/`):
`compile_dag.py`, `skill_test.py`, `sample_rows.py`, `compile_rules.py`, `derive.py`, `validate.py`, `assemble.py`, `clarify.py`, `ir_edit.py`, `ground_columns.py`, `dryrun.py`, `compose.py`, `enums.py`, `skill_correct.py`, `topic_router.py`

**Other runtime:**
- `services/runtime/ai/chat_worker_v2.py`
- `services/runtime/specs/{upload_data.py, artifact_data.py}`

**Contracts:**
- `contracts/schemas/process-ir.schema.json`
- `contracts/generated/{python/schemas.py, ts/schemas.ts, rust/schemas.rs}`

**Portal:** `services/ui-v2/src/components/teach/teachPendingModel.ts`

**Tests** (`services/tests/`):
`test_process_ir_{skill_loop, derive, ground_columns, ir_edit, schema, metrics}.py`, `test_teach_lesson_api.py`
