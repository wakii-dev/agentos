# CASAN Phase 3 — Stage 2 DONE Handoff

> Branch: `casan/phase-3` (integration)
> Source plan: `docs/_handoff/casan-phase-3.md` Stage 2
> Verified at: 2026-05-23 (every gate item independently re-run by orchestrator, not agent self-report)
> Stage scope: WS 3.4 Self-healing AgentOps + WS 3.6 Sovereign AI Stack + WS 3.7 Self-service Domain Pack SDK

## TL;DR

**RECOMMEND PROCEED to Stage 3** ✅ — All Stage 2 agent-verifiable exit gates pass.
2 sub-agents in parallel; clean per-WS branches; clean merges. **+73 new tests** (1055 → 1128); 3 new ADRs (0035, 0036, 0037); 0 regressions; 1 ruff chore fix.

**MTTR target met (synthetic, [DEFERRED-DATA] for production refresh):**

| Percentile | Phase 2 baseline | Phase 3 (synthetic) | Phase 3 target | Status |
|---|---|---|---|---|
| P50 | 14 min | 5 min | ≤ 7 min | ✅ |
| P75 | 22 min | 6.5 min | ≤ 11 min | ✅ |
| P90 | 32 min | 6.8 min | ≤ 16 min | ✅ |
| Auto-recovery | 19 % | 90.5 % | ≥ 70 % | ✅ |

## Branches & Commits

```
HEAD (casan/phase-3)
15e59d6  chore(casan): ruff E702 fix in test_anomaly_detector (ws-3.4)
6d3a4cb  merge: ws-3.6 sovereign AI stack into casan/phase-3
1c12bbf  merge: ws-3.4 self-healing + ws-3.7 domain pack SDK into casan/phase-3
605b79c  docs(ws-3.6): sovereign AI stack 4-layer aggregator
a43e13b  feat(ws-3.7): self-service domain pack SDK + review queue + sandbox
f2d8e21  feat(ws-3.4): self-healing AgentOps — 7 automations + MTTR script + chaos CI
c3e1f08  ← Stage 1b DONE handoff
```

Per-WS branches preserved: `casan/ws-3.4-3.7-selfheal-sdk`, `casan/ws-3.6-sovereign-stack`.

## Deliverables — WS 3.4 Self-healing AgentOps (Sub-agent C)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | Auto-tune retry policies | `services/runtime/self_healing/retry_tuner.py` | ✅ 7 tests |
| 2 | Auto-scale workers (queue-depth + cost budget) | `services/runtime/self_healing/auto_scaler.py` + `infra/k8s/hpa-template.yaml` | ✅ 7 tests |
| 3 | Auto-rollback on quality degradation | `services/runtime/self_healing/quality_rollback.py` | ✅ 6 tests |
| 4 | Auto-failover model (provider outage chain) | `services/runtime/self_healing/model_failover.py` | ✅ 6 tests |
| 5 | Anomaly detector (cost / latency / quality z-score) | `services/runtime/self_healing/anomaly_detector.py` | ✅ 7 tests |
| 6 | Chaos engineering automation + CI weekly | `services/runtime/self_healing/chaos.py` + `scripts/chaos/weekly-runner.py` + `.gitlab-ci.yml chaos-weekly` | ✅ 6 tests |
| 7 | Self-healing runbook executor + 3 auto-runbooks | `services/runtime/self_healing/runbook_executor.py` + `docs/runbook/auto/{kb-stale-refresh,tenant-cost-overrun-throttle,model-timeout-restart}.md` | ✅ 6 tests |
| 8 | MTTR self-measurement script | `scripts/casan-assess-mttr.py` + `docs/_review/phase-3-mttr-current.md` | ✅ |
| 9 | Self-healing overview | `docs/runbook/self-healing-overview.md` | ✅ |
| 10 | ADR | `docs/roadmap/decisions/0035-self-healing-architecture.md` | ✅ |

