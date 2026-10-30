# kb-learning-loop — stage 3 · diag2 (R-2 gap: evidence-coverage features)

> Spec: `docs/specs/kb-learning-loop.html` (R-2, T-2) · Owner: KhoiPD@fpt.com · 2026-10-29
> Harness component: 6 Observability (feeds 3 Validation). Reads: `-stage-2-diag.md`, `-stage-2-done.md`.

## Verdict

**R-2 (≥ 85 %) is still NOT met: 86/114 = 75.4 %** (stage 2: 85/114 = 74.6 %).
Tune 52/71 = 73.2 %, **holdout 34/43 = 79.1 % (below 85 %)**.
The text-free coverage features are now in the trace. On the reference replay they do NOT separate
A composer-declined / B ranking / C content-gap / D vague. Only one rule gained anything on tune, and that
is the only rule kept. Per the two-rounds rule I stopped tuning; the alternatives are listed below for B.

## What changed

| File | Change |
|---|---|
| `services/runtime/ai/kb_answer_evidence.py` | `coverage(question, admitted, pool)` is pure and returns counts and ratios only. `topic_terms` and `words` come from `kb_clarify_terms` (the one tokenizer); `is_row` comes from the sheet producer. `note_coverage(turn, …)` is called in the `admission` stage, right after `note_admission`. A malformed hit is logged and the feature skipped; the turn is unaffected. `COVERAGE_TOP_K = 3`. 218 → 285 LOC. |
| `services/runtime/ai/kb_turn_trace.py` | New `coverage` section (docstring shape updated). `COVERAGE_KEYS`. `note_coverage` keeps only those keys and only numbers/bools. Additive change, so `TRACE_VERSION` stays 1. 404 → 429 LOC. |
| `services/runtime/ai/kb_unanswered_groups.py` | New features `cov_terms`, `cov_topk_ratio`, `cov_best_ratio`, `cov_pool_ratio`, `cov_documents`, `cov_score_gap`, `cov_top_table`. They are null on old rows, so `lt`/`gte` never match. 176 LOC. |
| `services/runtime/ai/kb_unanswered_groups.fixture.json` | Version **`2026-10-29.2`**. New threshold `few_terms: 2`. ONE new rule placed before the `best_vector < weak_vector` rule: `composer_no_answer` + `cov_terms < few_terms` → `vague`. The `_comment` records what was tried and rejected. |
| `services/runtime/ai/kb_unanswered_diagnosis.schema.json` | `coverage` added to required (object or null). Typed properties with `additionalProperties: false`, so a word list or a text value cannot validate. |
| `services/tests/test_kb_turn_trace.py` | Shape pin gained `coverage`. New pure test: counts are right, and words, strings and unknown keys never get into the trace. New cascade test: an admitted T2 turn carries `coverage` (5 terms / 5 found / 1 document). |
| `services/tests/test_kb_unanswered_diagnosis.py` | Four classify cases: few terms → vague; zero terms → vague; a pinned FAQ still wins; 4 terms keeps the old reading. Schema accepts a numeric `coverage` and rejects a word list or a string. |
| `docs/specs/kb-learning-loop.html` | One Autonomous Decisions entry (R-2 · stage 3). |

Trace shape addition (in `to_dict`; diagnosis = trace + row):
`"coverage": {"terms", "topk", "topk_terms", "topk_ratio", "best_ratio", "pool_terms", "pool_ratio", "documents", "score_gap", "top_table"} | null`.
`null` means admission did not run (no hits / cut earlier).

## Validation (reference replay, company data read in place, prints counts only)

Throwaway scripts live in the session scratchpad: `diag2_features.py`, `diag2_eval.py`, `diag2_search.py`, `diag2_grid.py`. Nothing was copied into the repo.
- **Mapping:** same as stage 2's `replay_groups.py`. It adds `coverage` computed by the **product** `kb_answer_evidence.coverage` and recorded through the **product** `TurnTrace.note_coverage`.
- **Inputs:** `normalised_query` is the question. `top_hits` (top-8, 300-char text + `section_path` + `title`) is the pool. The admitted pool is `top_hits ∩ evidence_gate.admitted_chunk_ids`, in that order.
- **Split:** fixed hash, `sha256(question) % 10 < 6` gives tune, otherwise holdout (71 / 43). Thresholds were chosen on tune only.

| Human group (RCA) | tune | holdout | overall |
|---|---|---|---|
| G1 conflict gate wrong → conflict_block | 13/14 | 11/11 | 24/25 |
| G2 real conflict → conflict_real | 1/1 | 3/3 | 4/4 |
| E verifier → verifier_reject | 7/7 | 7/7 | 14/14 |
| F redaction → redaction_masked_term | 5/5 | 5/5 | 10/10 |
| B retrieval/ranking (incl. no_diacritics) | 6/11 | 0/2 | 6/13 |
| D vague | 11/15 | 4/6 | 15/21 (was 14) |
| C content gap | 6/11 | 3/7 | 9/18 |
| A composer declined | 3/7 | 1/2 | 4/9 |
| **Total** | **52/71 = 73.2 %** | **34/43 = 79.1 %** | **86/114 = 75.4 %** |

### What was tried and rejected (honest numbers)

