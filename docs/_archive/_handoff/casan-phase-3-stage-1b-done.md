# CASAN Phase 3 — Stage 1b DONE Handoff

> Branch: `casan/phase-3` (integration)
> Source plan: `docs/_handoff/casan-phase-3.md` Stage 1b
> Verified at: 2026-05-23 (every gate item independently re-run by orchestrator, not agent self-report)
> Stage scope: WS 3.2 MITRE ATLAS + WS 3.5 Cost optimization + WS 3.8 NIST profiles — parallel, independent

## TL;DR

**RECOMMEND PROCEED to Stage 2** ✅ — All Stage 1b agent-verifiable exit gates pass.
2 sub-agents in parallel; clean per-WS branches; clean merges. **+104 new tests** (951 → 1055); 3 new ADRs (0032, 0033, 0034); 0 regressions.

## Branches & Commits

```
HEAD (casan/phase-3)
386a0b7  feat(ws-3.5): cost optimization automation
a168f1d  feat(ws-3.8): adaptive governance NIST AI RMF profiles
4168eec  feat(ws-3.2): MITRE ATLAS red-teaming framework
a5cabed  ← Stage 1a DONE handoff
```

Per-WS branches preserved: `casan/ws-3.2-3.8-atlas-nist`, `casan/ws-3.5-cost-optimization`.

## Deliverables — WS 3.2 MITRE ATLAS Red-teaming (Sub-agent C)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | Surface-to-ATLAS mapping | `docs/security/atlas/agentops-surface-mapping.md` | ✅ |
| 2 | ATLAS technique tests (12 techniques) | `services/tests/security/test_atlas_techniques.py` | ✅ 26 tests |
| 3 | Sigma detection rules (11 rules) | `infra/grafana/alerts/atlas-*.yaml` | ✅ |
| 4 | Bug bounty program | `docs/security/bug-bounty-program.md` | ✅ |
| 5 | Quarterly red-team framework | `docs/security/red-team/quarterly-framework.md` | ✅ |
| 6 | Tabletop template (3 scenarios) | `docs/security/red-team/tabletop-template.md` | ✅ |
| 7 | Red Team Lead JD | `docs/recruitment/red-team-lead-jd.md` | ✅ |
| 8 | External engagement scope | `docs/security/red-team/external-engagement-scope.md` | ✅ |
| 9 | CI fast subset (`atlas-ci-fast`) | `.gitlab-ci.yml` | ✅ |
| 10 | ADR | `docs/roadmap/decisions/0032-mitre-atlas-adoption.md` | ✅ |

## Deliverables — WS 3.8 Adaptive Governance NIST Profiles (Sub-agent C)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 11 | 3 NIST profiles (finance / hr / cskh, ≥1500 words each) | `docs/governance/nist-profiles/{finance,hr,cskh}.md` | ✅ 1552 / 1530 / 1525 words |
| 12 | Risk register v3 (R017–R022) | `docs/governance/risk-register.md` | ✅ |
| 13 | `vertical_profile_gate()` in policy engine | `services/runtime/agents/policy_engine.py` | ✅ |
| 14 | `detect_vertical()` | `services/runtime/governance/vertical_detector.py` | ✅ |
| 15 | NIST profile loader | `services/runtime/governance/nist_profile_loader.py` | ✅ |
| 16 | Activation tests (8+) | `services/tests/test_nist_profile_activation.py` | ✅ 21 tests |
| 17 | Quarterly review schedule | `docs/governance/nist-profile-review-schedule.md` | ✅ |
| 18 | ADR | `docs/roadmap/decisions/0033-nist-profile-per-industry.md` | ✅ |

## Deliverables — WS 3.5 Cost Optimization Automation (Sub-agent D)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 19 | Adaptive model routing | `services/runtime/cost_optimization/adaptive_router.py` | ✅ 16 tests |
| 20 | Token budget (hard/soft, cascade, period rollover) | `services/runtime/cost_optimization/token_budget.py` + `agent_token_budget` migration | ✅ 14 tests |
| 21 | Prompt cache (LRU, content-hash, PII opt-out) | `services/runtime/cost_optimization/prompt_cache.py` | ✅ 11 tests |
| 22 | Batch processor (queue/flush/backpressure) | `services/runtime/cost_optimization/batch_processor.py` | ✅ 9 tests |
| 23 | Context compressor (sliding-window + truncation) | `services/runtime/cost_optimization/context_compressor.py` | ✅ 7 tests |
| 24 | Quarterly cost review script | `scripts/cost-review-quarterly.py` | ✅ `--dry-run` works |
| 25 | Grafana dashboard (8 panels) | `infra/grafana/dashboards/cost-optimization.json` | ✅ |
| 26 | Cost optimization runbook | `docs/runbook/cost-optimization.md` | ✅ |
| 27 | ADR | `docs/roadmap/decisions/0034-cost-optimization-architecture.md` | ✅ |

