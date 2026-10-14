# CASAN Phase 3 — Stage 1a DONE Handoff

> Branch: `casan/phase-3` (integration)
> Source plan: `docs/_handoff/casan-phase-3.md` Stage 1a
> Verified at: 2026-05-23 (every gate item independently re-run by orchestrator, not agent self-report)
> Stage scope: WS 3.1 EU AI Act System Compliance + WS 3.3 Domain-specific Fine-tuned Models — parallel, independent

## TL;DR

**RECOMMEND PROCEED to Stage 1b** ✅ — All Stage 1a agent-verifiable exit gates pass.
2 sub-agents launched in parallel; clean per-WS branches; clean merges. **+100 new tests** (851 → 951); 2 new ADRs (0030, 0031); 0 regressions. FPT AI Factory training is `[DEFERRED-INFRA]` as expected — pipeline ships in dry-run mode.

## Branches & Commits

```
HEAD (casan/phase-3)
8b56ced  feat(ws-3.3): domain-specific fine-tuned models pipeline
cb32a2c  chore(ws-3.3): add data/finetuning/ to .gitignore
00ba911  feat(ws-3.1): EU AI Act system compliance
8e0431b  ← Phase 2 DONE baseline
```

Per-WS branches preserved at `casan/ws-3.1-eu-ai-act-compliance` and `casan/ws-3.3-fine-tuned-models`.

## Deliverables — WS 3.1 EU AI Act System Compliance (Sub-agent A)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | Risk classification engine (4-tier) | `services/runtime/eu_ai_act/classifier.py` | ✅ 22 tests |
| 2 | High-risk control set (Articles 9–15) | `services/runtime/eu_ai_act/high_risk_controls.py` | ✅ 12 tests |
| 3 | Tech-doc generator (Annex IV) | `scripts/generate-tech-doc.py` | ✅ runs cleanly |
| 4 | Conformity assessment self-checklist (36 items) | `docs/eu_ai_act/conformity-assessment-checklist.md` | ✅ |
| 5 | Post-market monitoring + Grafana dashboard | `services/runtime/eu_ai_act/post_market_monitoring.py` + `infra/grafana/dashboards/eu-ai-act-post-market.json` | ✅ 8 tests |
| 6 | Serious incident reporting (Article 73, 2/10/15-day deadlines) | `services/runtime/eu_ai_act/serious_incident.py` | ✅ 11 tests |
| 7 | Human oversight (4 modes: Stop / Override / Intervene / Audit) | `services/runtime/eu_ai_act/human_oversight.py` | ✅ 9 tests |
| 8 | AI system cards | `docs/ai-system-cards/` (9 cards) | ✅ |
| 9 | GPAI compliance docs | `docs/eu_ai_act/gpai-compliance/foundation-model-register.md` + `transparency-report.md` | ✅ |
| 10 | ADR | `docs/roadmap/decisions/0030-eu-ai-act-system-approach.md` | ✅ |

## Deliverables — WS 3.3 Domain-specific Fine-tuned Models (Sub-agent B)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | 2 use cases documented | `docs/ai-models/fine-tuning/use-cases.md` (UC-1 tax invoice, UC-2 bank categorization) | ✅ |
| 2 | Dataset builder (audit log + redaction + dedup + 80/10/10 + synthetic fallback) | `services/runtime/finetuning/dataset_builder.py` | ✅ |
| 3 | Training scripts (LoRA on Llama 3.1 8B/70B) | `scripts/finetuning/train_uc1_tax_invoice.py` + `train_uc2_bank_categorization.py` | ✅ `--dry-run` works |
| 4 | Eval framework (accuracy/cost/latency vs sonnet) | `services/runtime/ai/eval/finetuning_eval.py` + `docs/_review/ws-3.3-finetuning-eval.md` | ✅ |
| 5 | A/B router (90/10, per-tenant override, kill-switch) | `services/runtime/finetuning/ab_router.py` | ✅ |
| 6 | Continuous learning loop (quarterly retrain) | `services/runtime/finetuning/continuous_learning.py` | ✅ |
| 7 | IP protection for fine-tuned weights | `docs/governance/finetuned-model-ip.md` + `docs/governance/ip-register.md` | ✅ |
| 8 | ADR | `docs/roadmap/decisions/0031-fine-tuned-models-strategy.md` | ✅ |

