# teach-recorded-workflow-e2e — golden round 6 · R6a (Validation → repair)

Agent: teach_r6a · Date: 2026-10-22 · No deploy / no golden run (orchestrator measures).

## §13.3 write-up (group R-A, R5 §7)
- **Failure:** tc01 (both cleaning rules), tc06 (the filter) — the analyzer emitted a transform/detect op with a
  verified quote but no `rule` / `params_sketch` ⇒ the gate held it (`rule_missing`) ⇒ `clean_*` slots unmatched.
- **Root (layer · file):** Validation → repair loop. `job_analyzer.analyze_requirement` ran its ONE repair turn
  only on `output_problems` (JSON-schema violations). The op grounding gate (`_op_grounding.ground_operations`,
  applied later in `ground_analysis`) is a second validator of the same output, but its findings never reached
  the repair turn, so the model was never told that a quoted rule omitted its evidence.
- **Why not caught before:** `_OUTPUT_SCHEMA` deliberately relaxes `rule` (so slips are never a 503), and no
  test pinned "a quoted op missing its rule ⇒ the model is asked once".

## Fix (once, generic tier, existing mechanism)
- `_job_analyzer_repair.gate_problems(analysis, text)` (new, public): calls the gate as a library
  (`ground_operations({"detailed_operations": [op]}, text)` per op — without a prior turn the gate judges each op
  independently, same call shape as the final gate) and lists only the **missing-field** issues of QUOTED rule ops,
  located in schema words exactly like schema problems:
  `rule_missing` → `/detailed_operations/i: missing required 'rule'`; `column_missing` / `operator_missing` /
  `value_missing` → `/detailed_operations/i/rule: missing required 'columns' | 'operator' | 'values'`.
  Never the model's value. Not listed: dropped ops (no quote in the person's words), grounded ops, ops where the
  model set `open_question`, and content issues `column_unknown` / `value_not_literal` (R-9: the person answers).
- `job_analyzer.analyze_requirement`: `problems = schema_problems + gate_problems(view, text)` → the SAME
  `repair_prompt` (existing listing format, no new prose), the SAME single `_call_llm` at
  `ANALYSIS_TEMPERATURE` (0, R4c). The gate view is unredacted when strict redaction produced a token map
  (quotes are checked against the person's original words, like the final gate). The final `ground_analysis`
  re-judges the repaired output — still ungrounded ⇒ `rule_questions` as before.
- Guard: a schema-valid first answer is never replaced by a schema-invalid repair (a gate-only repair must not
  turn held questions into `INVALID_ANALYSIS_OUTPUT`); event `analysis_repair: repaired output invalid — kept first`.
  When the first answer was schema-invalid the old behaviour (take the repair, validator decides) is unchanged.

## Autonomous decisions
1. Repairable codes = the four `*_missing` codes (omitted fields, the analogue of schema `required`); the brief
   named `rule_missing` / `column_missing` — `operator_missing` / `value_missing` are the same class for a compare
   rule. Content codes are excluded on purpose (asking the model to replace a column/value the person never wrote
   invites invention; the gate would hold it anyway).
2. An op with a model-raised `open_question` is not repaired (the model already judged it vague → person).
3. Repair prompt header text unchanged ("output-schema validator") to avoid prompt-text drift; gate problems are
   phrased as schema-path `missing required` lines so they fit it.

## Files changed
- `services/runtime/ai/_job_analyzer_repair.py` (+`gate_problems`, `_GATE_MISSING`; 109 LOC)
- `services/runtime/ai/job_analyzer.py` (gate problems into the repair turn, keep-first guard, `_schema_problems`; 465 LOC)
- `services/tests/test_teach_rec_r6a_gate_repair.py` (new, 6 tests)
- `services/tests/test_teach_rec_r2y_grounding.py` — **edited existing test** (module I own changed behaviour):
  `test_analyzer_drops_unasked_ops_and_asks_vague_rules` asserted 1 LLM call; its quoted rule
  `{"columns": []}` now gets the one repair turn ⇒ 2 calls (fake repeats itself ⇒ still held, rest unchanged).
- `_job_analyzer_output.py` not touched. `_op_grounding.py` / `_analysis_grounding.py` not touched.

## Contract
- `gate_problems(analysis: Any, text: str) -> list[str]` — deterministic, pure; `[]` when nothing to complete.
- Analyzer result shape unchanged. New possible security event string (above).

## Tests (PG :5434, `-n 0`, worker `teach_r6a`)
- New: 6 passed. Red-when-reverted: dropping `+ gate_problems(...)` ⇒ 3 fail; dropping the keep-first guard ⇒ 1 fail.
- Regression: every test file referencing job_analyzer / _job_analyzer_repair / _job_analyzer_output /
  analyze_requirement + all `test_teach_rec*.py` (64 files): **925 passed** after the r2y update
  (before the update: 924 passed, 1 failed = the r2y call-count assertion above). ruff clean.

## Residual / notes for the orchestrator
- One extra LLM call per analysis that has a quoted-but-incomplete rule op (bounded: still exactly one repair).
- If the endpoint returns the same sketch-less op on repair (greedy decoding often repeats), the case stays a
  `rule_question` — expected per R-9; measure with ≥ 2 golden runs (R5 group V).
- No debt opened. Context7: no external library API used (jsonschema usage unchanged).
