# CASAN Phase 4 — Stage 2 DONE Handoff

> Branch: `casan/phase-4` (integration)
> Source plan: `docs/_handoff/casan-phase-4.md` Stage 2
> Verified at: 2026-05-23 (every gate item independently re-run by orchestrator)
> Stage scope: WS 4.2 Agent Marketplace Launch + WS 4.5 Adaptive Auto-onboarding Wizard

## TL;DR

**RECOMMEND PROCEED to Stage 3** ✅ — All Stage 2 exit gates pass.
2 sub-agents in parallel; shared-tree caused both commits to land on Agent C's branch (same as Phase 2 Stage 1b lesson) — handled cleanly by single merge. **+158 new tests** (1247 → 1405); 3 new ADRs (0041, 0042, 0043); 0 regressions.

## Branches & Commits

```
HEAD (casan/phase-4)
*merge*  merge: ws-4.2 marketplace + ws-4.5 auto-onboarding into casan/phase-4
c84d2f9  feat(ws-4.2): agent marketplace — API, pricing, billing, discovery, versioning, revenue share, quality gates, 22 seeds, UI, ADRs
d5a70bf  feat(ws-4.5): auto-onboarding wizard — data analyzer, pack suggester, skeleton generator, workflow draft, redaction, eval set, review gate, API routes, UI, ADR-0043
25184c9  ← Stage 1 DONE handoff
```

