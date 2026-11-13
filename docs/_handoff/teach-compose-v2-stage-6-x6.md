# teach-compose-v2 — Stage 6 · T-21 (agent x6) — final exam

> Spec `docs/specs/teach-compose-v2.html` R-23, D-27, D-29 (ExamResult), D-34 (grounding), §Tasks
> T-21. Worktree `tmp/wt-golden`, branch `feat/v3-teach-compose-golden`. Nothing committed, nothing
> staged. No kind.

## Files (all inside FILES TO WRITE)

| File | Change |
|---|---|
| `services/runtime/ai/process_ir/exam.py` | **new**, 353 LOC. Pure, no LLM, no chat, no I/O |
| `services/tests/test_process_ir_exam.py` | **new**, 22 tests (327 LOC) |

## Location / canonical paths (§13.1)

Harness component: **Validation**. Reused paths, nothing re-implemented:
`assemble.upgrade_ir` (letters) → `derive.derive_ir` + `ground_columns.source_frames` (the same
sample binding compose uses) → `compile_dag.compile_ir` (the one compiler) → `dryrun._Run` (the
same executor path as every skill test) → `_intake_golden.compute_golden_diff`, imported lazily as
`_intake_full_validate` does. `compile_dag.output_projection` handles the Output's columns.
`trial_graph.is_pending_node` detects pending nodes. `metrics.record_exam` counts the verdict.
Key and value folding uses the diff engine's own `_norm_cell` / `_resolve_keys`, so the lineage
matches cells exactly as the diff does.

## API (Python, for T-19 skill_loop / T-22 routes)

```python
exam.grade(ir, samples, expected, *, keys, grounding, run_clock,
           output_id=None, tolerance=None) -> ExamOutcome
    # ir        : the session IR (any readable version; read as 2.1)
    # samples   : compose.session_samples(session)  -> [{file, columns, rows}]
    # expected  : {columns, rows} (the caller reads the POST /uploads file) or a DataFrame
    # keys      : the teacher's key columns ([] -> key_error + KEY_QUESTION)
    # grounding : field_grounding.audit counts {value_leaves:int>=0, ungrounded:int>=0}
    # run_clock : the frozen clock (trial_runner.trial_clock / compose.run_now)
ExamOutcome(result: dict  # == TeachSkillLoopExamResult (validated in tests)
            missing_columns: tuple[str, ...], question: str | None, terminal: element_id)
exam.ir_digest(ir) -> str   # sha256 canonical JSON of the IR read as 2.1, `review` dropped (D-22)
exam.ExamRefused(code, detail, element_ids)   # no verdict, no metric
    codes: "IR_UNGROUNDED" (LessonErrorCode) | exam.DAG_NOT_RUNNABLE | exam.OUTPUT_AMBIGUOUS
exam.KEY_QUESTION == "Cột nào xác định một dòng?"
```

Verdicts: `pass` means 100 % match, no missing or extra row, no differing cell, every expected
column present, no key problem. `key_error` means one of: no key, a key column absent on a side,
an unreadable expected file, or a key that does not identify one row. `fail` covers everything
else. Suspects are skill letters in IR order.

## Autonomous decisions

- **AD-X6-1 (the T-17a risk):** an expected column that the actual result lacks, compared after
  accent and case folding with key columns excluded, **fails by name** (`missing_columns`). This
  is handled at the exam layer and `compute_golden_diff` is not changed. The actual frame is
  padded with empty cells for those columns, so every non-empty expected value shows in
  `value_differs` with `col` set to the missing name and `actual: null`. The Portal therefore sees
  the column even without a contract change. The verdict is forced to `fail` even when the
  expected column is blank, so `match_pct` can be 100 with `fail`; a test pins this.
- **AD-X6-2 Suspects by lineage on the full dry-run frames:**
  - differing cell: the nearest element, walking upstream from the terminal, where that value
    first appears in that column. A value passed through unchanged is attributed to the skill
    that wrote it, not to the last skill.
  - missing column: the skill that produced the terminal frame. If the stream had the column and
    the Output projection dropped it, the suspect is the Output.
  - missing row: the skill whose input still had the key and whose output lost it.
  - extra row: the nearest `clean` step on the key's path that removed rows; otherwise the skill
    that introduced the key.

  Rows go beyond the contract wording ("each differing column"). The cost is small and the
  student and teacher need it for `rows_missing` and `rows_extra`. Flagged here for review.
