# Senior Review — Signoff

Date: 2026-05-17
Reviewer: Senior Staff (doc-only review)
HEAD reviewed: `6d5c043`

## Documents reviewed (14 docs, 5,468 total lines)

| # | Document | Lines | Verdict |
|---|----------|-------|---------|
| 1 | `HO_AgentOps_Platform_Roadmap_Architecture.html` | 2282 | Approved-with-comments (forward links added; quantified SLO/RPO/RTO/cost numbers still PM-input pending) |
| 2 | `docs/adr/HO_AgentOps_Multi_Agent_Workflow_ADR.html` | 76 | Approved |
| 3 | `docs/design/HO_AgentOps_MVP_SDD.html` | 287 | Approved-with-comments (superseded callout added; original prose retained for traceability) |
| 4 | `docs/design/HO_AgentOps_Post_MVP_SDD.html` | 163 (now ~175 with mapping note) | Approved |
| 5 | `docs/design/SDD-platform-foundation.md` | 61 (now ~78) | Approved |
| 6 | `docs/plans/HO_AgentOps_Architecture_Board_Multi_Agent_Workflow.html` | 524 | Approved |
| 7 | `docs/plans/HO_AgentOps_MVP_Implementation_Plan.html` | 606 | Approved-with-comments (status overlay added; body of plan retained as historical) |
| 8 | `docs/plans/HO_AgentOps_Next_Execution_Plan.html` | 533 | Approved-with-comments (superseded banner; retained as historical) |
| 9 | `docs/plans/_archive/pm/HO_AgentOps_Next_Execution_Plan_v2.html` | 460 | Approved |
| 10 | `docs/plans/HO_AgentOps_Post_MVP_Plan.html` | 300 | Approved-with-comments (superseded banner; legacy paths repointed) |
| 11 | `docs/verification/acceptance-evidence.md` | 10 | Approved |
| 12 | `docs/verification/blockers.md` | 54 (now ~62) | Approved |
| 13 | `docs/verification/pod-cleanup.md` | 75 | Approved |
| 14 | `docs/verification/progress.md` | 37 | Approved |

## Patches applied (Pass 2)

1. **ADR** — verified earlier patches: legacy `frtai-af/.../einvoice/*` path repointed to `services/domain/tax_reconciliation/einvoice/*`; "planned `policy.py`" qualifier dropped (Sprint Next-1 ships it).
2. **MVP_SDD** — superseded callout at top; Context prose updated; new File-Changes row for `services/domain/tax_reconciliation/`; Verification block refreshed to 17/05/2026 / 59 passed / 1 skipped (the 15/05/2026 13/13 entry kept as historical).
3. **Post-MVP Plan** — superseded banner; 4 legacy-path references re-pointed (frtai-core/frtai-af call-outs; einvoice/resubmit_action.py; full-repo pytest comment; verification step 8).
4. **blockers.md** — "Mitigations applied" section re-framed as historical sandbox workarounds with an explicit scope tag stating they are never active in the Helm/k8s production path (cluster pins Postgres/Keycloak/Temporal/MinIO via Helm values; `AGENTOPS_DEV_AUTH=0`).
5. **Next_Execution_Plan v1** — superseded-by-v2 banner.
6. **MVP Implementation Plan** — 2026-05-17 status overlay listing closed epics (6/6 AC, Phase 0/1/2/3, domain port, RBAC, OTel, CI).
7. **Roadmap** — forward links to Architecture Board / ADR / MVP_SDD / Post-MVP_SDD / Foundation SDD / Next_Execution_Plan_v2; explicit TODO callout for quantified SLO/retention/DR/RPO/RTO/cost (no numbers invented).
8. **SDD-platform-foundation.md** — production-posture callout with explicit Helm env-var overrides (`AGENTOPS_DEV_AUTH=0`, `AGENTOPS_DB_URL=postgresql://…`, `AGENTOPS_S3_ENDPOINT=http://minio…`).

Pass 3 — added Sprint nomenclature mapping note to Post-MVP SDD ("Sprint 1/2/3" ↔ "Sprint Next-1/-2").

All edits carry inline `<!-- senior-review 2026-05-17: ... -->` markers for diff reviewability.

## Residual risks

- **Quantified non-functional targets are still absent from the roadmap.** SLOs (availability, latency, error budget), data-retention policies (artifacts, audit, screenshots, Session Vault), DR posture (RPO / RTO, multi-region), capacity / cost model, and a formal threat-model artifact are not documented anywhere I could find. The roadmap now has a TODO callout but the numbers must come from PM/CTO.
- **Multi-tenancy and PII handling** are implicit across the docs. The Finance MVP scope keeps it contained, but expansion to HR/Procurement (open question #6 in Post-MVP Plan) will need an explicit statement.
- **Real-portal e-invoice resubmit** still depends on a mock portal in CI; full production verification requires a portal-side fixture and a nightly job with secrets injection.
- **Roadmap document is ~2,300 lines** — long for a single-file artifact; consider splitting into roadmap / architecture-reference at the next refresh (cosmetic, not blocking).
- **HTML docs are hand-authored**, so future automated link/anchor validation would be helpful (out of scope for doc-only patches).

## Items needing PM / human input (escalations)

1. **SLO targets** — availability, latency p50/p95/p99, error-budget burn policy.
2. **Retention policy** — artifacts, audit events, screenshots, Session Vault keys. Required for GDPR-adjacent posture.
3. **DR / RPO / RTO** — multi-region scope, backup cadence, recovery objectives.
4. **Capacity & cost model** — per-tenant baseline, scaling assumptions for HR / Procurement onboarding.
5. **Threat model artifact link** — formal STRIDE/LINDDUN doc for Session Vault and approval flow.
6. **LLM provider approval** — Anthropic vs Azure OpenAI for Finance data (open question in Post-MVP Plan).
7. **FCI Keycloak** — realm URL, group-claim mapping, admin contact.
8. **Persona ownership** — Finance approver/auditor for UAT.

## Final verdict

**Approved-with-comments.** All 8 material gaps from `gap_matrix.md` are patched. The doc set is now internally consistent on:

- Module paths (`services/domain/tax_reconciliation/` is canonical; legacy `frtai-*` packages are clearly labelled historical).
- Production posture (Helm-on-k8s with Postgres/Keycloak/Temporal/MinIO; SQLite/filesystem/dev-JWT are local-only fallbacks, never production).
- Sprint nomenclature (mapping note in Post-MVP SDD).
- Cross-document forward links (Roadmap → ADR / SDDs / Plans).

The residual escalations above are PM-input dependent and cannot be closed by doc-only patches; they are listed for the next planning cycle.

No code, infra, or CI files were touched (per scope). No new stale `frtai-core` / `frtai-af` / `frt-aix-bo-af` references were introduced; remaining occurrences are inside historical / supersession callouts and inline review comments.