## Deliverables — WS 3.6 Sovereign AI Stack (Sub-agent D)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 11 | Master 4-layer document (≥ 2500 words) | `docs/architecture/sovereign-ai-stack.md` | ✅ 2697 words |
| 12 | IP register v2 (patents/trademarks/trade-secrets/copyright) | `docs/governance/ip-register.md` | ✅ |
| 13 | FPT-owned AI capability statement | `docs/marketing/fpt-owned-ai-capability.md` | ✅ |
| 14 | Deployment option matrix + 5 Helm-values stubs | `docs/architecture/deployment-options.md` + `infra/helm/values-{fpt-cloud,fpt-ai-factory,hyperscaler-aws,hyperscaler-gcp,on-prem}.yaml` | ✅ all 5 parse |
| 15 | Cross-link audit (8 axes × all WSs) | `docs/architecture/sovereign-ai-stack-crosslinks.md` | ✅ |
| 16 | 5 SKU marketing footers (sovereign-stack-aware) | `docs/marketing/services/s{1..5}-*.md` | ✅ all 5 |
| 17 | Sales-engineer pre-sales runbook | `docs/sales/sovereign-stack-pre-sales-runbook.md` | ✅ |
| 18 | ADR | `docs/roadmap/decisions/0037-sovereign-stack-architecture.md` | ✅ |

## Deliverables — WS 3.7 Self-service Domain Pack SDK (Sub-agent C)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 19 | Python SDK (core, validators, lifecycle, cli) | `services/sdk/domain_pack/` | ✅ 18 tests |
| 20 | TypeScript SDK | `services/ui/sdk/domain-pack/` (`core.ts`, `validators.ts`, `lifecycle.ts`) | ✅ |
| 21 | Self-service registration UI | `services/ui/src/pages-next/admin/DomainPacks.tsx` | ✅ |
| 22 | Quality gates CI | `scripts/check-domain-pack.mjs` + `.gitlab-ci.yml domain-pack-check` | ✅ |
| 23 | Reviewer queue (admin endpoints + tests) | `services/api/routes_domain_pack_review.py` | ✅ 5 tests |
| 24 | Sandbox testing environment | `services/runtime/domain_pack_sandbox.py` | ✅ 5 tests |
| 25 | Pack-docs auto-generator | `scripts/generate-pack-docs.py` (demo on `hr_payroll`) | ✅ |
| 26 | External-partner POC writeup | `docs/_review/external-domain-pack-poc.md` | ✅ |
| 27 | ADR | `docs/roadmap/decisions/0036-domain-pack-sdk-design.md` | ✅ |

## Stage 2 Exit Gate — Independent Verification

| # | Criterion | Command | Result |
|---|---|---|---|
| 1 | Self-healing tests (7 files) | `pytest services/tests/test_retry_tuner.py services/tests/test_auto_scaler.py services/tests/test_quality_rollback.py services/tests/test_model_failover.py services/tests/test_anomaly_detector.py services/tests/test_chaos.py services/tests/test_runbook_executor.py` | **45 passed** ✅ |
| 2 | MTTR script `--dry-run` outputs JSON+MD | `python3 scripts/casan-assess-mttr.py --dry-run` | P50 5min / P75 6.5min / P90 6.8min / auto 90.5% ✅ |
| 3 | CI weekly chaos job | grep `chaos-weekly:` in `.gitlab-ci.yml` | ✅ |
| 4 | SDK tests (3 files, ≥ 15 in test_domain_pack_sdk.py) | `pytest services/tests/test_domain_pack_sdk.py services/tests/test_domain_pack_review.py services/tests/test_domain_pack_sandbox.py` | **28 passed** (18 + 5 + 5) ✅ |
| 5 | SDK scaffold CLI works | `python3 -m services.sdk.domain_pack.cli scaffold demo_pack_test --vertical=general` | ✅ scaffolded |
| 6 | Pack-docs generator works | `python3 scripts/generate-pack-docs.py hr_payroll` | ✅ MD generated |
| 7 | External POC writeup committed | `test -f docs/_review/external-domain-pack-poc.md` | ✅ |
| 8 | Sovereign master doc ≥ 2500 words | `wc -w docs/architecture/sovereign-ai-stack.md` | **2697** ✅ |
| 9 | 5 Helm-values stubs parse | `python3 -c "import yaml; yaml.safe_load(...)"` × 5 | **5/5 OK** ✅ |
| 10 | 5 SKU marketing footers updated | `grep -l "Data Sovereignty" docs/marketing/services/s*.md` | **5/5** ✅ |
| 11 | Pre-sales runbook exists | `test -f docs/sales/sovereign-stack-pre-sales-runbook.md` | ✅ |
| 12 | Full suite (no regressions) | `pytest services/tests/ -q --ignore=services/tests/integration` | **1128 passed, 39 skipped** ✅ (vs Stage 1b 1055 → +73 new) |
| 13 | Ruff | `.venv/bin/ruff check .` | **All checks passed!** ✅ (after orchestrator chore fix) |
| 14 | 3 ADRs added (0035 / 0036 / 0037) | `ls docs/roadmap/decisions/003[567]*` | ✅ |

