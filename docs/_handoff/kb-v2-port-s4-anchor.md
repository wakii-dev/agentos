# kb-v2-port S4 — R-4 anchoring fix (T-21 smoke regression)

> rules §13.3 · branch `feat/v3-kb-v2-port` · 2026-10-22 · no commit, no deploy.
> Evidence in: `kb-v2-port-s4-etl-succession.md` §Round 8.

## 1. Reproduction (read-only)

- `kb_message` / `kb_unanswered` of conversation `kbc_4e44da0d6189` (kind, `BEGIN READ ONLY`).
- Pool replay: `knowledge_search` against the kind DB (read-only session) + local e5 + the
  dev-machine TEI reranker (`bge-reranker-base`, as the api pod uses). Then `admit` → `binds` →
  `pool_confirms_topic`, with the anchor the server used.

Note: the anchor for turns 7–11 was `{116}` (turn 5's citation), not `{1,116,280}`. The
Round 8 log line came from turns 1–3.

| Turn | Server reason | Replay (HEAD) | Group |
|---|---|---|---|
| 1 thử việc | `evidence_below_threshold` | binds, narrowed | G3: v2 abstained too |
| 7 log nghỉ phép | `followup_off_topic` | not bound; RRF-best misses "log" (rerank ≤0.0008 everywhere) | G3: nothing relevant in the pool; v2 local abstained too |
| 8 làm sao xin nghỉ phép | `followup_off_topic` | not bound; **RRF-best chunk 3962 misses "làm"; ranked-best 3958 (rerank 0.98) covers it** | **G1** |
| 10/11 thai sản / nghỉ sinh | `evidence_below_threshold` | bound to 116 (its maternity rows are the rerank-best, 0.53) → decision tier p≈0 | **G2** |

## 2. v2 comparison (`frt-aix-bo@a51e47ba`)

- `kb_followup_topic.py`, `kb_evidence_admit.py`, `kb_answer.py` and `kb_answer_stages.py`
  are identical apart from names. `binds` reads the RRF `score` in v2 too. The anchor unit is
  the DOCUMENT in v2 too (R-39 reverted the section and category grains after they lost
  multi-turn recall). v2 has no `qa_sheet` concept outside eval. Rerank runs inside `_fuse`
  before the cut in both. **So the port did not diverge in R-4.**
- v2 smoke runs (`frt-aix-bo/tmp/kb-*/kb-smoke-scores.json`, 2026-10-21) answer turns 10–11
  **from the Q&A workbook**: `answered_from_qa_sheet=true`, "tạo đơn nghỉ thai sản … 60 ngày" =
  row 1600. So v2 also binds to the workbook. It answers because **the decision tier is OFF
  in v2**: `kb-chat-ci-deploy-runbook.md:363` says "CI để tắt", v2 `values-local` has no
  `LLM_DECISION_ENABLED`, and none of the v2 runs has a `T1_gate` refusal. In v3,
  `values-local` sets `LLM_DECISION_ENABLED: "true"` (commit `2bee369`, for intent T1), and
  this also switches on the KB evidence gate (`kb_evidence_gate.decide`).

## 3. Root cause by layer

- **G1: Context, `kb_followup_topic.pool_confirms_topic` (and `binds`).** "The pool's BEST
  candidate" was taken as `max(score)`, which is the RRF maximum. The rerank tier (R-1)
  reorders the pool because RRF ranks by leg position and does not measure relevance.
  Relevance scores are flat under RRF (0.0300 vs 0.0275). So R-4 judged a different "best"
  passage from the one the pool ranks first, and refused a question the pool answers. `binds`
  has the same blindness: a multi-topic document that appears in every pool looks
  "competitive" under RRF.
  - *Why not caught:* every R-4 fixture and the synthetic V-5 pack run with rerank OFF. On
    that path RRF order equals pool order, so the two can never disagree.
- **G2: Validation / config, not R-4.** v3 enables the decision tier for the KB evidence
  gate, and v2 does not. Anchoring to 116 is v2 behaviour, and v2 then answers from the
  workbook row.

## 4. Fix: once, generic, Context layer

`kb_followup_topic.relevance(hits)` is the one relevance number that R-4 compares:

- It uses `knowledge.rerank.SCORE_KEY` when the tier scored **every** candidate. Otherwise it
  uses RRF `score` for all of them. The two scales are never mixed, because widened or pinned
  passages appended after the cut carry no rerank score.
- `binds` and `pool_confirms_topic` both read it. `pool_confirms_topic` takes the first
  maximum, which is the pool's own order.
- With the tier off or degraded, the result is byte-identical to v2. Anchor grain, the
  ratio 0.75, `restrict_to` and the refusal branch are unchanged.

**Autonomous decision (AD-anchor-1).** Chosen: compare relevance on the rerank score when
present (handoff option 2). Rejected:
- (1) section or chunk grain: v2 R-35 and round 1 measured this as a monotone loss in
  multi-turn recall (0.8981 → 0.8704 → 0.8611).
- (3) excluding Q&A-sheet documents: there is no structural marker in the data. The only
  marker is a title list (`kb_golden_probes.QA_SHEET_TITLE_MARKERS`), so this would be a
  per-case rule. It would also drop the workbook continuations that R-39 protects.

Risk: #16 now depends on the reranker scoring the two look-alikes within 25% of each other.
A dedicated test pins that case. Rerank can only change the outcome when the tier is on.

## 5. Tests

`services/tests/test_kb_followup_topic.py` has +4 tests (27 total):

- `test_a_catch_all_workbook_does_not_capture_an_unrelated_later_turn`: the requested chain.
  Turn 1 cites the leave doc and the workbook. Turn 5 cites the workbook. Turn 11 asks about
  maternity, which only doc 109 answers. Expected: no narrowing, and 109 first.
- `test_a_self_contained_question_is_confirmed_by_the_ranked_best_passage`: G1, real chunk
  shape 3958/3962.
- `test_the_lookalike_pair_still_binds_when_the_reranker_scores_both_close`: #16 on the
  rerank scale.
- `test_relevance_never_mixes_the_rerank_and_rrf_scales`.

**Red-when-reverted:** HEAD's `kb_followup_topic.py`, with a pass-through `relevance` shim
only, fails tests 1, 2 and 4 (3 failed, 24 passed). Restored afterwards.

**Runs (PG :5434, `-n 0`):**
- `test_kb_*.py`: 4474 passed, 5 skipped (baseline subset followup/evidence/answer: 219 passed).
- ruff: clean.
- `lint-guardrails.sh`: PASSED WITH WARNINGS (0 BLOCK).
- Sizes: module 429/500, test 519/800.

**Replay after the fix (real data):**
- Turn 8: not bound, confirmed, so it answers from the full pool.
- Turns 10/11: still bound to 116 (v2 parity), so they still depend on G2.
- Not measured on kind (no deploy). The smoke floor needs ≥4 answered: currently 3, and
  turn 8 is expected to add one. Re-run T-21 after `deploy-fast.sh api`.

## 6. Open, for orchestrator / B (not done here)

- **G2:** make the KB evidence gate's use of the decision tier match v2 (off). The tier is
  shared with intent T1, which v3 wants on, so this needs a KB-scoped switch: a KB settings
  key, plus admin UI per the config rule. That is a new config key, so it needs a spec line
  and B's decision.
- Alternatively, B accepts the decision tier for KB and turns 10/11 stay refusals. That is
  arguably correct: the workbook rows give the procedure, not the entitlement. If so, the
  smoke floor and expectations need B's sign-off.
- Ledger candidate (not written; TECHDEBT is out of scope here): the R-4 fixtures and the
  V-5 pack never run with rerank on.
