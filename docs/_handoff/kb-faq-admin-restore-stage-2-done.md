# kb-faq-admin-restore — Stage 2 done (T-9, T-12) + T-13 (Stage 3 lane, deps met early)

> Spec `docs/specs/kb-faq-admin-restore.html` · 2026-10-22 · Owner KhoiPD@fpt.com · reads `-stage-1-done.md`
> Per-agent: [faq T-9](kb-faq-admin-restore-stage-2-faq.md) · [golden T-12](kb-faq-admin-restore-stage-2-golden.md) · [uat T-13](kb-faq-admin-restore-stage-3-uat.md)

## Files
- T-9: new `knowledge/faq_regen.py`, `faq_regen_cli.py`, `test_kb_faq_regen.py`; `knowledge/faq_publish.py` (500/500, `is_protected`).
- T-12: new `ai/eval/kb_release_check_faq.py`, `test_kb_release_check_faq.py`; `ai/eval/kb_release_check.py` (step + `--faq-golden-run`); `test_kb_release_check.py` (stub the new step).
- T-13: new `docs/guides/kb-uat-pack.html`, `services/ui-v2/e2e/kb-uat.spec.ts`, `kb-uat-hr.setup.ts`, `helpers/kbUat.ts`; `playwright.config.ts`, `scripts/e2e-local.sh` (lane `kb_uat`), `Makefile` (`e2e-kb-uat`).
- Orchestrator fix: `services/runtime/worker.py` registers `metrics_extra` after `start_http_server` (outside the workflow sandbox); the module-level import in `activities/kb_derive.py` was removed. It crashed the worker on kind with RestrictedWorkflowAccessError (urllib in prometheus_client) while validating RunWorkflow. Verified on kind: worker Running, `agentos_kb_derive_max_tokens_hit_total{feature="kb_derive"} 0.0` on worker /metrics. TD-1325 asks for a sandbox-validation test.

## Contracts
- Regen CLI: `python -m services.runtime.knowledge.faq_regen_cli --dry-run|--apply [--tenant T] [--document-id N…]`, run inside the API pod. Exit 0 ok · 2 dispatch failed · 3 Temporal unreachable (checked before any write). It selects live, origin=generated rows with no human touch that fail the stage-1 gates; it archives (soft, journalled) and re-derives through `KbDeriveKnowledgeWorkflow`; the new FAQ enters the chain as a candidate.
- Release check: step `faq-golden` reads `<run>/scores.json` (`--faq-golden-run DIR` or `<evidence>/faq-golden`) and re-grades it against `thresholds.yaml: kb_faq_golden.gates`. FAIL on a miss, NOT_CHECKABLE, or missing scores.

## Gates (orchestrator rerun, PG 5434 -n 0)
- release_check + regen + gate_wiring + worker metrics: 107 passed.
- `test_kb_faq*`: 448 passed. `check:fe` 0.
- Kind: `kb_uat` 15/15 (OCR skipped with reason: TD-1321). `kb_admin` 31/33, pre-existing (TD-1322 login throttle, TD-1323 W2-C4).

## Open
T-11 matrix running (golden agent, kind lock held by the orchestrator). Then T-14 regen on kind, T-15 CI (OCR done; regen on CI only after the kind golden passes; uat-ready script), T-16.