- **All four suggested coverage rules:** high best-passage coverage → composer_declined; low top-k coverage with terms elsewhere in the pool → retrieval_ranking; low pool coverage → content_gap; ≥ 4 documents → vague. Full pipeline result: tune 69.0 %, holdout 67.4 %, overall 78/114. **That is worse than stage 2.** content_gap holdout dropped to 0/7.
- **Grid search over that rule structure (tune only), 50 A/B/C/D questions** (questions without diacritics or with a NAME were excluded because they are decided earlier):
  - best tune result: 20/34 vs 19/34 for the stage-2 rules;
  - holdout: 8/16 either way.
  - The only gain is the `terms ≤ 1 → vague` rule, which is the rule kept.
- **Ceiling check:** sklearn trees over every feature (coverage, best_vector, FAQ sim, pinned FAQ, words, and also the RCA follow-up flag).
  - Depth 3–4 reaches tune 28–30/34, but holdout is only 3–8/16. The features overfit and do not generalise.
  - Cutting with the follow-up flag made holdout worse. It is not used.
- **Why:** distributions overlap almost completely. Many A (composer declined) have full coverage. Many C (content gap) do too, because the RCA labelled "the KB does not say *that*" while the words are present. Many D are follow-ups replayed without their thread.

### Limits of this replay (state them before trusting the numbers)

1. Passage text in the diag is truncated to 300 chars, while production computes on the full chunk. Coverage here is therefore a lower bound, and A vs C may separate better in production. **Not checked**: there is no full text locally, and kubectl was out of scope.
2. The pool is the diag's top-8, while production uses the turn's real retrieval pool (top_n + pins).
3. The replay has no thread and no real composer output. Stage 2 added two signals that cannot be replayed:
   - the partial-answer contract `[[THIEU:…]]`, a deterministic "the evidence lacks X" marker → content_gap;
   - the R-11 vague ask-back, so vague questions should no longer reach `composer_no_answer` at all.

## Proposal for B (OQ — not built)

To reach 85 % honestly, the class has to be read from signals of the real turn, not from more thresholds on text-free proxies:
- **(a)** Note the composer's `[[THIEU]]` gap tag (already detected by `kb_answer_partial`) on `trace.compose`. Use it as a content_gap rule.
- **(b)** Re-measure R-2 on the CI backlog rows written after this deploy, where full-text coverage and the real rewrite/thread exist, with B relabelling a fresh sample as the independent holdout.
- **(c)** Accept a merged human-facing group "composer/content" (A+C) for the dashboard. The structural groups already agree 58/59.

## Exit gate

- **Agreement:** table above (tune 73.2 % / holdout 79.1 % / overall 75.4 %). **Target not met.**
- **My files:** `test_kb_turn_trace.py` + `test_kb_unanswered_diagnosis.py` → 58 passed (PG :5434).
- **Red-on-revert** (each change reverted in place, then restored):

| Change reverted | Test | Reverted | Restored |
|---|---|---|---|
| `note_coverage(...)` call at admission | `test_admission_records_evidence_coverage_counts` | RED | GREEN |
| `few_terms` vague rule (data) | `test_each_group_is_reached_by_the_feature_that_defines_it` (2 cases) | RED | GREEN |
| `COVERAGE_KEYS` key filter in `note_coverage` | `test_coverage_counts_the_question_topic_words_in_the_pool_and_never_carries_one` | RED | GREEN |
| schema `additionalProperties: false` | `test_build_is_schema_valid_and_carries_the_row_and_redaction` | RED | GREEN |

- **Suite** `pytest services/tests/test_kb_*.py -n 4`, two runs:
  - **Run 1: 4 failed / 6225 passed / 5 skipped.**
    - `openapi_route_coverage` ×2 and `TestOneClock`: known.
    - `test_kb_progressive::test_verifier_failure_mid_stream_stops_and_never_ships_the_bad_sentence`: a flake. It passed 3× alone and 2× with the `test_kb_p*` + `test_kb_a*` siblings under `-n 4`, and did not recur in run 2.
  - **Run 2: 7 failed / 6250 passed / 5 skipped.**
    - Known: `openapi_route_coverage` ×3. The third one is `('/kb/regression/cases','post')` returning 201, not 200.
    - Known: `TestOneClock`.
    - Known flake: `settings_admin::TestFaqVariantSettings`.
    - **NOT in the allowed set:** `test_kb_regression_cases::test_nightly_cap_is_honoured_and_rotates` and `::test_kill_switch_stops_the_run` (a `kb_chat_switch_off_reason_chk` CheckViolation).
    - That file, `routes_kb_regression.py` and `knowledge/kb_regression_*.py` are a concurrent stage-3 agent's untracked in-progress T-3 work. None of them imports or reads my files (grep: no `kb_unanswered_groups` / `kb_answer_evidence` / `coverage` / `kb_turn_trace`). **Not baseline-checked by me** (no stash allowed).
  - Net: the failing set is **not** ⊆ the allowed set, because of another agent's files; none of the failures is in my files.
- **ruff:** clean on the 5 touched .py files.
- **Budgets:** `kb_answer_evidence` 285, `kb_turn_trace` 429, `kb_unanswered_groups` 176 (≤ 500); tests 336 / 400 (≤ 800).
- `scripts/lint-guardrails.sh` (whole repo) has 1 BLOCK, a legacy name in `services/tests/test_redaction_heldout.py:3` (R-9b agent's file, not mine).
