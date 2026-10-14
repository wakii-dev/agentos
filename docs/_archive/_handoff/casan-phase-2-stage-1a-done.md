# CASAN Phase 2 — Stage 1a DONE Handoff

> Branch: `casan/phase-2` (integration)
> Source plan: `docs/_handoff/casan-phase-2.md` Stage 1a
> Verified at: 2026-05-23 (every gate item independently re-run by orchestrator, not agent self-report)
> Stage scope: WS 2.1 HR Domain Pack + WS 2.2 Multi-tenant runtime — parallel, independent

## TL;DR

**RECOMMEND PROCEED to Stage 1b** ✅ — All agent-verifiable Stage 1a exit gates pass.
2 sub-agents ran in parallel (Agent A architecture, Agent B domain); 2 feature commits + 2 merge commits + 1 chore commit on `casan/phase-2`; 75 new tests (641 → 716); 3 new ADRs (0019, 0020, 0006-v2-section); 0 regressions.

## Branches & Commits

```
9a264d1  chore(casan): ruff E702 fix in app.py schedule update (pre-existing)  ← orchestrator cleanup
b9c4809  merge: ws-2.2 multi-tenant runtime into casan/phase-2
2d6086e  merge: ws-2.1 HR domain pack into casan/phase-2
74f3e35  feat(ws-2.2): multi-tenant runtime — config, rate limiter, cost accounting, isolation tests
eab6c75  feat(ws-2.1): HR domain pack — 3 sub-packs, templates, redaction r7-r12, RBAC extension
39803c2  ← Phase 1 DONE baseline
```

Per-WS branches preserved at `casan/ws-2.1-hr-domain-pack` and `casan/ws-2.2-multi-tenant-runtime` (for PR review traceability).

## Deliverables — WS 2.1 HR Domain Pack (Agent B)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | `hr_payroll/` sub-pack | `services/domain/hr_payroll/` (core + detectors + transformers + reports) | ✅ |
| 2 | `hr_recruitment/` sub-pack | `services/domain/hr_recruitment/` | ✅ |
| 3 | `hr_performance/` sub-pack | `services/domain/hr_performance/` | ✅ |
| 4 | HR templates | `templates/hr.payroll_anomaly.v1.json`, `hr.recruitment_screening.v1.json`, `hr.performance_review.v1.json` | ✅ |
| 5 | Redaction r7–r12 | `services/runtime/ai/redactor.py` (`HRRedactor` + 7 policies) | ✅ |
| 6 | RBAC 4 HR roles | Keycloak `infra/keycloak/realm-export.json` + ADR-0006 v2 section | ✅ |
| 7 | 1 HR workflow live e2e | payroll-anomaly: template → transform → detect → report → artifact + fixture | ✅ |
| 8 | ADRs | `0020-rbac-hr-extension.md` + `0006-rbac-matrix.md` v2 | ✅ |

## Deliverables — WS 2.2 Multi-tenant runtime (Agent A)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | Per-tenant config table + admin UI | `services/runtime/migrations/multi_tenant.py` + `migrations.py` | ✅ schema; admin UI `[DEFERRED-FE]` |
| 2 | Redis token-bucket rate limiter | `services/api/middleware/rate_limiter.py` | ✅ middleware; `[DEFERRED-INTEGRATION]` not yet wired into FastAPI app (deferred until dev-cluster Redis ready) |
| 3 | Cost accounting per tenant | `tenant_cost_ledger` table + `infra/grafana/dashboards/tenant-cost.json` | ✅ |
| 4 | Tenant secrets isolation | `docs/runbook/tenant-secrets-rotation.md` | ✅ |
| 5 | Optional dedicated namespace | `infra/k8s/tenant-namespace-template.yaml` | ✅ |
| 6 | Tenant onboarding/offboarding GDPR | `scripts/tenant_onboard.py`, `scripts/tenant_offboard.py`, `docs/runbook/tenant-lifecycle.md` | ✅ |
| 7 | 3 tenants seeded | `sample_data/tenants_seed.json` (FPTShop, Long Châu, ext-partner-01) | ✅ |
| 8 | Cross-tenant leak test | `services/tests/test_multi_tenant_isolation.py` (15 tests) | ✅ |
| 9 | ADR | `docs/roadmap/decisions/0019-multi-tenant-architecture.md` | ✅ |

## Stage 1a Exit Gate — Independent Verification