## Stage 1a Exit Gate — Independent Verification

| # | Criterion | Command | Result |
|---|---|---|---|
| 1 | EU AI Act tests (5 files) | `pytest services/tests/test_eu_ai_act_*.py` | **62 passed** ✅ |
| 2 | Fine-tuning tests (3 files) | `pytest services/tests/test_finetuning_*.py` | **38 passed** ✅ |
| 3 | Tech-doc generator | `python3 scripts/generate-tech-doc.py --workflow_id finance.tax_reconciliation.v2` | non-empty MD ✅ |
| 4 | AI system cards count | `ls docs/ai-system-cards/*.md \| wc -l` | **9** (≥ 8) ✅ |
| 5 | Fine-tuning dry-run | `python3 scripts/finetuning/train_uc1_tax_invoice.py --dry-run` | DRY RUN COMPLETE + `[DEFERRED-INFRA]` ✅ |
| 6 | Grafana JSON valid | `python3 -c "json.load(...)"` on `eu-ai-act-post-market.json` | ✅ |
| 7 | Full suite (no regressions) | `pytest services/tests/ -q --ignore=services/tests/integration` | **951 passed, 39 skipped** ✅ (vs Phase 2 851 → +100 new) |
| 8 | Ruff | `.venv/bin/ruff check .` | **All checks passed!** ✅ |
| 9 | 2 ADRs added | `ls docs/roadmap/decisions/003[01]*` | **0030 + 0031** ✅ |

## Test Count Delta

- Phase 2 close baseline: 851 passed / 39 skipped
- Stage 1a end: **951 passed / 39 skipped** (+100 new — 62 EU AI Act + 38 fine-tuning)
- 0 regressions; ruff still green

## Open / Deferred Items (Stage 1a-introduced)

| Tag | Item | Owner / target |
|---|---|---|
| `[DEFERRED-INFRA]` | FPT AI Factory GPU access for actual model training (UC-1 tax-invoice + UC-2 bank-categorization) | When FPT AI Factory access granted |
| `[DEFERRED-INFRA]` | `peft`, `transformers`, `datasets` packages for real training | Optional install on GPU host |
| `[DEFERRED-DATA]` | Real accuracy / cost / latency metrics from production traffic | When fine-tuned models deployed in A/B production |
| `[DEFERRED-HUMAN]` | Formal conformity assessment by notified body (Article 43) | Notified-body engagement when entering EU market |
| `[DEFERRED-HUMAN]` | EU Declaration of Conformity (Article 47) + CE marking (Article 48) | Same |
| `[DEFERRED-HUMAN]` | Communication with market surveillance authorities | When deploying in EU jurisdiction |
| `[DEFERRED-HUMAN]` | Formal bias audit + DPIA for HR workflows | Independent auditor + DPO |
| `[DEFERRED-HUMAN]` | Energy consumption disclosure request to Anthropic / OpenAI | Vendor contract update |

## Stage 1b Pre-flight

Stage 1b agents may now read this handoff and assume:
- EU AI Act risk classifier + 7 high-risk controls + post-market monitoring live
- Fine-tuned models pipeline exists in code, dry-run validates dataset+tokenizer+config
- A/B router infrastructure ready to plug new models in once FPT AI Factory delivers
- 9 AI system cards covering all production workflows + service catalog SKUs

**Branch base for Stage 1b**: `casan/phase-3` HEAD `<merged>`. Each Stage 1b WS will branch off this.

---

**Status**: Stage 1a ✅ DONE. Proceeding to Stage 1b (WS 3.2 MITRE ATLAS + WS 3.5 Cost optimization + WS 3.8 NIST profiles).
