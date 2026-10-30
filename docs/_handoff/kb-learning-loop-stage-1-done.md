# kb-learning-loop — Stage 1 done (2026-10-29)

Per-agent detail: `-stage-1-{trace,reconcile,rerank,redact}.md`.

## Delivered

| Task | Delivered |
|---|---|
| T-1 | `TurnTrace` through the cascade (`ai/kb_turn_trace.py`), `kb_answer_evidence.py` split out. `kb_answer.py` is 433 lines. No behaviour change. |
| T-4 backend | `knowledge/fact_conflict_reconcile.py` (plan/apply, keyed guard, idempotent, advisory lock), routes `GET/POST /kb/conflicts/reconcile[...]` (registered in `_v2_bootstrap.py`), daily-job step. Reports go in `kb_job_run`. |
| R-6/R-7 backend | TEI provider sends `model`; a base URL ending in `/rerank` is a config error; `knowledge/component_health.py` + `GET /kb/quality/health`; metrics in `ai/metrics.py`; DevOps note `docs/devops-deployment/kb-rerank-env-ci.md`. |
| R-9 | Tenant vocabulary (`knowledge/tenant_vocabulary.py` + migration `kb_tenant_vocabulary` + ingest hook); the redactor allowlist consults it. |
| Held-out | 120 independent PII cases in `services/tests/fixtures/redaction_heldout/`. |

The orchestrator also:
- added `/kb/quality/health` to `contracts/openapi/agentos-core.yaml`;
- ran `make contracts-gen` (TS/Py/Rust regenerated).

## Exit gate (orchestrator, by command)

- **ruff:** clean. Budgets hold (`redactor.py` and `migrations/__init__.py` are at 500).
- **pytest:** `test_kb_*.py test_faq_clean.py test_redact*.py test_guard*.py -n 4` gives 6578 passed and 5 failed. All 5 are pre-existing or flaky:
  - `openapi_route_coverage` ×2: the missing route is only `/kb/chat/recheck`, already on ci;
  - `TestOneClock`: proven red on clean ci, TD-2289;
  - `settings_admin` variant: known xdist flake;
  - `guard_surfaces[intent]`: proven red on clean ci, TD-2064/TD-2168.
- **Held-out redaction** (orchestrator scorer, both modes, on ci baseline vs branch):

| Category | ci baseline | Branch |
|---|---|---|
| Vocabulary terms kept | 1/25 | 14/25 |
| PII leaks, NER mode | 14/46 + 6/33 | 14/46 + 6/33 (identical) |

The leaks are pre-existing on ci and are now spec R-9b, scheduled for stage 2.

## Open for stage 2

- R-1/R-2 persistence + grouping.
  - The FAQ-nearest hook (`kb_turn_trace.note_faq_candidates`) is not yet called from `kb_answer_router.find_faq`.
  - The per-turn rerank status needs to distinguish off from degraded.
- R-8 retrieval; R-10/R-11 answer; R-9b redaction recall.
- Startup probe for rerank: optional, not wired (`app.py` is at 500).
