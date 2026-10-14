# Senior Review — Gap Matrix

Date: 2026-05-17
Reviewer: Senior Staff (review pass)
Scope: 14 files, 5,468 lines total.

Legend per dimension cell:
- OK = correct, complete, consistent.
- STALE = doc lags code/infra reality.
- MISSING = expected senior-grade content absent.
- INCONSISTENT = conflicts with another doc.

| # | Document | Lines | Correctness | Completeness | Feasibility | Consistency | Material gaps (→ status) |
|---|----------|-------|-------------|--------------|-------------|-------------|--------------------------|
| 1 | `HO_AgentOps_Platform_Roadmap_Architecture.html` | 2282 | OK — strategic, infra-agnostic | MISSING: explicit SLO targets, capacity/cost model, DR/RPO/RTO, threat-model artifact link, multi-tenancy/PII statement | OK — phased | OK | (a) No forward link to MVP_SDD / Post-MVP_SDD / ADR → PATCH next-steps; (b) No quantified SLO/retention numbers; → escalate (PM input) |
| 2 | `docs/adr/HO_AgentOps_Multi_Agent_Workflow_ADR.html` | 76 | STALE — references `frtai-af/.../einvoice/*` (legacy path); `policy.py` already exists but is described as "planned" | OK for ADR format | OK | INCONSISTENT with Post-MVP SDD migration note | (a) Fix legacy path → PATCH; (b) Drop "planned" qualifier on policy.py → PATCH |
| 3 | `docs/design/HO_AgentOps_MVP_SDD.html` | 287 | STALE — "reusable core primitives in `frtai-core` and Finance domain package in `frtai-af`" no longer true; verification block dated 15/05/2026 still cites legacy pytest collection failure | OK for MVP scope | OK | INCONSISTENT with Post-MVP SDD + progress.md | (a) Replace `frtai-core`/`frtai-af` description → PATCH; (b) Mark superseded portion → PATCH; (c) Update verification block to reflect 16/05/2026 25/25 → PATCH |
| 4 | `docs/design/HO_AgentOps_Post_MVP_SDD.html` | 163 | OK — explicitly records migration | OK | OK | OK | None material |
| 5 | `docs/design/SDD-platform-foundation.md` | 61 | OK — labels SQLite/filesystem as MVP fallback, Postgres/MinIO as production target (matches code defaults + helm values) | MISSING: explicit pointer that production Helm values override `AGENTOPS_DEV_AUTH=0`, `AGENTOPS_DB_URL=postgresql://…`, `AGENTOPS_S3_ENDPOINT=http://minio…` (so reader knows the fallback never runs in cluster) | OK | OK | (a) Add production-config callout → PATCH |
| 6 | `docs/plans/HO_AgentOps_Architecture_Board_Multi_Agent_Workflow.html` | 524 | OK — strategic decision pack | OK | OK | OK | None material |
| 7 | `docs/plans/HO_AgentOps_MVP_Implementation_Plan.html` | 606 | OK — original plan; outcomes now realised | MISSING: status overlay showing what's now done (Sprint Next-1/-2 closed most epics) | OK | OK | (a) Add "current status (2026-05-17)" callout → PATCH |
| 8 | `docs/plans/HO_AgentOps_Next_Execution_Plan.html` | 533 | OK — v1, superseded by v2 + Sprint Next-1/-2 work | OK | OK | INCONSISTENT — could be read as still-active without note | (a) Mark superseded by v2 → PATCH |
| 9 | `docs/plans/_archive/pm/HO_AgentOps_Next_Execution_Plan_v2.html` | 460 | OK — matches reality | OK | OK | OK | None material |
| 10 | `docs/plans/HO_AgentOps_Post_MVP_Plan.html` | 300 | STALE — 4 occurrences of legacy paths (`frtai-core/frtai-af`, `frtai-af/.../einvoice/resubmit_action.py`, full-repo pytest comment, screenshots TODO); status snapshot fixed at 15/05/2026 | OK | OK | INCONSISTENT with Post-MVP SDD (which marks DONE) | (a) Patch legacy paths → PATCH; (b) Add "status superseded by Sprint Next-2 evidence in Post-MVP SDD" callout → PATCH |
| 11 | `docs/verification/acceptance-evidence.md` | 10 | OK | OK | OK | OK | None |
| 12 | `docs/verification/blockers.md` | 54 | STALE — "Mitigations applied" section still lists SQLite/filesystem/Dev-JWT as the mitigation, without noting they are now opt-in defaults overridden by Helm; sandbox blocker framing is historical only | MISSING: explicit "no longer applies" header on Mitigations block | OK | INCONSISTENT with user constraint (no SQLite/filesystem/dev-JWT shortcuts in cluster) — but factually true that they remain as the local-only defaults; needs clarifying header | (a) Re-frame mitigations as "historical sandbox workarounds, never used in Helm/k8s path" → PATCH |
| 13 | `docs/verification/pod-cleanup.md` | 75 | OK | OK | OK | OK | None |
| 14 | `docs/verification/progress.md` | 37 | OK | OK | OK | OK | None |

