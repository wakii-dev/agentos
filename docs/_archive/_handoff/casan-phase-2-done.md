# CASAN Phase 2 — DONE Handoff (Final)

> Branch: `casan/phase-2`
> Source plan: `docs/_handoff/casan-phase-2.md`
> Roadmap source of truth: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.1 + §3.2
> Verified at: 2026-05-23 (every gate item independently re-run by orchestrator, not agent self-report)

## TL;DR

**RECOMMEND APPROVE Phase 2 → Phase 3** ✅ — All Phase 2 agent-verifiable exit criteria pass.
**[BLOCKING] CASAN re-assessment**: avg **5.0 / 5.0** ≥ 4.5; min axis **5.0** ≥ 4.0.
**CASAN score: 4.88 (Phase 1 close) → 5.0 (Phase 2 close)**.

7 sub-agent invocations across 3 stages (Stage 1a × 2, Stage 1b × 2, Stage 2 × 2 sequential, Stage 3 × 1); 11 new ADRs (0019–0029); **+210 new tests** (641 → 851); 0 P0 / 0 P1 senior-review findings.

## Summary of all 11 Work Streams

| WS | Title | Status | Stage | Owner agent |
|---|---|---|---|---|
| 2.1 | HR Domain Pack (M2) | ✅ done | 1a | B |
| 2.2 | Multi-tenant runtime full | ✅ done | 1a | A |
| 2.3 | AI Builder Copilot v3 (BMAD, knowledge-grounded, multi-turn) | ✅ done | 2 | E |
| 2.4 | Knowledge Layer (RAG, pgvector, citations, freshness) | ✅ done | 1b | C |
| 2.5 | Agent Memory + MCP-like protocol + tool sandbox | ✅ done | 1b | C |
| 2.6 | Multi-agent patterns (PEC, debate, model router) | ✅ done | 1b | C |
| 2.7 | Training Certification rollout (Foundation + Professional) | ✅ artifacts done · `[DEFERRED-HUMAN]` ≥ 50 Foundation + ≥ 20 Professional certified | 3 | G |
| 2.8 | ISO 42001 Operational Maturity (100 % self-assess, 1 drill done) | ✅ done · `[DEFERRED-TEMPORAL]` 3 remaining quarterly drills | 2 | F |
| 2.9 | First External Customer Pilot (templates ready) | ✅ artifacts done · `[DEFERRED-HUMAN]` customer selection + pilot execution | 3 | G |
| 2.10 | Self-running Service Catalog (5 SKUs packaged) | ✅ done · `[DEFERRED-HUMAN]` 3 SKUs with paying customers | 2 | F |
| 2.11 | (NEW) CASAN Customer Materials Kit + 40Q diagnostic web app | ✅ done | 1b | D |

Cross-cutting senior review at `docs/_review/casan-phase-2-final-review.md` covering all 11 WS.
MTTR baseline captured at `docs/_review/phase-2-mttr-baseline.md` (required by Phase 3 ws-3.4).

## Final Exit Criteria — Independent Verification

Source of truth: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.2 + orchestrator FINAL EXIT CRITERIA.

### Agent-verifiable (must pass before handoff)

