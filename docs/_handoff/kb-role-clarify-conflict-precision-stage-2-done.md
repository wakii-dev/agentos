# kb-role-clarify-conflict-precision — Stage 2 done (2026-10-29)

Reads: `-stage-1-done.md`, `-stage-1-ctx.md`, `-stage-1-heldout.md`. Owner KhoiPD@fpt.com. No commit.
Scope: R-3 (offence `subject_mismatch`, T-3) + R-6 metrics + bench README sync (T-6 part).

## Files changed

| File | Change | LOC |
|---|---|---|
| `services/runtime/ai/kb_verify_subject.py` | **new** — R-3 rule (`subject_offences`, `verdict`, `sentence_citations`), `OFFENCE_CODES`, `record_offence` | 122 |
| `services/runtime/ai/kb_answer_verify.py` | `verify_answer(..., question="")`; check (6) = `subject.verdict` as the last step; pre-R-8 alias block compacted to stay ≤ 500 | 500 |
| `services/runtime/ai/kb_verify_salvage.py` | `subject_mismatch` salvageable (both prune modes); `_target` re-locates it on the remainder; re-verify passes `question`; `record_offence` at `salvage()` entry | 500 |
| `services/runtime/ai/metrics.py` | `KB_CLARIFY`, `KB_CONFLICT_GATE`, `KB_VERIFY_OFFENCE` (`# owner:` pattern) | 225 |
| `services/runtime/ai/kb_clarify.py` | metric hook in `decide` only | 436 |
| `services/runtime/knowledge/conflict_gate.py` | metric hook only (`_record_outcome`, one verdict per call) | 193 |
| `services/runtime/ai/kb_answer_progressive.py` | **outside the stage file list** — 2 call sites pass `question=question` (prefix verify + whole-answer verify); without it the rule never runs in the cascade | 397 |
| `services/tests/test_kb_verify_subject.py` | **new** — 12 tests (8 pure, 1 PG gate metric, 2 PG cascade, 1 salvage cap) | 194 |
| `services/tests/fixtures/kb_retrieval_bench/README.md` | counts measured by loading the YAML (43 docs; dev 112 cases / 121 graded / 121 retrieval; heldout 100 / 114 / 68); shape table; §4 role-split + off-topic conflict corpus | — |
| `docs/specs/kb-role-clarify-conflict-precision.html` | §Design Autonomous Decisions: 4 stage-2 bullets | — |

## Contracts

- `kb_answer_verify.verify_answer(text, hits, *, question="", tool_numbers=())` — `question=""` = old verdict byte-for-byte.
  New `VerifyResult.reason = "subject_mismatch"`, `offending` = every mismatched sentence located `(sentence_index, line_index)`, `detail` = sentences ≤ 160 chars.
- Rule: question names a branch (`kb_branch.named_branch(branches(hits, score_ratio=None))` over THIS turn's hits) ⇒ a content sentence citing a hit that `kb_branch.narrow([hit], branch)` drops is an offence. No branch / no question ⇒ rule off.
- `kb_message.outcome_reason` gains `verify_failed:subject_mismatch` (via `park_verification`, unchanged code). Golden score / dashboards reading the string must accept it (spec §Design boundary table) — not checked in stage 2.
- Metrics: `agentos_kb_clarify_total{kind=narrowed|cross_document|same_document}`, `agentos_kb_verify_offence_total{code=<6 verifier reasons>|other}` (once per failed whole answer, at salvage), `agentos_kb_conflict_gate_total{outcome=blocked|not_in_evidence|clear}`. No pre-existing offence counter existed; `agentos_kb_conflict_blocked_total` kept.

## Exit gate (PG 5434, mutex held only while pytest ran)

- `pytest test_kb_verify_subject test_kb_branch test_kb_conflict_gate_evidence test_kb_answer_verify test_kb_answer_verify_formats
  test_kb_claim_prune test_kb_clarify test_kb_clarify_intent test_kb_condition_audit test_kb_answer_cascade test_kb_golden_synth
  test_kb_retrieval_bench test_kb_number_grounding test_kb_display test_kb_faq_evidence`: **547 passed**.
- Other `verify_answer` consumers (`test_kb_faq_gate_quality test_llm_sim test_kb_scope_resolver test_kb_frame_policy
  test_kb_feedback_regression_fixture test_kb_conversation*`): **243 passed**.
- (`test_kb_verify_salvage*.py` does not exist; salvage is covered by `test_kb_claim_prune.py`.)
- ruff clean on all 8 code/test files. Budgets: verify 500, salvage 500, kb_answer 500 (untouched), test 194.
- Caught + fixed during the gate: `test_kb_claim_prune::TestWiring` introspects `_emit_verified.co_varnames`; passing
  `question` into the `frame_strip` lambda made it a cellvar → that call site was reverted (frame_strip only removes a line
  of an already-verified answer).

## Red-on-revert (each mutation alone, `test_kb_verify_subject.py`, file hash restored after each)

| Mutation | Red tests |
|---|---|
| M1 verifier never runs the subject check | 4 (wrong case, trailing marker, salvage drop, cascade hold) |
| M2 every cited passage counts as off-branch | 4 (right/neutral pass, trailing, salvage drop, cascade no false alarm) |
| M3 leading marker kept on the next sentence | `test_trailing_marker_belongs_to_the_sentence_before_it` |
| M4 composer verifies without the question | `test_cascade_holds_an_answer_about_the_wrong_case` |
| M5 subject_mismatch not salvageable | `test_salvage_drops_the_wrong_case_sentence_and_keeps_the_right_one` |
| M6 salvage re-verifies without the question | `test_salvage_remainder_still_faces_the_subject_rule` |
| M7 offence not counted | 2 (salvage drop, cascade hold) |
| M8 narrowed not counted | `test_clarify_metric_counts_narrowed_cross_and_same_document` |
| M9 cross_document not distinguished | same |
| M10 gate outcome not counted | `test_conflict_gate_metric_counts_each_outcome` |

## Not done / for stage 3

- Abbreviations ("TVDVKH", "CHT", "NVBH") still do not name a branch (stage-1 out-of-scope note) — the bench's
  `*_abbr` role cases measure it.
- Prefix-terminal verify failures (unknown citation, sentinel) return before `salvage` and are not in the offence counter.
- `topics` (#19) ask-backs are not in `agentos_kb_clarify_total`.
- E2E on kind, golden 60, bench run numbers, senior review, scan, tracker/§Tasks/ledger → stage 3.