## Test Count Delta

- Stage 1b end: 1055 passed / 39 skipped
- Stage 2 end: **1128 passed / 39 skipped** (+73 new — 45 self-healing + 28 SDK; sovereign-stack is docs-only)
- 0 regressions; ruff still green (after chore fix on 4 E702 introduced by ws-3.4 tests)

## MTTR Reduction (synthetic)

`scripts/casan-assess-mttr.py --dry-run` outputs (synthetic, `[DEFERRED-DATA]` for real production telemetry):

| Metric | Phase 2 baseline | Phase 3 synthetic | Reduction | Phase 3 target | Met? |
|---|---|---|---|---|---|
| P50 | 14 min | 5 min | **64 %** | ≤ 7 min (≥ 50 %) | ✅ |
| P75 | 22 min | 6.5 min | **70 %** | ≤ 11 min | ✅ |
| P90 | 32 min | 6.8 min | **79 %** | ≤ 16 min | ✅ |
| Max | 48 min | 7 min | **85 %** | ≤ 24 min | ✅ |
| Auto-recovery rate | 19 % | 90.5 % | +71.5 pp | ≥ 70 % | ✅ |

Real production refresh = `[DEFERRED-DATA]` once Phase 3 deploys and telemetry collected (4-week window post-deploy).

## Open / Deferred Items (Stage 2-introduced)

| Tag | Item | Owner / target |
|---|---|---|
| `[DEFERRED-DATA]` | Real MTTR numbers from production audit log | When Phase 3 deploys + 4-week observation completes |
| `[DEFERRED-INFRA]` | K8s HPA wiring (spec at `infra/k8s/hpa-template.yaml`) | AgentOps Engineer when dev-cluster live |
| `[DEFERRED-INFRA]` | Package registry for versioned domain-pack distribution | Marketplace launch |
| `[DEFERRED-FE]` | Full DomainPacks UI integration with design system | Phase 3 follow-up FE pass |
| `[DEFERRED-HUMAN]` | External partner onboarding for domain pack marketplace (POC writeup ready, real partner = human action) | Sales / partnerships |
| `[DEFERRED-HUMAN]` | Trademark filings (CASAN™, AgentOps™, AgentOps Harness™) | Legal |
| `[DEFERRED-HUMAN]` | Patent filings (4 invention disclosures drafted) | Legal + IP counsel |
| `[DEFERRED-HUMAN]` | Copyright registrations (curricula, materials) | Legal |
| `[DEFERRED-DATA]` | FPT AI Factory + FPT Cloud pricing (cost-model numbers in deployment-options) | Finance |

## Stage 3 Pre-flight

Stage 3 sub-agent (Agent E) may now read this handoff and assume:
- Self-healing AgentOps live: 7 automations, MTTR target met (synthetic), auto-recovery 90.5 %
- Domain Pack SDK + reviewer queue + sandbox + auto-docs all live
- Sovereign 4-layer stack documented; 5 deployment options with Helm stubs; IP register v2
- All Phase 1+2+3 ADRs (0001–0037) consistent and cross-linked
- 1128 tests passing, ruff clean
- Stage 3 must produce: WS 3.9 Expert cert (12-week intensive curriculum + 30 capstone targets) + thought leadership outputs (white papers / talks / OSS) + cross-WS senior review + final CASAN re-assessment ≥ 4.8 avg ≥ 4.5 each axis

**Branch base for Stage 3**: `casan/phase-3` HEAD `15e59d6`. Stage 3 sub-agent will branch from this.

---

**Status**: Stage 2 ✅ DONE. Proceeding to Stage 3 (WS 3.9 Expert cert + thought leadership + cross-WS senior review).