## Stage 1b Exit Gate — Independent Verification

| # | Criterion | Command | Result |
|---|---|---|---|
| 1 | ATLAS technique tests | `pytest services/tests/security/test_atlas_techniques.py` | **26 passed** ✅ (12 techniques) |
| 2 | ATLAS alerts ≥ 10 | `ls infra/grafana/alerts/atlas-*.yaml \| wc -l` | **11** ✅ |
| 3 | NIST activation tests | `pytest services/tests/test_nist_profile_activation.py` | **21 passed** ✅ |
| 4 | NIST profiles ≥ 1500 words each | `wc -w` | finance 1552 / hr 1530 / cskh 1525 ✅ |
| 5 | Cost optimization tests (5 files) | `pytest services/tests/test_cost_optimization.py services/tests/test_token_budget.py services/tests/test_prompt_cache.py services/tests/test_batch_processor.py services/tests/test_context_compressor.py` | **57 passed** ✅ |
| 6 | Quarterly cost review dry-run | `python3 scripts/cost-review-quarterly.py --dry-run` | runs cleanly ✅ |
| 7 | Full suite (no regressions) | `pytest services/tests/ -q --ignore=services/tests/integration` | **1055 passed, 39 skipped** ✅ (vs Stage 1a 951 → +104 new) |
| 8 | Ruff | `.venv/bin/ruff check .` | **All checks passed!** ✅ |
| 9 | 3 ADRs added (0032 / 0033 / 0034) | `ls docs/roadmap/decisions/003[234]*` | ✅ |
| 10 | Risk register R017–R022 added | grep | ✅ |

## Test Count Delta

- Stage 1a end: 951 passed / 39 skipped
- Stage 1b end: **1055 passed / 39 skipped** (+104 new — 26 ATLAS + 21 NIST + 57 cost optimization)
- 0 regressions; ruff still green

## Open / Deferred Items (Stage 1b-introduced)

| Tag | Item | Owner / target |
|---|---|---|
| `[DEFERRED-HUMAN]` | Bug bounty reward amounts (`[HUMAN-FILL]`) | Security + Finance lead |
| `[DEFERRED-HUMAN]` | Red Team Lead hire (JD ready) | HR + Security |
| `[DEFERRED-HUMAN]` | External red-team engagement (RFP scope ready) | Procurement |
| `[DEFERRED-HUMAN]` | NIST profile approvals (3 profiles awaiting domain owner sign-off) | Domain owners (Finance / HR / CSKH leads) |
| `[DEFERRED-TEMPORAL]` | First quarterly red-team exercise (framework ready) | Q3 2026 |
| `[DEFERRED-DATA]` | Real cost-savings % requires production-traffic baselines | Once Phase 3 deploys |
| `[DEFERRED-INFRA]` | Redis-based distributed prompt cache for multi-instance deployment | When dev cluster Redis ready |
| `[DEFERRED-INFRA]` | External queue (Redis / RabbitMQ) for batch processor at scale | Same |

## Stage 2 Pre-flight

Stage 2 agents may now read this handoff and assume:
- MITRE ATLAS red-team framework live (12 techniques, 11 detection rules, CI fast subset, JD ready)
- NIST profiles per vertical (finance / hr / cskh) wired into policy engine
- Cost optimization automation live: adaptive routing, token budgets, prompt cache, batch processor, context compressor — Stage 2 self-healing should plug into adaptive_router and token_budget for cost-aware healing decisions
- Stage 2 self-healing (ws-3.4) should target MTTR reduction relative to `docs/_review/phase-2-mttr-baseline.md` (P50 14m → ≤ 7m, P75 22m → ≤ 11m, P90 32m → ≤ 16m)
- Sovereign stack aggregator (ws-3.6) consolidates all Phase 1+2+3 artifacts into a 4-layer story
- Domain Pack SDK (ws-3.7) extends the existing `services/domain/` pattern (HR pack from Phase 2 ws-2.1 is reference template)

**Branch base for Stage 2**: `casan/phase-3` HEAD `<merged>`. Each Stage 2 WS will branch off this.

---

**Status**: Stage 1b ✅ DONE. Proceeding to Stage 2 (WS 3.4 Self-healing + WS 3.6 Sovereign stack + WS 3.7 Domain Pack SDK).
