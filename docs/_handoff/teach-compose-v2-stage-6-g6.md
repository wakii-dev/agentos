# teach-compose-v2 — Stage 6 · T-32 (agent g6) — per-field evidence gate

> Spec `docs/specs/teach-compose-v2.html` R-32, D-34, §Tasks T-32. Worktree `tmp/wt-golden`,
> branch `feat/v3-teach-compose-golden`. Not committed, nothing staged. No kind.

## §13.1
- Component: **Validation + Security** (anti-invention). Module: `process_ir/field_grounding.py` (new).
- Files written (= Stage 6 row g6): `services/runtime/ai/process_ir/field_grounding.py` (466 LOC),
  `services/tests/test_process_ir_field_grounding.py` (384 LOC). Nothing else touched.
- Template read: `assemble._ground_evidence` (element-level evidence), `refs.py` + `test_process_ir_refs.py` (style).
- Reused (grep-pinned by a test): `validate.locate`, `validate.turn_parts` (instruction/data split = `_text_provenance`),
  `business_checks.read_amounts`, `assemble._cell_ok`, `assemble.attach_questions` (question id + copy owner),
  `clarify.ops_between` (element changed?), `governance._channel_in` + `CHANNEL_PHRASES`, `metrics.record_ungrounded_field`.

## API (for T-19 / T-21 / T-22 / T-35)
```python
fg.ground_edit(before_ir, after_ir, *, turns, turn_index, samples, target,
               source="teacher_turn") -> GroundedEdit(ir, grounding, questions)   # NamedTuple
fg.audit(ir, *, turns, turn_index, samples, stage=None) -> [UngroundedLeaf(element_id, path, leaf, value)]
fg.demote(ir, leaves) -> (ir', questions)            # plan → skills: leaves set null + questions
fg.exam_grounding(ir, *, turns, turn_index, samples) -> {"value_leaves": n, "ungrounded": 0}
    # raises fg.IrUngroundedError(.code == "IR_UNGROUNDED", .leaves) ⇒ T-22 maps to 409
fg.allowed_turns(element, turn_index) -> [turn]       # turns that may ground this element
fg.value_evidence(key, value, turns_allowed, *, turns, samples) -> {by:turn,turn}|{by:cell,file,row,column}|None
```
- `grounding` items validate against `TeachSkillLoopGrounding` (test); paths are JSON Pointers in the IR.
- `questions` = `ProcessIrQuestion` dicts, ONE per element, id `q_<eid>_ir_field_ungrounded`,
  reason `ir_field_ungrounded`, detail `values` = the dropped values shown `«5.000»`.
- `ExamResult.grounding` = return of `exam_grounding` (or `{value_leaves, ungrounded: len(audit)}`).

## Decisions (AD-G6-*)
1. **Leaf classes by property name, total over the 3 contracts** (test walks every schema property): value =
   `lit` (non-bool; list items each), `days`, `tolerance`, map `values`/`expected_parts`, param `default`/`min`/`max`/`enum_values`,
   `recipients`, `approver`, `channel`, output `name`; ref = column/element/file/param refs (`by: enum` when in the data
   vocabulary) and declared names `as`/`to`/`key` (`by: schema`); structure = kinds/operators/`keep`/`how`/normalizers/booleans
   (`by: schema`). Unknown scalar key ⇒ **value** (fail-closed). Display labels (`name` of source/step, param `label`) not gated.
2. `default.relative` (e.g. `M-1:SOM`) = **structure**: governance rule G derives it from the period grammar on the
   instruction text; a literal-span check could never match it.
3. Allowed turns = turns indexed to the element ∪ its own evidence turns, minus turns indexed to another skill or with
   route `general`/`ambiguous` (literal D-34). Unindexed plan turns count via evidence.
