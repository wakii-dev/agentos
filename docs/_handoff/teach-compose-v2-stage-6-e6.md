# teach-compose-v2 — Stage 6 · T-18 (agent e6) — per-row reasons + reconciliation + copy

> Spec `docs/specs/teach-compose-v2.html` R-18, R-19, D-23 (+ D-21, D-28, D-29 shapes).
> Worktree `tmp/wt-golden`, branch `feat/v3-teach-compose-golden`. Not committed. No kind.

## Files changed (exactly the e6 row)

| File | Change | LOC |
|---|---|---|
| `services/runtime/ai/process_ir/explain.py` | **new** — reasons from the executor + đối chiếu | 500 |
| `services/runtime/ai/process_ir/explain_copy.py` | **new** — the ONLY reason copy (vi-VN numbers, currency only from evidence) | 276 |
| `services/tests/test_process_ir_explain.py` | **new** — 24 cases | ~400 |

## Location / canonical path (§13.1)

Harness component: **Validation** (+ Context for the copy). Canonical paths reused, no second path:
- leaf / expression lowering = `compile_rules._row_filter`, `_Lowerer`, `_cast_rules`, `_lower_step`
  (the same lowering `compile_rule_ir` uses; `_lower_step` is called directly so a replay does
  NOT bump `agentos_teach_ir_rule_compile_total`);
- every evaluation runs through `trial_runner._run_contract_trial` (interpreter → registered ops →
  `conditions_mask` / `expr_engine` predicate / derive; `run_date` bound from the frozen
  `run_clock`), the same path `dryrun.dry_run` uses;
- join key equality = executor `_key_normalize.normalize_key_value`;
- currency unit = `business_checks._AMOUNT_RE` (AD-T5-5), only `đ/đồng/vnđ/vnd`.

## Contract (for T-19 `skill_loop.test`, T-23 Portal)

```python
explain.ROW = "__row"                      # hidden 1-based sample row (D-23)
explain.EXPLAIN_MAX_ROWS = 100             # documented constant; beyond ⇒ cut + truncated=True
explain.attach_row_ids(sample_df) -> df    # strict: a real "__row*" column ⇒ ExplainError
explain.row_input(upstream_output) -> df   # keeps __row, drops __row_x/_y/_left/_right, numbers a created table
explain.explain_step(step, spec, inputs, output, *, run_clock, labels=None) -> Explained
    # step   = IR step element; spec = its compiled skill spec (dag.skill_specs[skill_id == step.id])
    # inputs = {spec input name: frame WITH __row}  (same frames the test run used)
    # output = the executor's real first output of THAT run (same run_clock)
    # labels = {spec input name: skill name} for the copy (default: the input name)
explain.explain_rows(frame, "source_row" | "output_row") -> Explained   # Source / Output skills (D-21)
Explained = {columns, rows, truncated, mismatch: bool, detail: str}; .table() -> TeachSkillLoopTestTable
row = {row: int≥1, outcome: RowOutcome, cells: [Cell] (order of columns), reasons: [RowReason]}
RowReason = {code, text, values}  # built by explain_copy.reason(code, values)
```
- `mismatch=True` ⇒ T-19 sets `SkillTest.result = "explain_mismatch"` (reasons are `[]`, rows =
  the real output by position, `detail` names the cause). `columns` never contain hidden
  `__row*` columns. Table validated against `TeachSkillLoopTestTable` (test).
- Reason codes (`explain_copy.CODES`): `filter_cmp, filter_test, derived, renamed, normalized,
  unchanged, columns_selected, dedupe_unique, dedupe_kept, duplicate_of, group, joined,
  join_no_match, concat_row, reconcile_match, reconcile_diff, reconcile_only_left,
  reconcile_only_right, source_row, output_row`. Copy helpers also: `lead_in(n)`
  ("Em thử trên n dòng mẫu:"), `truncated_note(shown, total)`, `number`, `value`, `cell`.

## Đối chiếu (what makes it explain_mismatch)

1. filter: each leaf alone (compiler + executor) → leaf masks; and/or/not combined must equal the
   rows the executor kept; minimal reason: `and` false ⇒ first false leaf (IR order), `or` true ⇒
   every true leaf, `and` true / `or` false ⇒ every leaf, `not` ⇒ the leaf as it is on the row;
2. dedupe: keep first/last per key (executor `strategy`) must equal the kept rows;
3. aggregate: group keys must equal the executor's groups (dropna=False);
4. join: every output row's origins (`__row_x/__row_y/__row`) must exist and share one normalized
   key; a 2-input row with a matching key that is missing from the output ⇒ mismatch;
