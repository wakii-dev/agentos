# UX Decisions Sign-off — Sprint 13 PO Defaults (D8)

**Date:** 2026-05-18
**PM:** Phạm Đăng Khôi
**PO:** Finance Domain Lead (signature pending wet-ink confirmation)
**Source plan:** [sprint-13-ux-foundation-plan.html](../plans/sprint-13-ux-foundation-plan.html)
**Decision board reference:** D8 in [MORNING_REPORT.md §4](../_overnight/MORNING_REPORT.md)

## Scope

5 default UX/product choices proposed in round-2 (2026-05-17) by the FE-stack assessment + UX strategy. PM is locking them in so Sprint 13 can finalize and Sprint 14/15 + UAT Finance can proceed.

## Decisions

### 1. Multi-tenant theming
- **House default (FRT):** Slate `#0F172A` — admin / cross-tenant surfaces.
- **FPTShop tenant:** Orange `#F37021`.
- **Long Châu tenant:** Medical blue `#0066B3`.
- **Functional accent (tenant-stable):** Teal `#007a78` — links, focus ring, success badge.
- **Mechanism:** `[data-tenant]` attribute pre-painted in `TenantProvider` reading Keycloak group claim; `[data-theme]` for light/dark.
- **Source:** [docs/ux/ux-strategy-and-gap-analysis.md §9.0](../ux/ux-strategy-and-gap-analysis.md).
- **Rationale:** Single brand color would collide with one subsidiary or feel foreign to both. Teal accent decoupled so interactive behavior is predictable across tenants.

### 2. Hybrid SSO
- **Default:** Microsoft Entra federated via Keycloak.
- **Fallback:** Local Keycloak credentials (break-glass for IT ops + offline scenarios).
- **Sprint 13 plan task:** E5 (3 days, FE + IT).
- **Rationale:** Matches FRT corporate IT policy (Entra is corporate IdP) without coupling internal-only roles to external identity.

### 3. Approval reason taxonomy
- **5 categories:** `compliance`, `risk`, `data_quality`, `process_exception`, `other`.
- **Free-text:** required, minimum 10 characters.
- **Validation:** both client (UI form) AND server (POST /approvals/:id/decide) — never client-only.
- **Analytics:** category + length emitted as telemetry event for funnel analysis.
- **Sprint 13 plan task:** E8 (2 days, BE + FE).
- **Rationale:** Free-text-only loses segmentation value; pre-defined only blocks edge cases. Hybrid keeps both.

### 4. Push channels (Sprint 13 scope)
- **In-scope:** In-app notification center + email.
- **Out-of-scope this sprint:** Microsoft Teams, Zalo, SMS.
- **Future:** Teams/Zalo defer to Sprint 15+ (separate infra integration).
- **Rationale:** Email is universal fallback; in-app drives realtime engagement. Teams/Zalo require app registrations + tenant approvals that don't fit Sprint 13 timeline.

### 5. UI telemetry retention
- **Retention period:** **90 days** for clickstream + funnel events.
- **Storage:** Existing OTel collector → Grafana (Sprint 13 plan task E9).
- **Rationale:** Q7 in UX strategy proposed 30/90/365. 90 covers ≥ 1 sprint cycle of SUS analysis without long-term PII accumulation. Conservative under VN data-protection norms while preserving 1-quarter pattern visibility.

## Open follow-ups

- PO wet-ink signature on this doc in the next standup → remove `TODO: PO confirm` from sprint-13 plan §Inputs/assumptions (will be done by PM after standup).
- DPO review of 90-day retention: PM to email DPO for written ack within the week. If DPO returns < 90 days requirement, this doc gets a v2 with the agreed shorter window.
- Tenant theming preview-other-tenant feature: gated by `governance.admin` role only — confirm with Security in next sprint.

## Approval log

| Date | Role | Name | Decision |
|------|------|------|----------|
| 2026-05-18 | PM | Phạm Đăng Khôi | Proposed defaults locked pending PO signature |
| (pending) | PO Finance | TBD | TBD |
| (pending) | DPO | TBD | TBD (item #5 only) |