## Top material gaps prioritised

| Rank | Gap | Severity | Action |
|------|-----|----------|--------|
| 1 | ADR cites `frtai-af/.../einvoice/*` and "planned `policy.py`" — both stale | High | → DONE (already patched in ADR before Pass 2 resumption) |
| 2 | MVP_SDD describes `frtai-core`/`frtai-af` as current package structure | High | → DONE (superseded banner + Context prose updated + File-Changes row added + Verification block refreshed to 17/05/2026 / 59 passed) |
| 3 | Post-MVP Plan has 4 stale legacy-path references and stale status snapshot | High | → DONE (superseded banner at top + 4 legacy path/test references re-pointed to `services/domain/tax_reconciliation/`) |
| 4 | blockers.md "Mitigations applied" reads as if SQLite/filesystem/Dev-JWT are the production posture | High | → DONE (re-framed as historical sandbox workarounds; Helm/k8s production posture stated explicitly) |
| 5 | Next_Execution_Plan v1 lacks superseded marker | Medium | → DONE (banner added pointing to v2 + Sprint Next-1/-2) |
| 6 | MVP Implementation Plan lacks current-status overlay | Medium | → DONE (2026-05-17 status callout added with closed epics) |
| 7 | Roadmap lacks forward links to ADR/SDDs/plans + quantified SLO/retention/DR numbers | Medium-High | → DONE for forward links; quantified SLO/RPO/RTO/cost escalated to PM in signoff (TODO callout added in Roadmap) |
| 8 | SDD-platform-foundation does not state that production Helm values pin Postgres/MinIO/Keycloak | Medium | → DONE (production-posture callout added with explicit env-var overrides) |

## Cross-cutting checks

- **Tech-stack consistency** — `Temporal`, `LangGraph`, `Playwright`, `Keycloak`, `Postgres`, `MinIO`, `OpenTelemetry` referenced consistently across roadmap, plans, ADR, SDDs, helm values. OK.
- **Sprint nomenclature** — "Sprint Next-1" and "Sprint Next-2" appear in commits + Post-MVP SDD + Next Execution Plan v2. Earlier plans (Post-MVP Plan, Next Execution Plan v1) use "Sprint 1/2/3" — not contradictory but worth a mapping note. (Low severity — will mention in signoff.)
- **Agent taxonomy (7 kinds / 4 families)** — Architecture Board doc §3, ADR §Taxonomy, and `services/runtime/agents/__init__.py` all agree. OK.
- **Module paths** — services/api, services/runtime, services/domain/tax_reconciliation, services/ui, infra/helm/{agentops-api,agentops-worker,agentops-ui,bootstrap} — accurate in Post-MVP SDD and Next Execution Plan v2; stale in MVP_SDD, Post-MVP Plan, ADR.
- **No SQLite/dev-JWT/filesystem reference is presented as the production design** — code defaults exist for local dev/test only; Helm values pin Postgres/Keycloak/MinIO and set `AGENTOPS_DEV_AUTH=0`. blockers.md and SDD-platform-foundation need a sentence saying so explicitly.

Status of each gap is updated inline above as patches land in Pass 2.
