# kb-learning-loop — Execution Prompt
> Plan: docs/specs/kb-learning-loop.html (B approved 2026-10-29) · Stages: 4 · Deliverables: R-1..R-11 / T-1..T-10

## TASK
Make the platform learn from unanswered user questions: a structured trace per turn, automatic
grouping, real questions as regression cases replayed nightly, and conflict re-evaluation when
the rules change. Also fix the measured failure groups (rerank, retrieval, redaction,
verifier/composer, clarify).

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-kb-learn`, branch `feat/kb-learning-loop`, cut from `origin/ci` d27b281e.

## CONTEXT
- RCA (local, company data, never into the repo): `/Users/koi/Documents/workspaces/agentos/tmp/kb-unanswered-20261029/`
  (`rca-report.md`, `rca-per-question.jsonl`, `diag-out.jsonl`, `replay*.jsonl`).
- Reference implementations from 2026-10-29, to port into product code:
  - read-only diagnosis: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/kb_diag_retrieval.py`
  - close fake conflicts: `.../scratchpad/kb_close_fake_conflicts.py` (with the keyed-conflict guard)
- PG tests on 5434 only, using the mutex `/private/tmp/claude-501/pg5434-lock` (see the agent briefs).

## B DECISIONS
- OQ-1: `kb.admin` of the tenant marks regression cases and approves conflict re-evaluation.
- OQ-2: the regression set lives in the DB per tenant, redacted, never in the repo.
- OQ-3: at most 300 cases per tenant per night, configurable in the Portal.
- OQ-4: R-7 and R-9 run in parallel with T-1.

## STAGES (DAG)

### Stage 1 (parallel)

| Agent | Tasks | Owns (no overlap) |
|---|---|---|
| trace | T-1 | `services/runtime/ai/kb_answer.py`, `kb_answer_stages.py`, `kb_answer_progressive.py`, new `kb_turn_trace.py`, their tests |
| reconcile | T-4 backend | new `services/runtime/knowledge/fact_conflict_reconcile.py`, new `services/api/routes_kb_conflict_reconcile.py` (+ registration in `app.py`), worker job wiring, tests |
| rerank | T-5 backend (R-6, R-7) | `knowledge/rerank_adapters.py`, `knowledge/rerank.py`, `ai/metrics.py`, `knowledge/metrics.py`, health/detail endpoint inside an existing KB admin route file, DevOps note `docs/devops-deployment/kb-rerank-env-ci.md`, tests |
| redact | T-7 (R-9) | `services/runtime/ai/redactor.py`, new tenant-vocabulary module + migration (sole owner of the migrations registry in stage 1), ingest hook, tests |
| pii-heldout | T-7 held-out | new fixture dir `services/tests/fixtures/redaction_heldout/` only (independent author) |

- Exit gate: `pytest test_kb_*.py test_faq_clean.py test_redact*.py test_*guard*.py -n 4`; the failing list equals the known baseline (`test_kb_openapi_route_coverage` ×2); ruff; budgets; red-on-revert per R.

### Stage 2 (after trace)
- **diag:** T-2 (migration `kb_unanswered.diagnosis`, grouping rules as data, API).
- **retrieval:** T-6.
- **answer:** T-8.
- File lists are fixed at launch.

### Stage 3
- T-3 (regression set + nightly replay job, seeded with the 114 RCA questions as long_chau cases on CI after deploy).
- T-9.
- UI: Unanswered tab grouping and trace, conflict re-evaluation review, health on Dashboard AI.
- User guides VN/EN, tracker, ledger.

### Stage 4
1. E2E on kind.
2. Deploy, then on CI: replay the 236 questions and golden 60 (≥ 86.59% strict, 0 leaks).
3. Senior review.
4. Security scan.
5. Ask B before commit/MR.

## ORCHESTRATOR
- Re-read the spec each stage.
- Verify every gate by command.
- Watch for stray files (an agent copied files around on 2026-10-29): `git status --short` after each stage.

## FINAL EXIT
- R/T 100% ✅.
- Replay and golden meet the thresholds.
- Review 0 P0–P1.
- Security scan CLEAN.
- Commit only after B confirms.
