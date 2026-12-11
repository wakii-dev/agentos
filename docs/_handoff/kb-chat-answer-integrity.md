# kb-chat-answer-integrity — Execution Prompt
> Plan: docs/specs/kb-chat-answer-integrity.html (approved 2026-12-10) · Stages: 2 · Deliverables: 5 (T-1..T-5)

## TASK            Fix #3051 (FAQ answers cut at PDF soft line breaks) and #3052 (policy question taken over by intent clarify because "xin"/"hộ" inside nouns count as request markers).
## WORKING DIR     #3051: tmp/wt-3051, branch fix/3051-kb-faq-khi-pdf · #3052: tmp/wt-3052, branch fix/3052-chat-quy-sang-quy-xin-thu-sr-16-1 (both from origin/ci)
## CONTEXT         Pure-function fixes, no schema/contract change. Unit tests run locally with `--noconftest`; full suite on EKS (ad-hoc agentos-test pod, scripts/test-eks.sh blocked by ECR permission).
## OWNER DECISIONS Spec approved; OQ-1 (KB-lead backstop in stage_a_decide) NOT in scope; OQ-2/OQ-3 out of scope.
## CONSTRAINTS     G0 generic tier, no per-case lists; G4.1 files below only; G5 size budgets (mood.py ≤ 500, faq_gen.py ≤ 500); no commit inside a stage.

## STAGES (DAG)
### Stage 1: implement (parallel, no shared files)
| Agent | Deliverables | FILES TO WRITE |
| A | T-1, T-2 | services/runtime/knowledge/soft_wrap.py (new), services/runtime/knowledge/faq_gen.py, services/runtime/knowledge/faq_store.py, services/runtime/ai/kb_answer_router.py, services/tests/test_kb_faq_soft_wrap.py |
| B | T-3 | services/runtime/intent/mood.py, services/tests/test_intent_r8_kb_golden.py |
- Exit gate: new tests green locally; related module tests green (`pytest --noconftest` for pure ones); ruff clean.
### Stage 2: EKS pytest (T-4) → review → deploy + E2E (T-5) → MR, merge when green
