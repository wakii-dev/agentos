# teach-compose-v2 — Stage 6 · T-31 (agent k6) — budgeted context assembler (D-33)

> Spec R-29, R-30, D-33, AD-SPEC4-2…5. Worktree `tmp/wt-golden`. Not committed. No kind.

## Files changed (exactly the Stage 6 row for k6)

| File | Change | LOC |
|---|---|---|
| `services/runtime/ai/process_ir/context.py` | **new** — `assemble`, `check`, `estimate_tokens`, `skill_summary`, `render`, `BUDGETS`, `CUT_ORDER`, `ContextBudgetExceeded`, `LockedTargetError`, `AssembledContext` | 439 |
| `services/runtime/ai/process_ir/extract.py` | `ExtractionRun(…, context_kind=None)` gates each request (system+user+schema) via `context.check` before the gateway; `extract_process_ir(…, plan_budget=False)` → `plan_element` for v3 | 500 |
| `services/runtime/ai/process_ir/prompts.py` | `turn_enum(turns)`; `element_schema(turns=int \| Iterable[int])` (set ⇒ enum of the ORIGINAL indices); `turn_blocks` public, takes a list (0..n-1) or `{index: text}` (original indices); `user_prompt`/`rule_user_prompt` accept both | 446 |
| `services/tests/test_process_ir_context.py` | **new** — 45 tests | ~360 |

## Contract (for T-19 / T-20 / T-34 / T-22)

```python
context.assemble(kind: ContextCallKind, *, ir, loop, turns, samples=(), target: str|None,
                 current_turn: int, budget: Budget|None = None) -> AssembledContext
AssembledContext(kind, target, turn_ids: tuple[int], turns: {int: str}, element: dict|None,
                 summaries: tuple[SkillSummary], other_skills: tuple[{letter,name,kind,state}],
                 sample_rows: {file: [[…]]}, enums: {letters:{L:id}, columns, files, turn_ids},
                 est_tokens, budget: Budget(input_tokens, output_tokens|None), trimmed: tuple[str])
  .text  -> the deterministic user-prompt body (what est_tokens measures)
SkillSummary = {letter, name, kind, state, inputs:[letter], output_columns, rule_digest, read_only}
context.check(kind, est_tokens, *, budget=None, question=None)   # raise or observe
context.estimate_tokens(*parts) = ceil(utf8_bytes / 3)
ContextBudgetExceeded(kind, need, budget, question={element_id, text}); .code = CONTEXT_BUDGET_EXCEEDED
LockedTargetError  .code = LOCKED_ELEMENT_TOUCHED
```
- Required: current turn + target evidence turns + vocabulary (+ full target IR for
  `skill_correct`/`rule_correct` only). Plan phase (`plan_element`, no target): every turn ≤
  current not routed `general`/`ambiguous`.
- Optional, cut item by item O4 (other-skill lines, last first) → O2 (≤ 6 older turns routed to
  the target, oldest first) → O3 (≤ 3 rows per input file) → O1 (neighbour summaries).
- `output_tokens=None` ⇒ caller uses `extract.MAX_TOKENS[element]`.
- The context is NOT redacted: the caller redacts every part in one pass (`extract.redact_parts`)
  and checks stored turns (`TURNS_DRIFT`), as `clarify.reextract` does.
- For a v3 element call: `prompts.element_schema(kind, turns=ctx.turn_ids, …)` +
  `prompts.user_prompt(turns=ctx.turns, …)` (or `ctx.text`).

## Decisions

- **AD-K6-1** `AssembledContext.other_skills` added (D-33 sketch has no field for O4); also
  `kind`, `target`, `budget`, `.text`.
- **AD-K6-2** No target (plan / skill_add / wiring_fallback / route_classify without cursor):
  every skill is an O1 summary, O4 empty (w6's `wiring.py` reads `summaries` with `target=None`).
- **AD-K6-3** Cutting is item by item inside a part (whole order kept): a part is touched only
  after all earlier parts are empty (test sweep over budgets).
- **AD-K6-4** An edit context for a LOCKED target raises `LockedTargetError` (D-35 depth
  defence: a locked skill reaches a model only as `read_only` summary).
- **AD-K6-5** `rule_digest` = canonical sorted-key JSON of `rule`/`join`/`reconcile`, capped at
  `MAX_RULE_CHARS=400` with "…" (no LLM, no prose — AD-SPEC4-5).
- **AD-K6-6** extract's v3 gate counts the first request (defended system + user + schema JSON);
  the repair turn is not re-gated (≤ 4 000 chars of answer added).
- **AD-K6-7** Turn index outside `process_ir.turns` / unknown target ⇒ `ValueError` (fail loud).
- Context7: no library used (stdlib json/math/dataclasses; jsonschema unchanged) — n/a.

## Gates (run, real output)

- PG 5434, private template `agentos_v2_k6_tmpl`, `-n 0`: `test_process_ir_context.py`
  **45 passed**; `test_process_ir_{extract,extract_recall,clarify,compose}.py` +
  `test_llm_json_schema_output.py` **79 passed** (v2 unchanged).
- All `test_process_ir_*.py` + `test_teach_compose_*.py`: 719 passed, 12 failed — all in other
  agents' in-progress files (`test_process_ir_exam.py` ×10, `test_process_ir_field_grounding.py`
  ×1, `test_process_ir_derive.py::test_every_emitted_question_code_has_a_template` — new code
  `ir_field_ungrounded` without template, T-32's); none touches context/extract/prompts.
- Red-when-reverted (mutations, each restored): budget refusal off ⇒ 14 red; cut order swapped ⇒
  7 red; general/ambiguous allowed ⇒ 3 red; extract gate off ⇒ 2 red; turn enum = range ⇒ 1 red;
  locked-target check off ⇒ 2 red; O2 newest-first ⇒ 1 red.
- `grep -n "llm_service\|complete_with_tool\|teams_chat_store" context.py` = 0 (+ AST test).
- `ruff` clean (4 files); `lint-guardrails.sh` BLOCKs only `explain.py` (598) and `wiring.py`
  (509) — not mine; my files ≤ 500. `secret-scan.sh` on my 4 files: CLEAN.
- DBs dropped by exact name: `agentos_flip_v2_k6`, `agentos_v2_k6_tmpl`.

## REQUESTS

- **T-19 (clarify v3 branch)**: replace `[*source_turns, answer]` with
  `context.assemble("skill_correct" | "rule_correct" | "skill_add", …)`; build the schema with
  `turns=ctx.turn_ids`; pass `ExtractionRun(…, context_kind=kind)` so the full request is gated.
- **T-22**: v3 plan compose calls `extract_process_ir(process_ir.turns, …, plan_budget=True)` and
  maps `ContextBudgetExceeded.question` to an open question.

## Debt

- P3: budgets are starting values (AD-SPEC4-3) — tune from `agentos_teach_context_tokens` after T-26.