4. Number matching: `read_amounts` (units/grouping, percent ÷100) else whole-token match of the number forms
   (`5000`, `5.000`, `5,000`); sign ignored (said in words: "7 ngày trước"). Strings: `locate` + whole-token boundary.
   Only the instruction part of a turn (pasted data never grounds, D-15). Channel: its registry phrase in the turn.
5. Revert vs null: inside a list item (rule row step, list literal) revert only if the item is unchanged apart from this
   leaf; else (new node at an old index, new element) ⇒ `null`. Outside lists: path existed ⇒ revert.
6. A value the element already held before the edit (moved, not new) is kept without a grounding entry — `audit` stays its gate.
7. A ref outside the vocabulary is NOT reverted here — `validate_ir` already asks (`column_missing`/`dangling_reference`): one owner.
8. Extra kw `source` (ground_edit) / `stage` (audit) only feed the `agentos_teach_ungrounded_field_total` labels; `demote` /
   `exam_grounding` / `IrUngroundedError` are the two call sites D-34 names (plan exit, exam) so T-22 does not re-implement them.

## Tests (PG 5434, private template `agentos_v2_g6_tmpl`, `-n 0`)
- `test_process_ir_field_grounding.py`: **26 passed, 1 failed** — the failure is `test_question_names_the_value`, red
  until REQUEST R1 is applied (verified: with R1 applied in a scratch copy, field_grounding + derive = **45 passed**).
- `test_process_ir_*.py` (whole set, worktree as is): **600 passed, 3 failed**:
  `test_process_ir_derive.py::test_every_emitted_question_code_has_a_template` + my `test_question_names_the_value`
  (both = R1), `test_process_ir_exam.py::test_ir_digest_ignores_review_and_tracks_every_other_change` (x6's in-progress
  `exam.py`; does not import field_grounding — not mine).
- Red-when-removed (mutants via a pytest plugin, not committed): gate off ⇒ 17 red; trap rule off ⇒ 4 red; cell check off ⇒ 14 red;
  token boundary off ⇒ 2 red; revert/null rule off ⇒ 2 red.
- Gates: grep `llm_service|complete_with_tool|teams_chat_store` in field_grounding.py = 0; ruff clean; secret-scan CLEAN;
  `lint-guardrails.sh` BLOCK only on `process_ir/explain.py` (598 > 500, e6's file) — none on mine. DBs dropped by exact name
  (`agentos_v2_g6_tmpl`, `agentos_flip_v2_g6`). Context7: no new library (n/a).

## REQUESTS (orchestrator)
- **R1 (needed for green) — question copy in `assemble._QUESTION_TEXT`** (the one copy owner, D-15; c5b said it is T-32's
  but assemble.py is not in my files). Patch (`git apply --check` OK on the worktree, not applied):
  `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/g6/T-32-question-template.patch`
  — adds `"ir_field_ungrounded": "Ở «{name}», em chưa thấy anh/chị nói {values} — anh/chị giữ giá trị này hay sửa lại?
  (nhắc lại đúng giá trị giúp em)"`. Then rerun `test_process_ir_field_grounding.py test_process_ir_derive.py`.
- **R2 (T-33/T-34)**: do not index plan-phase turns as `general`/with other skills' ids — that would disqualify plan
  evidence at `audit(stage="plan_exit")` (AD-G6-3).
- **R3 (T-19)**: a bare "giữ" answer to an `ir_field_ungrounded` question carries no value ⇒ still ungrounded; the loop should
  ask the teacher to restate the value (the copy says so) — do not add a bypass.

## Debt (orchestrator → ledger)
- P3: date literals are matched literally (`2026-01-31` vs said `31/01/2026` ⇒ question). Widen only from T-26 misses (measured).
- P3: `clarify.ops_between` lives in a module that imports `LLMService`; importing assemble + governance +
  business_checks + metrics already loads `llm_service` transitively (checked via `sys.modules`), so the grep gate is textual only. A pure home for `ops_between`/`_canon` would let an import-purity test exist.
