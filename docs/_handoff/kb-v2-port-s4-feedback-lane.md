# kb-v2-port S4 — feedback_regression lane: 2 regressed cases (rules §13.3)

> Branch `feat/v3-kb-v2-port` · worktree `tmp/wt-kb` · 2026-10-22 · no commit, no cluster writes.

## Failure (reproduced)
`named_unit_overrides_kept_scope`, `rewrite_is_additive_on_new_attribute` — both fail on the SAME
turn 0 ("Khối Gamma nghỉ phép mỗi năm được bao nhiêu ngày"): `abstained`, tier `T1_gate`,
`REFUSAL_CONFLICT` — not a model / decision-gate effect (`llm_called=false`, conflict gate fired).
Reproduced locally with the S4 command: 6/8, regressed = the same 2 ids.

## Root cause — environment of the lane run, not a code regression
- Admitted pool for that turn (probe on `kb_answer_stages.retrieve` / `kb_evidence_admit.candidates`):
  chunk 6 (Gamma leave, Điều 3) · chunk 5 (Gamma leave preamble) · **chunk 15 = "Quyết định số
  QD-GAMMA-LUNCH-07 của Khối Gamma."** (vector rank 3, no lexical rank). Doc 8 is one side of the
  fixture's deliberate open `kb_conflict` (`fs_gamma_perdiem_a/b`), so
  `knowledge.conflict_gate.blocking_conflicts` (document-grained over all hits, by design) refuses.
- Chunk 15 is there because the vector leg was a REAL embedding: `get_embedding_backend()` defaults to
  `local` and `scripts/kb-v2-port-s4.sh` ran the lane without a backend. The tracked baselines were
  made under the mock (v2 handoff `kb-harness-wave-3-stage-5-final.md`:
  `AGENTOPS_EMBEDDING_BACKEND=mock … kb_feedback_lane`); pytest pins mock in `conftest.py`.
- Proof: same DB, same code, `AGENTOS_EMBEDDING_BACKEND=mock` ⇒ **8/8, regressed 0 on seeds 11 and 23**.
- Ruled out: `_hybrid_fuse._with_leg_champions` (no-op'd it → still 6/8); `kb_answer.py`,
  `kb_evidence_admit.py`, `conflict_gate.py`, `MockProvider` identical to v2 `a51e47ba`.
- Why not caught: the lane's header promises "deterministic and free" but nothing enforced the
  embedding backend; the report did not record it.

## Fix (generic, Validation tier of the eval harness)
| File | Change |
|---|---|
| `services/runtime/ai/eval/kb_feedback_lane.py` | `REQUIRED_EMBEDDING_BACKEND="mock"`, `LaneEnvironmentError`, `require_baseline_embedding()` called first in `run_lane` (before seeding) — fail loud (CLI exit 2) on any other backend; report gains `embedding_backend`. |
| `scripts/kb-v2-port-s4.sh` | feedback-lane step runs with `AGENTOS_EMBEDDING_BACKEND=mock`. |
| `services/tests/test_kb_feedback_lane_seeding.py` | +2 tests; `test_lane_refuses_a_non_baseline_embedding_backend` is red when the `run_lane` check is reverted (verified). |

Lane / cases / baselines untouched.

## Evidence
- `pytest test_kb_feedback_lane_seeding.py test_kb_feedback_regression_fixture.py` → 42 passed; ruff clean.
- Lane, mock: seed 11 → 1.0 / 0 regressed; seed 23 → 1.0 / 0 (`tmp/fb-diag/fix{11,23}/`).
- Lane, default env: `ERROR: LaneEnvironmentError … set AGENTOS_EMBEDDING_BACKEND=mock`.

## For the orchestrator (not done here — ledger/spec are yours)
1. **Product finding, not a branch regression (same code in v2):** with a real embedding, an
   in-scope tail hit that belongs to an open conflict refuses an unrelated question (leave days
   blocked by the lunch-allowance conflict). Worth a TD row: R-25 gate should consider only hits
   the answer would cite / the top-ranked subject, not the whole admitted pool. Needs B decision.
2. `kb_tool_calc` in the same script step also runs without a pinned backend — not checked.
3. Re-run S4 step for both seeds to refresh `tmp/kb-v2-port-s4/*/feedback-regression-scores.json`.