| # | Criterion | Command | Result |
|---|---|---|---|
| 1 | HR pack tests | `.venv/bin/pytest services/tests/test_hr_payroll.py services/tests/test_hr_recruitment.py services/tests/test_hr_performance.py` | **31 passed** ✅ |
| 2 | HR redaction r7–r12 | `.venv/bin/pytest services/tests/test_redactor.py` | **19 passed, 1 skipped** ✅ |
| 3 | RBAC 4 HR roles | `.venv/bin/pytest services/tests/test_rbac_hr.py` | **16 passed** ✅ |
| 4 | HR e2e workflow | `.venv/bin/pytest services/tests/test_hr_payroll_e2e.py` | **6 passed** ✅ |
| 5 | Multi-tenant isolation | `.venv/bin/pytest services/tests/test_multi_tenant_isolation.py` | **15 passed** ✅ |
| 6 | Full suite (no regressions) | `.venv/bin/pytest services/tests/ -q --ignore=services/tests/integration` | **716 passed, 31 skipped** ✅ (vs Phase 1 baseline 641 → +75 new) |
| 7 | Ruff | `.venv/bin/ruff check .` | **All checks passed!** ✅ (after chore fix on 4 pre-existing E702) |
| 8 | HR templates JSON parse | `python3 -c "json.load(...)"` × 3 | **3/3 OK** ✅ |
| 9 | 3 tenants seeded | `python3 -c "json.load(...)"` | **fptshop, longchau, ext-partner-01** ✅ |
| 10 | Per-tenant cost dashboard | Grafana JSON valid | ✅ |
| 11 | ≥ 2 ADRs added | `ls docs/roadmap/decisions/0019* 0020*` | **0019 + 0020** ✅ |
| 12 | FE check | `cd services/ui && npm run check:fe` | **38 violations — pre-existing on Phase 1 baseline** ⚠️ `[CARRIED-FROM-PHASE-1]` |

## Test Count Delta

- Phase 1 end baseline: 641 passed / 31 skipped
- Stage 1a end: **716 passed / 31 skipped** (+75 new — HR 31 + redactor 19 (–existing) + RBAC 16 + e2e 6 + multi-tenant 15 + a few existing redactor expansions)
- 0 regressions

## Open / Deferred Items

| Tag | Item | Owner / target |
|---|---|---|
| `[DEFERRED-FE]` | Admin UI page `services/ui/src/pages-next/admin/Tenants.tsx` (schema + API ready, page wiring outstanding) | Stage 1b/2 FE pass — wire after AI Builder copilot UI work in Stage 2 ws-2.3, or earlier if FE engineer available |
| `[DEFERRED-INTEGRATION]` | Rate limiter middleware wired into FastAPI `app.py` (depends on dev-cluster Redis) | When AgentOps Engineer brings Redis cluster online (Phase 2 ws-2.8 ops maturity) |
| `[CARRIED-FROM-PHASE-1]` | 38 FE token violations on `npm run check:tokens` (no new violations from Stage 1a — Stage 1a touched no FE files) | Phase 2 ws-2.3 AI Builder UI v3 cleanup pass |
| `[DEFERRED-TEMPORAL]` | HR workflow ≥ 4 weeks at 99% SLA (Phase 2 final exit criterion — production observation only) | Post-deploy human verification |

## Pre-existing Untouched Work

Same as Phase 1 — uncommitted e2e/UI work on `casan/phase-1` working tree was stashed before sub-agent branching and was NOT carried into the Stage 1a feature branches.

## Stage 1b Pre-flight

Stage 1b agents may now read this handoff and assume:
- Multi-tenant runtime ready (migrations + isolation tested; per-tenant KB partitioning available for vector store work in ws-2.4)
- HR domain pack live with 1 production-test e2e workflow
- 4 HR RBAC roles available for new role-based features
- Redactor extended to r7–r12 (HR PII) — vector-store ingestion in ws-2.4 must call `HRRedactor` for HR documents

**Branch base for Stage 1b**: `casan/phase-2` HEAD `9a264d1`. Each Stage 1b WS will branch off this.

## Stage 1a Verification Time-budget

- Sub-agent A wall: ~one batch (parallel)
- Sub-agent B wall: ~one batch (parallel)
- Orchestrator independent verification: ~25s pytest + ruff + JSON parse
- Total Stage 1a wall: 1 batch + verification

---

**Status**: Stage 1a ✅ DONE. Proceeding to Stage 1b (WS 2.4 + 2.5 + 2.6 + 2.11).
