# teach-compose-v2 — Stage 6 done (integration s6i)

> Spec `docs/specs/teach-compose-v2.html` (approved 2026-10-22). Worktree `tmp/wt-golden`,
> branch `feat/v3-teach-compose-golden`. **Not committed.** Only `contracts/` is staged
> (`git add`, for `contracts-check`). No kind. Agent handoffs: `-stage-6-{e6,w6,x6,k6,g6,s6}.md`.

## Scope (T rows of Stage 6)

| T | Deliverable | Status | Evidence |
|---|---|---|---|
| T-18 | `explain.py` (+ `explain_frame.py`, `explain_fanin.py` split), `explain_copy.py` | ✅ module | 24 tests; mismatch red-when-reverted (e6); every file ≤ 500 |
| T-20 | `wiring.py` + `wiring_checks.py` (AD-W6-1 accepted) | ✅ module | 136 tests (+1 pending-store test) |
| T-21 | `exam.py` | ✅ module | 23 tests (+1 full-frame test) |
| T-31 | `context.py`, `extract.py`, `prompts.py` | ✅ module | 45 + 79 tests (v2 unchanged) |
| T-32 | `field_grounding.py` + `ir_field_ungrounded` question copy | ✅ module | 27 tests green after the patch |
| T-33 | `lesson_state.py` | ✅ module | 27 tests (PG) + re-propose test |

"✅ module" = code + tests + used by its sibling modules. The session doors (routes,
`skill_loop`, `exam.run`, `wiring.confirm` persistence) are **Stage 7/8** work (T-19/T-22, see
below). No Stage 6 row has a ❌ inside its own scope.

## Integration changes made here (root fixes; each test is red when reverted)