Per-WS branches preserved: `casan/ws-4.2-marketplace` (contains both Stage 2 commits — source of truth), `casan/ws-4.5-auto-onboarding` (Agent D's commit only — stale subset).

## Deliverables — WS 4.2 Agent Marketplace (Sub-agent C)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | Marketplace data model + migration (4 tables) | `services/runtime/migrations/marketplace.py` | ✅ |
| 2 | Marketplace API (browse / search / detail / publish / install / review / discovery / admin verify) | `services/api/routes_marketplace.py` | ✅ 22 tests |
| 3 | Quality gates for submission | `scripts/check-marketplace-agent.mjs` | ✅ exit 0 |
| 4 | Pricing models (5: free / one-time / subscription / usage / revenue-share) | `services/runtime/marketplace/pricing.py` | ✅ 10 tests |
| 5 | Billing adapters (Stripe / FPT Pay / Direct Invoice — mocked) | `services/runtime/marketplace/billing.py` | ✅ 8 tests |
| 6 | Discovery (featured / top-rated / trending) | `services/runtime/marketplace/discovery.py` | ✅ 8 tests |
| 7 | Versioning + auto-update (semver-aware) | `services/runtime/marketplace/versioning.py` | ✅ 13 tests |
| 8 | Revenue share calculator (FPT 30 / publisher 70) | `services/runtime/marketplace/revenue_share.py` | ✅ 8 tests |
| 9 | FPT Verified badge (admin verify / revoke + audit) | wired in API | ✅ |
| 10 | Marketplace UI (4 pages) | `services/ui/src/pages-next/marketplace/{Marketplace,ListingDetail,PublisherPortal,MyInstalls}.tsx` | ✅ |
| 11 | 22 seed agent templates | `services/marketplace/seed/*.json` | ✅ 22/22 valid |
| 12 | Seed loader dry-run | `scripts/seed-marketplace.py` | ✅ |
| 13 | ADR pricing & revenue share | `docs/roadmap/decisions/0041-marketplace-pricing-revenue-share.md` | ✅ |
| 14 | ADR marketplace architecture | `docs/roadmap/decisions/0042-marketplace-architecture.md` | ✅ |
| 15 | Publisher legal terms (draft) | `docs/sales/marketplace-publisher-terms.md` | ✅ `[DEFERRED-HUMAN]` legal review |
| 16 | Customer marketplace terms (draft) | `docs/sales/marketplace-customer-terms.md` | ✅ `[DEFERRED-HUMAN]` legal review |

## Deliverables — WS 4.5 Adaptive Auto-onboarding Wizard (Sub-agent D)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | Onboarding wizard backend (11 endpoints) | `services/api/routes_onboarding.py` | ✅ |
| 2 | Data analyzer (CSV/JSON profiling, PII detection) | `services/runtime/onboarding/data_analyzer.py` | ✅ |
| 3 | Vertical / pack suggester | `services/runtime/onboarding/pack_suggester.py` | ✅ |
| 4 | Skeleton generator (PEC pattern, DomainPack SDK) | `services/runtime/onboarding/skeleton_generator.py` | ✅ |
| 5 | Workflow draft generator (DSL v2) | `services/runtime/onboarding/workflow_draft_generator.py` | ✅ |
| 6 | Redaction policy auto-suggester | `services/runtime/onboarding/redaction_suggester.py` | ✅ |
| 7 | Eval golden-set generator | `services/runtime/onboarding/eval_set_generator.py` | ✅ |
| 8 | Human review gate (state machine + audit) | `services/runtime/onboarding/review_gate.py` | ✅ |
| 9 | Wizard UI + Review Queue UI | `services/ui/src/pages-next/onboarding/{OnboardingWizard,OnboardingReviewQueue}.tsx` | ✅ |
| 10 | E2E test (full flow) | `services/tests/test_onboarding_e2e.py` | ✅ 4 scenarios pass |
| 11 | ADR | `docs/roadmap/decisions/0043-adaptive-onboarding-architecture.md` | ✅ |

8 onboarding test files, 89 tests total.

## Stage 2 Exit Gate — Independent Verification

| # | Criterion | Result |
|---|---|---|
| 1 | Marketplace API tests | **22 passed** ✅ |
| 2 | Marketplace pricing/billing/discovery/versioning/revenue-share | **47 passed** ✅ |
| 3 | Onboarding tests (8 files incl e2e) | **89 passed** ✅ |
| 4 | Marketplace seed count ≥ 20 | **22** ✅ |
| 5 | Seed loader dry-run | **22/22 valid** ✅ |
| 6 | Quality gate script exits 0 | ✅ |
| 7 | Full suite (no regressions) | **1405 passed, 39 skipped** ✅ (+158) |
| 8 | Ruff | **All checks passed!** ✅ |
| 9 | ADRs 0041 / 0042 / 0043 | ✅ |

## Test Count Delta

- Stage 1 end: 1247 passed / 39 skipped
- Stage 2 end: **1405 passed / 39 skipped** (+158 new — 69 marketplace + 89 onboarding)
- 0 regressions

## Open / Deferred Items

| Tag | Item |
|---|---|
| `[DEFERRED-INFRA]` | Real Stripe / FPT Pay integration (mocked adapters ready) |
| `[DEFERRED-INFRA]` | Marketplace tables in production Postgres (migration ready) |
| `[DEFERRED-INFRA]` | DB-backed onboarding session store (currently in-memory) |
| `[DEFERRED-HUMAN]` | Publisher legal terms review |
| `[DEFERRED-HUMAN]` | Customer marketplace terms review |
| `[DEFERRED-CONTENT]` | 22 seeds are template-quality; production-grade testing pending |
| `[DEFERRED-DATA]` | LLM-enhanced analysis accuracy (v2 with adaptive router) |
| `[DEFERRED-FE]` | Full API integration in Onboarding wizard UI (currently structure-only) |

## Stage 3 Pre-flight

Stage 3 may now assume:
- Multi-region IaC (Stage 1 ws-4.1) + cross-domain orchestrator (Stage 1 ws-4.4) live
- Marketplace + 22 seed agents + 4 UI pages + quality gates ready
- Auto-onboarding wizard live with 11 backend endpoints + 8 generation modules + state-machine review gate
- 1405 tests passing, ruff clean
- Stage 3 must produce: WS 4.3 AI-native business model + WS 4.6 Continuous red-teaming + thought leadership + Final senior review + **Cấp 5 sign-off doc** (final phase!)

**Branch base for Stage 3**: `casan/phase-4` HEAD `<merged>`. Single sub-agent (Agent E) for combined WS 4.3 + 4.6 + final review.

---

**Status**: Stage 2 ✅ DONE. Proceeding to Stage 3 (final stage — Cấp 5 sign-off).
