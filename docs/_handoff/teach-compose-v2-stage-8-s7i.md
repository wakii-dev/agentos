# teach-compose-v2 — Stage 8 · s7i (orchestrator fix agent)

> 2026-10-23 · Worktree `tmp/wt-golden`. Nothing committed or staged. No kind.
> Inputs: `-stage-7-done.md` (s7i carry-overs), `-stage-7-l7.md` (R1/R1b), `-stage-7-p7.md` (R3),
> `-stage-7-s7.md` (OQ-S7-1), `-stage-6-x6.md` (R4).

## Files changed (all inside the s7i row)

| File | Change | LOC after |
|---|---|---|
| `process_ir/compile_rules.py` | l7 **R1** applied: keyless dedupe ⇒ keys = the stream's known header (explicit) | 495 |
| `process_ir/explain.py` | l7 **R1b** applied (replay schema from the visible columns); new `explain_notification(channel, recipients)` | 351 |
| `process_ir/explain_copy.py` | reason codes `notify_owner`, `notify_recipient`; `NOTIFY_OWNER="(người dạy)"`, `NOTIFY_COLUMNS=("Kênh","Người nhận")`, `OUTCOME_WORDS` (match→khớp, mismatch→lệch, missing_right→thiếu bên phải, missing_left→thiếu bên trái) | 289 |
| `process_ir/compile_dag.py` | `notification_recipients(note)` (one reading for the notify AND its test); `labelled_columns(labels, have, aliases)`; `_reconcile_aliases`; per-stream alias tracking; `report_frame(dag, output_id, frame)`; `CompiledDag.unmapped_columns` | 499 |
| `process_ir/skill_test.py` | Notification test = `Kênh \| Người nhận` table; Output test = `report_frame` (the report's own projection, labels) | 200 |
| `process_ir/exam.py` | grades `report_frame(...)` of the Output; `COLUMN_QUESTION`; `_full_run` returns `(completed, run, dag)` | 349 |
| `pages/TeachWorkflow.tsx` | mounts `<TeachLessonPanel>` above `<TeachDraftPanel>` (p7 R3) | 162 |
| tests | `test_process_ir_skill_loop.py` (+4, 1 tightened), `test_process_ir_exam.py` (+3, tc13 builder shared), `TeachWorkflow.activate.test.tsx` (+1) | 472 / 404 / — |

## 1 · l7 R1/R1b — keyless dedupe is now lockable

- I reviewed both patches and applied them unchanged. `schema.columns is None` keeps `key: None`, so there is no guess.
- The old test used to accept either outcome. I tightened it to pin `pass` with reasons.
- New test: a whole-row dedupe skill on a sample that has a repeat. Test → same `test_digest` twice → lock A, B, C → `locked`.
- **Red-when-reverted:**
  - reverting R1 alone ⇒ both tests RED;
  - reverting R1b alone ⇒ both tests RED.

## 2 · p7 R3 — panel mounted (INV-1)

- **Props:**
  - `sessionId = sessionId ?? state.sessionId`
  - `lesson = state.lesson` (reducer SoT, no `useState`)
  - `dispatch = teach.dispatch`, `onSay = teach.sendMessage`, `chatBusy = state.sending`
- **Non-v3 sessions:** the server returns 404, so the panel hides itself.
- **Test:** the page passes the props through, and `lesson` is the reducer's object.
- **Guides:** `user-guide.html` and `agentops-user-guide.html` already describe the panel (p7), so no copy changed.

## 3 · AD-ORCH-2 — notification test table (OQ-S7-1)

- **Rows:**
  - the first row is `[<channel label>, "(người dạy)"]`, the run owner, who is always notified (`compose_tail`);
  - then one row per address from `compile_dag.notification_recipients`. This is the same function the compiled notify uses for `extras`, so the test cannot drift from the run.
- **Channel label:** `CHANNEL_PHRASES[id][0]` (`fptchat` → `FPT Chat`).
- **Row fields:** outcome `added`, one reason per row (schema: ≥ 1 reason when not `explain_mismatch`), `rows_after` = number of rows.
- **Golden convention:** this matches `cases_v3` `notify(...)` (`FPT Chat`, `(người dạy)`) exactly.

## 4 · AD-ORCH-3 — the exam grades the Output's labels

- **Mapping rule** (`labelled_columns`, at compile time, per Output label, in order):
  1. the stream column of that exact name;
  2. else the ONE column a reconcile wrote for it. For each grounded pair `(left, right)`, `left` → `left_left` and `right` → `left_right`, because the right side is renamed to the left name before the merge. These aliases carry through later 1-input steps while the column still exists.
  3. else, when exactly one label is left and there is one unclaimed `_match`, that label is the status, worded with `OUTCOME_WORDS`.
- **Unmapped labels:**
  - If labels are left while an executor-named column (`*_left`, `*_right`, `_match`) is unclaimed ⇒ `CompiledDag.unmapped_columns[out_id]`.
  - The exam then returns `fail` with `match_pct=null`, `missing_columns`, suspects = the Output letter, and the typed question `COLUMN_QUESTION`: "Cột «…» trong kết quả mong đợi ứng với cột nào của bước cuối? (bước cuối có: …)". It never passes silently.
- **One path for what is graded:** the report spec carries `columns` = labels and `column_map` `{as, from}` (the existing executor feature, via `build_report_skill_for`). The exam and the Output skill test apply **the executor's own** `apply_column_map` (`compile_dag.report_frame`). What they grade is what the report writes.
- **Mutations** (`scratchpad/s7i/mut.py`): 6 of 6 RED with the intended test.
  - alias lookup off;
  - status residual off;
  - unmapped question off;
  - notify table off;
  - exam ignores the report projection;
  - aliases not carried from the reconcile.

### Golden v3 reconcile cases, offline (`scratchpad/s7i/golden_reconcile.py`)

- **Method:**
  - reconcile inputs = the case's expected outputs of the reconcile's input skills;
  - IR = 2 sources + the reconcile (keys, first compare, tolerance from `expect.executable`) + an Output whose columns = `expected_result.columns`;
  - graded by `exam.grade`.

| Set | Cases | Labels map, no missing column | Exam `pass` today | Exam `pass` with REQUEST R2 applied (scratch) |
|---|---|---|---|---|
| golden v3 | tc01, tc02, tc05, tc12, tc13, tc15, tc17, tc20 | **5/8** (tc01 tc02 tc13 tc15 tc20) | **0/8** — the only difference left is the `Kết quả` values (`match` vs `khớp`) | **5/8** (tc01 tc02 tc13 tc15 tc20 = 100 %) |
| held-out v3 | hv3-04, -13, -19, -21 | the compared columns map | 0/4 | 0/4 |

- **Held-out cases:** `Chênh lệch` + `Kết quả` ⇒ the typed column question (3 cases). hv3-19 is pending on its own column (`Cần`) in my synthetic IR.
- **Not runnable in my synthetic IR (product gaps, see OQ):**
  - tc12 and tc17 are presence-only reconciles with no compared field, and `compare_fields` has `minItems 1`;
  - tc05 compares "Phát sinh có | Phát sinh nợ" against one column.
- Before this change, all 8 lost every label column (`output_projection` dropped them) ⇒ `missing_columns` (x6 R4).

## Contracts touched

| Contract | Change |
|---|---|
| `TeachSkillLoopTestTable` | notification rows (outcome `added`); schema unchanged. Validated through the existing `view` schema tests. |
| `TeachSkillLoopExamResult` | unchanged |
| `ExamOutcome` | `question` can now also be `COLUMN_QUESTION` |
| `exam._full_run` (private) | returns 3 values; 2 tests updated |
| report op params | `column_map` `{as, from}` entries now appear for labelled reconcile columns. The executor already supports this; `projection_refs` counts them as produced. |
| `labelled_columns` | may return `{name, from, map}`. `map` is **inert today**: `_intake_build_parts._output_projection` keeps only `from`/`value`/`row_number`, so the exam and the run both see raw `_match` values. They are consistent, and the result is an honest fail. |

## Decisions

- **AD-S7I-1.** The notification owner row uses platform copy `(người dạy)`, not the user name. The test runs before activation, and the run owner is whoever runs it.
- **AD-S7I-2.** The status label is chosen only by elimination: exactly one label left, plus one `_match`. There is no word list such as "kết quả" or "trạng thái" (§0: no per-case vocabulary). Anything else ⇒ question.
- **AD-S7I-3.** The question fires only when an executor-named column is unclaimed. A label with no candidate keeps x6's behaviour: `missing_columns` → fail, so the student can add a skill.
- **AD-S7I-4.** The exam and the skill test grade through `report_frame` = the executor's `apply_column_map`, never a Python mirror.

## Tests (real numbers; PG 5434, private template `agentos_v2_s7i_tmpl`, `-n 0`)

- All `test_process_ir_*.py` + `test_teach_skill_loop_schema.py` + `test_guard_surfaces.py`: **1041 passed**, 0 failed.
- `test_llm_json_schema_output.py` + `test_teach_lesson_api.py` + `test_report_projection.py`: 45 passed.
- `test_teach_compose*.py` + `test_teach_rec_fin_question_gate.py`: 256 passed, **4 failed in `test_teach_compose_version.py`** (`'v3' == 'v2'`). That is a8's in-flight `version.py`, a file I did not touch. Not mine.
- **ui-v2:**
  - `npm run check:fe`: pass;
  - `npx vitest run`: **1326 passed** (150 files).
- **Other gates:**
  - `ruff` clean;
  - `lint-guardrails.sh` rc 0, BLOCK 0;
  - `secret-scan.sh` on my 10 files: CLEAN (INFO 1: the `congty.vn` test address).
- DBs dropped by exact name: `agentos_v2_s7i_tmpl`, `agentos_flip_v2_s7i` (none left).
- Context7: no new library; pandas `Series.map` was already in use — n/a.

## REQUESTS (orchestrator)

- **R1 (BLOCKING before merge — silent-wrong otherwise), `compose.py::_project_reports`:**
  - **Problem:** it re-projects report `columns` over the dry-run frame header and drops the labels that `column_map` builds. The exam would grade a report richer than the one `compose` ships.
  - **Patch:** `scratchpad/s7i/R-compose-report-labels.patch` (3 lines: keep `column_map` `as` names).
- **R2 (T-26 decisive: 0/8 → 5/8 golden reconcile), report status wording:**
  - **Patch:** `scratchpad/s7i/R-report-status-words.patch`.
    - `operations/_report_projection.py`: `{as, from, map}` words the values (unlisted value stays; `map` without `from` ⇒ OperationError);
    - `_intake_build_parts._output_projection`: passes `map` through.
  - **Wording:** `compile_dag` already emits `map` = `explain_copy.OUTCOME_WORDS`.
  - **Tests to add with it:** in `test_report_projection.py`.
  - **Note:** one line in the patch is about 101 chars; re-wrap it on apply.
- **R3 (T-27/T-28):** `verbalize.py` still lists Output columns via `output_projection`. The card text then omits labelled reconcile columns; switch it to `labelled_columns`.

## Debt / Open Questions (orchestrator → ledger / B)

| Sev | Item |
|---|---|
| OQ (B) | Answer path for `COLUMN_QUESTION`: the IR Output has only column names, so "Kết quả là cột trạng thái" cannot be stored. Options: an Output column `{name, from}` in the IR schema, or a teachable rename skill. Held-out `Chênh lệch` also needs a derive step whose expression can name `X_left`/`X_right` through the same aliases (today it is `column_missing`). |
| OQ (B) | Presence-only reconcile (tc12, tc17: no compared field) cannot be expressed: `compare_fields` has `minItems 1`. Neither can "either of two columns" (tc05). |
| P3 | `compile_dag.py` is at 499/500 LOC. The next addition must split, for example label mapping → its own module. |