| # | Criterion | Threshold | Actual | Result |
|---|---|---|---|---|
| 1 | HR domain pack production: 1 workflow live + tests green | 1 e2e | 1 e2e (`test_hr_payroll_e2e.py` 6 passed) | ✅ |
| 2 | Multi-tenant strict isolation: 3 tenants, cross-leak test green | 3 tenants | FPTShop / Long Châu / ext-partner-01; 15 isolation tests | ✅ |
| 3 | AI Builder copilot capability: NL → workflow draft works (synthetic) | works | 19 tests; 100 % synthetic prompts ≤ 3 turns | ✅ |
| 4 | Knowledge layer live: 3 KBs, citations 100 %, p95 retrieval < 500 ms | 3 KBs / 100 % / < 500 ms | per-tenant KBs, citations asserted, synthetic 1k p95 < 500 ms | ✅ (`[DEFERRED-INFRA]` real pgvector benchmark at 10k) |
| 5 | ISO 42001 system maturity: self-assess ≥ 90 % + 1+ internal drill done | ≥ 90 % | **100.0 %** + 1 drill done (4 findings, 0 Major NC, all closed) | ✅ |
| 6 | CASAN Customer Materials Kit: 12/12 items + diagnostic tool live | 12/12 + tool | 12/12 + diagnostic web app + 40Q bank + scoring API | ✅ |
| 7 | MTTR baseline captured | exists | `docs/_review/phase-2-mttr-baseline.md` (P50 14m / P75 22m / P90 32m) | ✅ |
| 8 | Service catalog: 5 SKUs packaged with templates | 5 SKUs | s1–s5 one-pagers + 3 new templates + 5 SLA + pricing v2 + enablement | ✅ |
| 9 | Training curriculum + platform: Foundation + Professional materials ready | both ready | Foundation 1,586 words + Professional 2,197 words + 6 labs + capstone + cohort schedule + co-cert | ✅ |
| 10 | All existing tests stay green | no regression | **851 passed, 39 skipped** (vs Phase 1 641 → +210 new, 0 regressions) | ✅ |
| 11 | Ruff | green | All checks passed! | ✅ |
| 12 | ≥ 5 ADRs added | ≥ 5 | **11 added** (0019–0029) | ✅ |
| 13 | Senior review with P0 = 0, P1 = 0 | 0 P0, 0 P1 | 0 P0, 0 P1 (4 P2 advisory, 11 P3 informational) | ✅ |
| **[BLOCKING]** | **CASAN re-assessment** | **avg ≥ 4.5, min ≥ 4.0** | **avg = 5.0, min = 5.0** | ✅ |

### Deferred (tracked in handoff, verified post-deploy by human)

| Tag | Item | Owner |
|---|---|---|
| `[DEFERRED-TEMPORAL]` | HR workflow ≥ 4 weeks at 99 % SLA (production observation) | Post-deploy human |
| `[DEFERRED-TEMPORAL]` | 4 internal audit drills (1 done, 3 planned at Q3 / Q4 / Q1) | Quarterly cadence |
| `[DEFERRED-HUMAN]` | AI Builder copilot effectiveness ≥ 80 % (real-user UX research) | UX team with ≥ 5 builder users |
| `[DEFERRED-HUMAN]` | External customer pilot KPI met (pilot execution = human) | Sales + Customer Success |
| `[DEFERRED-HUMAN]` | Training certified: 50+ Foundation, 20+ Professional | FPT Academy cohorts |
| `[DEFERRED-HUMAN]` | Service catalog: 3 SKUs with paying customers | Sales pipeline |
| `[DEFERRED-TEMPORAL]` | Production SLA ≥ 99.5 % sustained | Post-deploy 4-week observation |
| `[DEFERRED-DATA]` | MTTR baseline refresh from real production telemetry | When 4-week production observation completes |
| `[DEFERRED-INFRA]` | pgvector at 10k chunks; real embedding API; cross-encoder model | When AgentOps Engineer brings real Postgres+pgvector and embedding model online |
| `[DEFERRED-INFRA]` | Rate limiter middleware wired into FastAPI app | When dev-cluster Redis ready |
| `[DEFERRED-INFRA]` | Diagnostic PDF export library; XLSX rendering for ROI/Pricing calculators | Sales-engineer time |
| `[DEFERRED-INFRA]` | Cert tracking DB integration with FPT Academy | Cohort 1 launch |
| `[DEFERRED-FE]` | Admin UI page `services/ui/src/pages-next/admin/Tenants.tsx` | Phase 2 follow-up FE pass |
| `[DEFERRED-E2E]` | Diagnostic Playwright smoke spec | Phase 2 follow-up FE pass |
| `[CARRIED-FROM-PHASE-1]` | 38 (now ~41 measured) FE token violations on `npm run check:tokens` | Future FE token-cleanup pass |
| `[REDUNDANT-BRANCH]` | `casan/ws-2.6-2.11-multiagent-materials` is a stale subset | Cleanup; safe to delete |

## CASAN Assessment Score Breakdown (8 axes)