5. reconcile: status recomputed with the executor's rule (`|l − r| > tolerance`, text `!=`, side
   presence) must equal `_match` per row;
6. concat: output `__row` order must equal the inputs in order;
7. the step replayed rule step by rule step must equal `output` (header + every cell).

## Tests (real numbers, PG 5434, private template `agentos_v2_e6_tmpl`, `-n 0`)

- `test_process_ir_explain.py`: **24 passed** (4.9 s). Every D-23 kind: and / or / not / test leaf,
  `run_date`, derive (`Giờ tăng ca = max(215 − 208, 0) = 7`), rename+normalize+select, dedupe
  first/last, aggregate, filter→aggregate, join inner (+ rows left out), reconcile
  match/mismatch/missing_left/missing_right, concat; contract validation; truncation; purity.
- Red-when-reverted (checked by disabling each check in a copy, then restored, `cmp` OK):
  final replay compare off ⇒ 3 red; filter leaf check off ⇒ 1 red; reconcile status check off ⇒ 1 red.
- `test_process_ir_*.py`: **761 passed, 2 failed** — both foreign to T-18 and in g6's in-progress
  T-32 (`test_process_ir_field_grounding.py::test_question_names_the_value`,
  `test_process_ir_derive.py::test_every_emitted_question_code_has_a_template` → missing
  `_QUESTION_TEXT["ir_field_ungrounded"]`, T-32's per stage-5b R1).
- grep `llm_service|complete_with_tool` in explain/explain_copy = 0; `teams_chat_store` = 0 (also an
  AST import test). `ruff` clean; all lines ≤ 100 chars; `lint-guardrails.sh` rc 0, 0 BLOCK;
  `secret-scan.sh` on my 3 files CLEAN. DBs dropped by exact name: `agentos_flip_v2_e6`,
  `agentos_v2_e6_tmpl`. Context7: no new library (pandas API in use unchanged) — n/a.

## Autonomous decisions

- **AD-E6-1** Reasons are RECONCILED by replaying the step row step by row step through the
  executor and comparing the replay with the real output — so intermediate frames of a
  multi-step rule (filter → derive → aggregate) explain each row step, and any drift is fail-loud.
- **AD-E6-2** `explain_step` records no metric: the caller (T-19) records the one skill-test
  result (`record_skill_test`) incl. `explain_mismatch`, so nothing is double-counted.
- **AD-E6-3** Currency suffix only for units `đ/đồng/vnđ/vnd` in the step's own evidence quotes,
  applied to a comparison whose numeric literal (or the reconcile tolerance) equals that amount;
  `k`/`triệu` alone are magnitudes, never a currency.
- **AD-E6-4** Row numbers: a kept/dropped row = its `__row`; a created row (group, join/reconcile
  pair, concat) = 1-based position in the fan-in output (for join/reconcile followed by a rule,
  the position before the rule). Rows a join left out are shown `dropped` with `join_no_match`.
- **AD-E6-5** Table cells of a dropped row are read from the frame it was dropped from, in the
  output's columns (absent column ⇒ null). Order: single-input = sample order; created rows first
  (output order), then dropped rows by row number.
- **AD-E6-6** `KeyError`/`IndexError` while explaining ⇒ withheld as `explain_mismatch` (named in
  `detail`), never a crash and never a partial reason set.

## REQUESTS (orchestrator)

- **Q1 (T-19)** Use `attach_row_ids` for source sample frames and `row_input` for an upstream
  skill's output before running a skill test; pass the SAME frames + `run_clock` to `explain_step`.
- **Q2 (T-19 / spec note)** Hidden `__row` changes executor semantics in two edge cases, which
  `explain_step` reports as `explain_mismatch` (fail-loud, not silent): a `dedupe` with NO keys
  (the executor then compares `__row` too, so no row is a duplicate), and a join of > 3 inputs
  (pandas suffix collision on `__row`). Decide whether T-19 runs such a skill once without
  `__row` for the verdict (and shows no reasons) — out of T-18 scope.

## Debt (orchestrator → ledger)

- P3: `explain.py` is at the 500-LOC budget; the next addition must split the fan-in part
  (concat / join / reconcile) into its own module.
- P3: `explain.py` imports private helpers of `compile_rules` (`_Lowerer`, `_row_filter`,
  `_cast_rules`, `_lower_step`) and `trial_runner._run_contract_trial` (same as `dryrun.py`);
  promote them to public names in a later batch.
