# teach-compose-v2 — Stage 6 · T-20 (agent w6) — wiring grammar → IR edges

> Spec `docs/specs/teach-compose-v2.html` R-22, D-26, D-33, D-35; §Tasks T-20. Worktree
> `tmp/wt-golden`. Not committed, nothing staged. No kind.

## Files

| File | Change |
|---|---|
| `services/runtime/ai/process_ir/wiring.py` | **new**, 480 LOC: grammar (`parse`), reading → IR fields (`apply`), proposals (`plan`, `propose_plan`, `propose`), LLM fallback (`fallback_assign`), confirm edits (`confirm_edits`) |
| `services/runtime/ai/process_ir/wiring_checks.py` | **new**, 212 LOC: **outside my FILES TO WRITE (AD-W6-1)**. It holds the six R-22 checks, skill edges, stable topological step order and the read-back copy |
| `services/tests/test_process_ir_wiring.py` | **new**, 560 LOC, 135 tests |

## Harness placement and canonical paths (§13.1)

- **Context**: references are resolved only through `refs.resolve` (no second parser).
- **Validation**: the R-22 checks use `validate.stream_columns`/`rule_flow` (propagated column schema), `ground_columns.plan_step` (the compiler's own join/reconcile plan) and `element_index`.
- **Governance**: an LLM or Tím reading is a proposal only. A locked skill is unlocked only by a confirmation (D-35).
- **LLM**: `context.assemble(WIRING_FALLBACK, …)` (k6's real module) → `extract.redact_parts` (one pass over `ctx.text`) → `injection_defense.defended_prompt` → `LLMService.complete_with_tool(feature="teach_ir.wiring", json_schema_output=True, temperature=0, max_tokens=ctx.budget.output_tokens)`. The enum holds the current letters. The answer is validated with jsonschema.
- **Digest**: `exam.ir_digest` (x6) is reused, so there is no second IR digest.

## Contracts / shapes

```python
wiring.parse(text, ir) -> Parsed(assign={target_id: [src_id…]}, parallel=[(a,b)], approve=[id]) | None
wiring.propose(session, text | None, *, tenant_id, llm=None) -> WiringProposal   # D-29 signature (+llm), never writes
wiring.propose_plan(...) -> WiringPlan(source, assign, approvals, ir_after, changed, locked, proposal)
    .confirmable (all checks ok) · .auto_apply (grammar ∧ confirmable ∧ no locked target) · .state() JSON
wiring.confirm_edits(ir, plan_state, proposal_digest, *, actor, next_seq, turn=None, samples=(), at=None)
    -> ([IrEdit…], ir_after)   # WIRING_STALE / WIRING_NOT_CONFIRMABLE; locked target ⇒ unlock(seq n) + set_inputs(seq n+1)
wiring_checks.check(ir, samples) -> [TeachSkillLoopWiringCheck] (one per WiringCheckCode, in enum order)
WiringError(code, message_vi, letters): WIRING_EDGE_INVALID | WIRING_CONTRADICTION | APPROVAL_UNNAMED |
    WIRING_UNPARSED | WIRING_STALE | WIRING_NOT_CONFIRMABLE | IR_MISSING
```

- `WiringProposal` = `{proposal_digest, edges:[[L,L]], source, confirmed:false, readback, checks}` (closed schema). `edges` is the full skill graph after wiring.
- `proposal_digest` = sha256 of `{exam.ir_digest(ir), assign, approvals, source}`.
- IrEdit (D-25 shape): `patch` = one RFC-6902 `replace` or `add` at `/{section}/{i}/{field}` of the BEFORE document; `before_digest`/`after_digest` = `exam.ir_digest`; `evidence: []`.
- IrEdit `grounding` for `set_inputs` is `[{path, leaf:"ref", by:"enum"}]`. It is `[]` for `unlock`.
- IrEdit `source` mapping: grammar → `wiring_grammar`, llm → `wiring_llm_confirmed`, tim → `tim_proposal`.
- Metric `agentos_teach_wiring_parse_total{source,outcome}`, one per propose:
  - grammar: `applied` when `auto_apply`;
  - `proposed` when confirmable;
  - `rejected` when a check fails or the reading cannot be mapped;
  - `unparsed` when the LLM answer is invalid or empty.

## Tests (real numbers, PG 5434, private template `agentos_v2_w6_tmpl`, `-n 0`)

- `test_process_ir_wiring.py`: **135 passed** (8.8 s).
  - 38 grammar sentences, including B's three forms and tc11's `khi có A, B và C thì H`.
  - All **47** golden v3 + held-out v3 wiring sentences are read by the grammar, with their expected edges (`any_of` honoured).
  - Each R-22 check has a red case.
  - The fallback is tested with LLM + assembler doubles: the session JSON stays byte-identical, a persist patch fails the test, one `wiring_fallback` assemble happens, and the enum and output cap are asserted.
  - Confirm and lock: stale digest, unlock-first.
  - Purity is checked with an AST test.
- Red-when-reverted: 14 mutations (each of the 6 checks + output columns, the 3-input list, the parallel rewire, the keyword-vs-name rule, the digest check, unlock-first, arity, edge-into-source, auto-apply-with-lock). **All 14 went RED**, and the files were restored (`diff -q` clean).
- `test_process_ir_*.py`: 758 passed / 5 failed. None of the 5 failures involve wiring:
  - `test_process_ir_derive.py::test_every_emitted_question_code_has_a_template` → `ir_field_ungrounded`, from g6's in-flight T-32;
  - 3 in `test_process_ir_explain.py`, from e6's in-flight work;
  - 1 in `test_process_ir_field_grounding.py`.
- Gates:
  - the grep gate on explain/explain_copy/exam/context/field_grounding/lesson_state/refs → 0;
  - `teams_chat_store` in process_ir → 0;
  - `wiring_checks.py` has no gateway reference;
  - `ruff check services/runtime/ai/process_ir/` clean;
  - `lint-guardrails.sh` BLOCK=0, and no warning on my files;
  - `secret-scan.sh` on my 3 files: CLEAN;
  - a grep for `tax|hoadon|reconciliation` on the new file/function names finds nothing.
- DBs dropped by exact name: `agentos_v2_w6_tmpl`, `agentos_flip_v2_w6`.
- Context7: no new library. The jsonschema `Draft202012Validator.is_valid` usage is the same as in `validate.py`/`extract.py`. n/a.

## Autonomous decisions

- **AD-W6-1** Split into `wiring_checks.py` (new file, no other agent writes it). The single module came to about 690 LOC against the 500 budget, the same pattern as AD-T17A. **Orchestrator: please confirm, or tell me which file to merge it into.**
- **AD-W6-2** A grammar reading **applies directly** only when every check is ok and it touches no locked skill (`auto_apply`). The LLM and Tím readings always need confirmation, and so does anything that touches a locked skill (D-35 "sẽ mở khoá C").
- **AD-W6-3** Reading semantics:
  - A target's inputs = every source stated for it in the sentence (ordered union across clauses). Elements that are not named keep their fields.
  - `X và Y song song`: if one of them reads the other, it reads the other's inputs instead ("cùng đầu vào phía trước"). If the sentence wires them to each other explicitly, that is `WIRING_CONTRADICTION`.
  - A list item in a chain fans out / in.
  - A letter group stands for its last skill.
- **AD-W6-4** A skill **name equal to a grammar word** (e.g. a skill named "Đối soát") is read as the word. `thì D đối soát` works. The bare name in the Z slot is not a reference: the grammar refuses and the LLM fallback takes over.
- **AD-W6-5** Readings the IR cannot hold raise `WIRING_EDGE_INVALID`, naming the letters, before any check runs:
  - an edge into a Source;
  - anything read from a Notification;
  - an Output or Notification with ≠ 1 input;
  - a clean or aggregate step with ≠ 1 input.
  These are arity/reference rules; the six checks cover R-22's semantic rules.
- **AD-W6-6** Steps are kept in stable topological order (`order_steps`) because compile order = list order (D-5): a forward reference would become a pending node. See REQUEST R2.
- **AD-W6-7** `reaches_output`:
  - sinks = outputs ∪ notifications with `after`;
  - when the IR has no output, exactly one dangling end is allowed (it is the flow's end, as `compile_ir` notifies after terminal steps);
  - unknown headers make the column / key checks "not checkable here" ⇒ ok; the skill test and the exam catch these later.
- **AD-W6-8** `duyệt trước khi X` works only with exactly one Approval in the IR. Otherwise it raises `APPROVAL_UNNAMED`.

## REQUESTS (orchestrator)

- **R1 (T-19 / T-22 — D-29 `wiring.confirm`)** — not implemented as a persisting function here. The reasons:
  - `ir_edit.apply`, `skill_loop.view` and the lesson write path are Stage 7 and 8 work;
  - the LLM reading cannot be reproduced at confirm time, so the **pending plan must be stored**, and `loop.wiring` is a closed object that holds digests only.

  Proposal: keep `WiringPlan.state()` next to `loop` (for example `process_ir.wiring_pending`), or add a member `pending: {source, assign, approvals, proposal_digest}` to `TeachSkillLoopLessonWiring` (T-29 contract). Then `wiring.confirm(session, proposal_digest, *, expect_version, actor)` = load the pending state → `confirm_edits` → `ir_edit.apply` each edit in seq order → `mutate_draft(expect_version)` → set `loop.wiring.confirmed_digest` → `skill_loop.view`.
- **R2 (T-19 `ir_edit.apply`)** — after a `set_inputs`, normalise `steps` with `wiring_checks.order_steps`. The patches carry element paths of the BEFORE document; the `ir_after` returned here is already ordered.
- **R3 (T-28)** — rules §4.3: add the caller `process_ir/wiring.py` to the `json_schema_output=True` callers. The fallback system prompt is a constant in `wiring.py` because `prompts.py` was k6's this stage; it can move there later.

## Debt (orchestrator → ledger)

- P3: the grammar vocabulary (`_PHRASES`) is a closed list. Widen it only from measured T-26 misses (the `unparsed` / `llm` metric), not by guessing.
- P3: a skill named exactly like a grammar word cannot be named by that name in the Z slot (AD-W6-4). It falls back to the LLM. Watch for this in T-26.