- **AD-X6-3 Duplicate key** (the diff's `key_warning`) ⇒ `key_error` + `KEY_QUESTION`. The diff
  keeps only the first row per key, and that could hide a missing row.
- **AD-X6-4 Tolerance:** `EXACT_TOLERANCE = 1e-9`. This is "0" in D-27 and only absorbs float
  representation. A tolerance the IR declares is passed in by the caller. The diff's default of
  0.01 is not used.
- **AD-X6-5 Refusals instead of verdicts:**
  - a pending node, or a full-run node whose result is not `pass` (D-27: "không pending"), gives
    `DAG_NOT_RUNNABLE` with the element ids;
  - `grounding.ungrounded > 0` gives `IR_UNGROUNDED` (defence in depth behind T-22's audit; a
    stored result always carries `ungrounded: 0`, as the schema says);
  - more than one Output without `output_id`, or no Output and no single last step, gives
    `OUTPUT_AMBIGUOUS`.

  No metric is recorded for a refusal.
- **AD-X6-6 Terminal frame:** the stream feeding the Output, projected by `Output.columns`. With
  no Output, the single step nothing consumes.
- **AD-X6-7** `exam.py` owns `ir_digest` (D-22 names it but no module had it). T-19, T-22 and T-33
  should import it, not re-derive it.

## Tests (PG 5434, private template `agentos_v2_x6_tmpl`, `-n 0`)

- `test_process_ir_exam.py`: **22 passed** (4.2 s). Covered:
  - pass (schema-validated);
  - a differing column names the aggregate;
  - a differing pass-through value names the source;
  - a missing row names the dropping rule;
  - an extra row names the row rule;
  - a missing column, named, including a blank one;
  - an Output projection drop names the Output;
  - **golden v3 tc13**: raw `compute_golden_diff` gives 100 % on the keys alone, while the exam
    fails on {Số tiền, Doanh thu chưa thuế, Kết quả} with suspect D;
  - no key, or a blank key, asks the question;
  - a key absent on a side, a non-unique key, an unreadable expected file;
  - each refusal (ungrounded, invalid grounding, pending, failing node, two outputs and
    `output_id`);
  - the digest ignores `review`;
  - byte-identical repeat runs;
  - the metric per verdict;
  - an AST purity check (no llm, gateway, complete_with_tool, teams_chat_store, psycopg or httpx).
- **Red when reverted**: 11 mutations of `exam.py` were applied one at a time and restored, and
  each turned ≥1 test red:
  - no padding and no forced fail ⇒ 4 red;
  - only the forced fail removed ⇒ 1;
  - no key question ⇒ 3;
  - duplicate key ignored ⇒ 1;
  - suspect = terminal ⇒ 1;
  - no dropper ⇒ 1;
  - no row rule for extra rows ⇒ 1;
  - ungrounded not refused ⇒ 1;
  - pending not refused ⇒ 1;
  - failing dry-run not refused ⇒ 1;
  - `review` kept in the digest ⇒ 1.
- `test_process_ir_*.py` + `test_teach_skill_loop_schema.py`: **744 passed, 2 failed**. Neither
  failure is mine:
  - `test_process_ir_derive.py::test_every_emitted_question_code_has_a_template`
    (`{'ir_field_ungrounded'}` has no template);
  - `test_process_ir_field_grounding.py::test_question_names_the_value`.

  Both relate to T-32 (g6, running in parallel; c5b said the `ir_field_ungrounded` question text is
  T-32's). `exam.py` emits no question code.
- `grep -n "llm_service\|complete_with_tool" process_ir/exam.py` returns 0. `grep teams_chat_store`
  returns 0. `ruff` is clean and every line is ≤ 100 chars.
- `lint-guardrails.sh`: no line mentions exam. The one BLOCK is `explain.py` at 598 LOC (e6's
  file, in progress).
- `secret-scan.sh` on my 2 files: BLOCK=0 WARN=0 INFO=0, CLEAN.
- Dropped by exact name: `agentos_v2_x6_tmpl`, `agentos_flip_v2_x6`. Remaining: [].
- Context7: no new library. `pandas` (`assign`, `itertuples`, `iterrows`) and `jsonschema`
  `Draft202012Validator` + `referencing.Registry` (the sibling-test pattern; the deprecated
  `RefResolver` is not used) — not looked up, `unverified`.

## REQUESTS (orchestrator)

- **R1 (contract, T-22/T-23, optional):** add `missing_columns: [string]` (optional) to
  `TeachSkillLoopExamResult`, so the Portal can show "thiếu cột X" as a line of its own. Until
  then the padded `value_differs` carry the column name. `ExamOutcome.missing_columns` already
  holds it.
- **R2 (dryrun.py owner):** `exam.py` uses `dryrun._Run` (package-private) to read the **full**
  frames. `DryRun.frames` keeps only `FRAME_ROWS = 50` rows, which would make rows beyond 50 look
  missing. A public option such as `dry_run(..., keep_frames=True)` would remove the private use.
- **R3 (T-19/T-22):** the session-level `exam.run(session, expected_upload_id, keys, *, tenant_id)
  -> LoopView` from D-29 is a composition over `grade`. It needs three things T-21 cannot do: read
  the upload, write `loop.exam` with `lesson_state.save`, and build `skill_loop.view`. It belongs
  to T-19/T-22, which should map `ExamRefused.code` as follows:
  - `IR_UNGROUNDED` → 409;
  - `EXAM_DAG_NOT_RUNNABLE` → 409 or 422, naming the letters;
  - `EXAM_OUTPUT_AMBIGUOUS` → 422, offering the outputs.

  Activation checks `loop.exam.result == "pass"` and `loop.exam.ir_digest == exam.ir_digest(ir)`.
- **R4 (T-26 risk, report to B if it shows):** in golden v3 tc13, the reconcile executor emits
  `Số tiền_left`, `Số tiền_right` and `_match`. The expected result (author A3) uses `Số tiền`,
  `Doanh thu chưa thuế` and `Kết quả`. The exam now correctly fails until the taught IR produces
  those columns through rename/derive skills, so the student must be able to add them
  (`add_missing` / `columns_wrong` corrections). If no taught path can produce them, cases like
  this cannot pass. This was found while testing, not measured across the set.

## Debt (orchestrator → ledger)

- P3: `exam._suspects` walks lineage with Python sets per call. This is fine for sample sizes. For
  large expected files, cache the per-element value sets once per exam.
- P3: `dryrun._Run` private use (see R2).