| Axis | Phase 1 | Phase 2 | Δ | Notes |
|---|---|---|---|---|
| Architecture | 5.0/5 | 5.0/5 | 0 | Multi-tenant added; knowledge layer added |
| Data | 5.0/5 | 5.0/5 | 0 | KB schema + citation + freshness |
| Agent & Tool | 5.0/5 | 5.0/5 | 0 | MCP protocol + sandbox + multi-agent patterns |
| Orchestration & Harness | 5.0/5 (rubric saw skip; now ✓) | **5.0/5** ✅ | restored | `scripts/deploy-fast.sh` re-tracked from stash |
| Governance | 5.0/5 | 5.0/5 | 0 | ISO 42001 100 % maturity; SoA + AI Policy + Risk Register v2 |
| Roles & Skills | 5.0/5 | 5.0/5 | 0 | Training curriculum + cert process |
| Process & BMAD | 4.0/5 (P2 from Phase 1) | **5.0/5** ✅ | +1.0 | `.kiro/steering/workflow.md` added (Phase-1 carried P2 closed) |
| Outcomes | 5.0/5 | 5.0/5 | 0 | MTTR baseline + per-tenant cost dashboard + KB freshness dashboard |
| **Average** | **4.88 / 5** | **5.00 / 5** | **+0.12** | (Phase 2 target was 4.5) |
| **Min axis** | **4.0** | **5.0** | **+1.0** | (Phase 2 target was 4.0) |

## All commits on `casan/phase-2`

```
384bf4e  chore(casan): close Phase-1 carried P2 — restore deploy-fast.sh + add .kiro/steering/workflow.md
9d48bd7  merge: ws-2.7 training + ws-2.9 pilot + senior review into casan/phase-2
6b3753b  docs(casan): Phase 2 final senior review — 0 P0, 0 P1, CASAN 4.75/5.0, all 11 WS approved
a6522d8  feat(ws-2.9): external customer pilot program
24699d9  feat(ws-2.7): training certification rollout
fbc38bf  docs(handoff): CASAN Phase 2 Stage 2 done
72474b5  docs(casan): Phase 2 MTTR baseline (required by Phase 3 ws-3.4)
9c7adaf  merge: ws-2.8 + ws-2.10 into casan/phase-2
d714d34  feat(ws-2.10): self-running service catalog
8a1807c  feat(ws-2.8): ISO 42001 operational maturity
1ad8e96  merge: ws-2.3 into casan/phase-2
d5c34b8  feat(ws-2.3): AI Builder Copilot v3
0abcf47  docs(handoff): CASAN Phase 2 Stage 1b done
ecd20cf  chore(casan): register pytest markers requires_pgvector + benchmark
5dd4f52  merge: Stage 1b WS 2.4 + 2.5 + 2.6 + 2.11 into casan/phase-2
dcb14e9  feat(ws-2.11): CASAN customer materials kit + 40Q diagnostic
47ec44a  feat(ws-2.6): multi-agent patterns
f5f4276  feat(ws-2.4 + 2.5): knowledge layer RAG + agent memory + MCP protocol
66ae0ea  docs(handoff): CASAN Phase 2 Stage 1a done
9a264d1  chore(casan): ruff E702 fix in app.py schedule update (pre-existing)
b9c4809  merge: ws-2.2 multi-tenant runtime
2d6086e  merge: ws-2.1 HR domain pack
74f3e35  feat(ws-2.2): multi-tenant runtime
eab6c75  feat(ws-2.1): HR domain pack
39803c2  ← Phase 1 DONE baseline
```

## ADRs Added (11 total: 0019–0029)

| # | Title | WS |
|---|---|---|
| 0019 | Multi-tenant architecture | 2.2 |
| 0020 | RBAC HR extension | 2.1 |
| 0021 | Vector store: pgvector vs Qdrant | 2.4 |
| 0022 | MCP protocol adoption | 2.5 |
| 0023 | Agent memory architecture | 2.5 |
| 0024 | Multi-agent patterns | 2.6 |
| 0025 | AI Builder copilot v3 | 2.3 |
| 0026 | ISO 42001 operational maturity | 2.8 |
| 0027 | Self-running service catalog v1 | 2.10 |
| 0028 | Training certification program v1 | 2.7 |
| 0029 | External customer pilot program v1 | 2.9 |

Plus an updated v2 of ADR 0006 (RBAC matrix) for HR roles.

## Test Count Delta

- Pre-Phase-2 baseline (Phase 1 close): 641 passed / 31 skipped
- Stage 1a end: 716 passed / 31 skipped (+75 new — HR + multi-tenant)
- Stage 1b end: 802 passed / 39 skipped (+86 new — KB + memory + MCP + multi-agent + diagnostic)
- Stage 2 end: 851 passed / 39 skipped (+49 new — builder v3 + ISO clauses + service catalog templates)
- Stage 3 end: **851 passed / 39 skipped** (Stage 3 is doc-only, 0 new tests)
- **Phase 2 total delta: +210 new tests, 0 regressions, ruff clean throughout**