| # | Request | Change | Red-when-reverted |
|---|---|---|---|
| 1 | g6 R1 | `assemble._QUESTION_TEXT["ir_field_ungrounded"]` (g6's patch applied as written) | template removed ⇒ 2 red (`test_question_names_the_value`, `test_every_emitted_question_code_has_a_template`) |
| 2 | split under budget | `explain.py` 500 → **340** + `explain_frame.py` (83: `ROW`, `_Entry`, `Explained`, `attach_row_ids`, `row_input`, …) + `explain_fanin.py` (116: `FanInMixin` = concat/join/reconcile). Code moved verbatim. `explain` re-exports the same public names, and the monkeypatch seams (`ex._row_filter`, `ex._run_contract_trial`) still live in `explain.py`. The purity test covers all 4 files. `wiring.py` was already 480 (w6 split into `wiring_checks.py`); it is now 492 with `confirm_pending` | behaviour unchanged: the 24 explain tests are green |
| 3 | x6 R1 | Contract: optional `missing_columns: [string]` in `TeachSkillLoopExamResult`. `exam._done` always writes it (`[]` when none). `make contracts-gen` was run and `contracts-check` is OK | line removed ⇒ 2 red |
| 4 | x6 R2 | `dryrun.dry_run_full(dag, ir, samples, *, run_clock) -> FullDryRun(run, frames, node_elements)`: full element frames with no `FRAME_ROWS` cut. The exit-node logic moved here from `exam._Lineage._frames`. `exam` imports no private name from `dryrun` | test: 70 rows → 60 kept > 50, exam passes, AST check finds no `_`-name imported from dryrun |
| 5 | w6 R1 | Contract: `TeachSkillLoopLessonWiring.pending` = `TeachSkillLoopWiringPending \| null` `{source, assign: {id: TeachSkillLoopWiringInputs}, approvals: {id: TeachSkillLoopWiringApprovalTarget}, proposal_digest}` (closed, value maps registered in the schema test). New: `lesson_state.set_wiring_pending(loop, plan.state())`, `lesson_state.mark_wiring_confirmed(loop, digest)` (pure, validated), `wiring.confirm_pending(ir, loop, digest, **kw)` (nothing pending ⇒ `WIRING_STALE`) | test: store → confirm → mark → second confirm refused; a bad `source` is refused by the contract |
| 6 | s6 R2 | `compose.persist.build_patch` reads the **in-lock** blob. A writer whose state has no `loop` keeps the stored `process_ir.loop`, so propose and clarify can never drop a started lesson. `LOOP_KEY` now lives in `compose` (`lesson_state` re-exports it, which avoids an import cycle) | test `test_re_propose_after_a_lesson_started_keeps_the_lesson_state` (PG, through `/teach/{sid}/propose`): `KeyError: 'loop'` when reverted |

## Gates (run, real output)

- PG 5434, private template `agentos_v2_s6i_tmpl`, `-n 0`: `test_process_ir_*.py` +
  `test_teach_skill_loop_schema.py` = **909 passed, 0 failed** (68 s).
- `make contracts-check`: "contracts and generated clients are in sync". The TS generated
  types were typechecked by gen. ui-v2 copy was not touched, so the ui-v2 test was not run.
- `ruff check services/runtime/ai/process_ir/ services/tests/test_process_ir_*.py
  services/tests/test_teach_skill_loop_schema.py`: clean.
- `lint-guardrails.sh`: PASSED WITH WARNINGS, **0 BLOCK** (the earlier `explain.py` BLOCK is gone).
- grep `llm_service|complete_with_tool` in explain, explain_frame, explain_fanin, explain_copy, exam,
  context, field_grounding, lesson_state, refs, dryrun and wiring_checks = **0**. grep `teams_chat_store` in
  `process_ir/` = **0**.
- `secret-scan.sh` on every changed or new file I touched: BLOCK=0 WARN=0 INFO=0, CLEAN.
- DBs dropped by exact name: `agentos_flip_v2_s6i`, `agentos_v2_s6i_tmpl`. Remaining: none.

## Autonomous decisions (Stage 6)

- AD-E6-1…6, AD-W6-1…8 (**AD-W6-1 accepted**: `wiring_checks.py` stays a separate module),
  AD-X6-1…7, AD-K6-1…7, AD-G6-1…8, AD-S6-1…4. See the agent handoffs.
- **AD-S6I-1**: explain was split by responsibility: row primitives, fan-in mixin, and core
  (filter/derive/dedupe/aggregate/replay). The split is not by size alone.
- **AD-S6I-2**: `missing_columns` is always present in the stored ExamResult (`[]` when none),
  so a reader never has to tell "absent" from "none". The contract keeps it optional for old rows.
- **AD-S6I-3**: the pending wiring plan lives in `loop.wiring.pending` (T-29 contract). It does not
  live in a sibling `process_ir.wiring_pending`, because lesson state has one SoT (D-32).
  `proposal_digest` is mirrored there.
- **AD-S6I-4**: loop preservation is done in `compose.persist` (the one writer that rewrites
  `process_ir`), not in `propose_v2` alone, so clarify's recompose is covered too.

## Carry-overs to Stage 7/8 (not done here, by instruction)

- **T-19** `ir_edit.apply`:
  - apply edits in seq order;
  - normalise `steps` with `wiring_checks.order_steps` after `set_inputs` (w6 R2);
  - call `lesson_state.assert_locked_untouched(before, after, source=…)`;
  - on lock, write `loop.skills[id].element_digest` in the **same** `compose.persist` /
    `mutate_draft` save (s6 R1).
- **T-19** skill test:
  - prepare inputs with `explain.attach_row_ids` / `row_input`, and pass the same frames +
    `run_clock` to `explain_step` (e6 Q1);
  - `mismatch` ⇒ `explain_mismatch`;
  - a bare "giữ" answer to `ir_field_ungrounded` stays ungrounded (g6 R3).
- **Decision for B / spec (e6 Q2)**: hidden `__row` changes executor semantics for `dedupe` with
  no keys and for joins of > 3 inputs. Today both come back as `explain_mismatch` (fail-loud). The
  open choice is whether to run such skills once without `__row` for the verdict, with no reasons
  shown. Related: the "3-table" explain mismatch for N-way joins.
- **T-19 clarify v3**: use `context.assemble(skill_correct|rule_correct|skill_add)` and
  `ExtractionRun(context_kind=…)` (k6).
- **T-22** `exam.run(session, expected_upload_id, keys, *, tenant_id)`:
  - read the upload, then `field_grounding.exam_grounding` → `exam.grade`, then save
    `loop.exam` via `lesson_state.save`;
  - map refusals: `IR_UNGROUNDED` → 409, `EXAM_DAG_NOT_RUNNABLE` → 409/422,
    `EXAM_OUTPUT_AMBIGUOUS` → 422;
  - activation requires `loop.exam.result == "pass"` and
    `loop.exam.ir_digest == exam.ir_digest(ir)` (x6 R3).
- **T-22** `wiring.confirm(session, digest, *, expect_version, actor)`:
  1. `lesson_state.load`;
  2. `wiring.confirm_pending`;
  3. `ir_edit.apply` for each edit;
  4. `lesson_state.mark_wiring_confirmed`;
  5. one `mutate_draft(expect_version)`.

  `wiring.propose` callers must store `plan.state()` with `set_wiring_pending`. T-22 also does the
  v3 plan compose with `plan_budget=True` and maps `ContextBudgetExceeded.question` (k6).
- **T-33/T-34**: do not index plan-phase turns as `general` or with another skill's id (g6 R2).
  T-19 must clear the cursor/focus on skill removal (s6 debt).
- **T-28**: add `process_ir/wiring.py` to the rules §4.3 `json_schema_output=True` callers (w6 R3).
- Re-propose after a lesson has started is now **non-destructive** (loop kept). Whether a v3 lesson
  may re-propose at all, given that the IR is rebuilt and lock digests and turn indices may no
  longer fit, is a T-22 door decision.

## x6 R4 — golden v3 reconcile column names (assessed, fixtures NOT edited)

- **Finding:**
  - The reconcile executor emits `<field>_left` / `<field>_right`. The right compare column is
    bridge-renamed to the left name by `ground_columns.plan_reconcile`, so tc13 gives
    `Số tiền_left` / `Số tiền_right`.
  - It also emits `_match` ∈ `match|mismatch|missing_left|missing_right` (`operations/reconcile.py:77,121`).
  - Every reconcile case in **both** independent sets expects each side's original column name
    plus a `Kết quả` column with Vietnamese labels:
    - `cases_v3`: 8/23 cases (tc01, 02, 05, 12, 13, 15, 17, 20), with labels `khớp/lệch/thiếu bên …`;
    - `heldout_v3`: 4/24 cases (hv3-04, 13, 19, 21), with labels `Khớp/Lệch/Thiếu …` and an
      extra `Chênh lệch` column.
- **Verdict: an executor/IR presentation gap, not a fixture error.**
  - Two independent authors converge on the same teacher-vocabulary convention.
  - The spec's oracle is the teacher's expected result (R-23).
  - Today a taught IR can reach it only through a rule that names internal columns (`Số tiền_left`,
    `_match`) and English status values. Those columns are visible in the skill-test table but are
    not teacher language.
  - As a result the exam fails these 12 cases until such corrections happen. This is a likely T-26
    strict-pass loss.
- **For the orchestrator / B (Open Question):** a generic presentation step for reconcile output.
  It would map each side back to its own column name, name the status column, and give it labels the
  teacher stated: a reconcile `output` naming in the IR, plus compile-time rename/derive. That is a
  spec/contract change (§Design D-23/D-27) and needs B's approval. It is not done here.

## Consolidated debt (orchestrator → `docs/techdebt/TECHDEBT.md`)

| Sev | Area | Description | Source |
|---|---|---|---|
| P2 | runtime | Reconcile output names/labels are not in teacher vocabulary (see x6 R4). Golden v3: 12 cases at risk | s6i / x6 R4 |
| P3 | runtime | `explain*` imports private `compile_rules` helpers (`_Lowerer`, `_row_filter`, `_cast_rules`, `_lower_step`) and `trial_runner._run_contract_trial`; promote them to public names | e6 |
| P3 | runtime | `clarify.ops_between` lives in a module importing `LLMService`, so the field_grounding purity gate is textual only; give it a pure home | g6 |
| P3 | runtime | `field_grounding` matches date literals literally (`2026-01-31` vs `31/01/2026`); widen only from T-26 misses | g6 |
| P3 | runtime | `wiring._PHRASES` is a closed grammar vocabulary, and a skill named like a grammar word falls back to the LLM; widen from T-26 metrics | w6 |
| P3 | runtime | `exam._suspects` rebuilds per-element value sets per call; cache them for large expected files | x6 |
| P3 | runtime | `context.BUDGETS` are starting values; tune from `agentos_teach_context_tokens` after T-26 | k6 |
| P3 | runtime | `lesson_state.save` checks the cursor/focus refs only on write; T-19 must clear them on skill removal | s6 |
| P3 | runtime | `wiring.py` is at 492/500; the next addition must move the LLM fallback (`fallback_assign` + system prompt) out, e.g. to `prompts.py` | s6i |

## Files changed in this integration pass

`services/runtime/ai/process_ir/{assemble,compose,dryrun,exam,explain,lesson_state,wiring}.py`,
new `services/runtime/ai/process_ir/{explain_frame,explain_fanin}.py`,
`services/tests/test_process_ir_{explain,exam,wiring,compose}.py`,
`services/tests/test_teach_skill_loop_schema.py`, `contracts/schemas/teach-skill-loop.schema.json`
and `contracts/generated/{python,rust,ts}/schemas.*` (staged).