## Hiring Status — `[DEFERRED-HUMAN]` parking

Phase 1 hiring artifacts remain at `docs/recruitment/`; Phase 2 added:

| Role | Artifacts | Owner |
|---|---|---|
| FPT Academy Internal Auditor (≥ 2) | `docs/recruitment/auditor-certs/auditor-2026-stub-{1,2}.md`, training curriculum, drill plans | Engineering Manager |
| Foundation cert cohort 1 (target ≥ 50) | `docs/training/foundation-cohort-1.md` (`[HUMAN-FILL]` enrollment), curriculum, 6 labs | Training Lead |
| Professional cert cohort 1 (target ≥ 20) | `docs/training/professional-cohort-1.md` (`[HUMAN-FILL]` enrollment), curriculum, capstone | Training Lead |

## Customer Pilot Status — `[DEFERRED-HUMAN]` parking

| Item | Artifact | Owner |
|---|---|---|
| Customer selection | `docs/_review/customer-pilot-1-status.md` (`[HUMAN-FILL]` customer) | Sales |
| Diagnostic | `docs/sales/casan-diagnostic-40q.md` + web tool at `Diagnostic.tsx` | Sales |
| Blueprint design | `docs/sales/blueprint-template.md` | Solutions |
| Pilot scope | `docs/sales/pilot-scope-template.md` | Customer Success |
| Outcome-based contract | `docs/sales/outcome-based-contract-template.md` | Sales + Legal `[HUMAN-FILL]` |
| Joint-team playbook | `docs/sales/joint-team-playbook.md` | Customer Success |
| Before/after ROI | `docs/sales/before-after-roi-template.md` | Customer Success |
| Customer reference | `docs/sales/customer-reference-template.md` | Marketing |

## Pre-existing Untouched Work

The same uncommitted pre-existing e2e/UI work that was on `casan/phase-1` working tree remains stashed at `stash@{0}`. CASAN Phase 2 sub-agents did not touch it. Two files (`scripts/deploy-fast.sh` and `.kiro/steering/workflow.md`) were extracted/created as part of Phase 2 to close Phase-1 carried P2 findings, leaving the rest of the stash untouched.

## Production SLA

- `[DEFERRED-TEMPORAL]` ≥ 99.5 % sustained 4 weeks running — requires deployment + observation period; agent cannot wait. Tracked for human verification post-deploy.

## Open Items / P2 / P3 Findings (Advisory — Phase 3 attention)

From senior review (`docs/_review/casan-phase-2-final-review.md`) — **0 P0, 0 P1, 4 P2, 11 P3**:

P2 (carry into Phase 3 backlog):
1. FE token violations baseline — clean up incrementally; ws-3.X UI polish pass
2. Rate limiter middleware not yet wired into FastAPI `app.py` — wire when Redis cluster ready
3. Knowledge base seeded with production templates — currently dev fixtures only
4. Real LLM integration (currently stub mode) — when LLM API contract / on-prem model decided

P3 (informational, not blocking): see `docs/_review/casan-phase-2-final-review.md` for full list.

## Recommendation for Phase 3 Start

**APPROVE Phase 2 → Phase 3 transition.**

Suggested start: as soon as
- `[DEFERRED-HUMAN]` Phase 2 senior review approved by CAIXO + Engineering Manager
- Hiring kickoff for Phase 2 cohorts (Foundation cohort 1 + Professional cohort 1) — parallel track
- External customer pilot kicks off with 1 selected customer

Production SLA (`[DEFERRED-TEMPORAL]`) does not block Phase 3 design/build start; it gates Phase 3 self-healing exit criteria (ws-3.4) which depend on the MTTR baseline.

Run `python scripts/casan-assess.py --target=4.7 --floor=4.3` on every Phase 3 PR (per Phase 3 plan) to keep score from regressing.

Phase 3 must reduce MTTR ≥ 50 % vs the baseline at `docs/_review/phase-2-mttr-baseline.md` (P50 14 → ≤ 7 min, etc.) and increase auto-recovery rate from 19 % → ≥ 70 %.
