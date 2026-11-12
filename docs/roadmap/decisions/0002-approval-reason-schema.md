# ADR-0002 — Approval reason schema: `{reason_category, reason_note}`

**Status:** Accepted (auto-locked)
**Superseded in part by ADR-0104** (2026-11-12, `0104-approval-decision-note.md`): no reason category in the UI; the note is optional on approve and required (≥ 10 characters) only on reject.
**Auto-lock rationale:** Single decision-maker (vendor.01@frt.vn) + audit-based: the shape `{reason_category, reason_note}` is already shipped in `services/api/app.py:421-453` (`ApprovalDecision` Pydantic model + `/approvals/{approval_id}/decide` route) and consumed by `services/ui/src/pages-next/Approvals.tsx:22-147` (`REASON_CATEGORIES` enum + `api.decide(...)` call). This ADR codifies what exists; no new design.
**PM revisit deadline:** 2026-06-19 (30 days from 2026-05-20)
**Date:** 2026-05-20
**Decider:** vendor.01@frt.vn
**Affected pillars / streams:** Pillar 03 (FE/UX — S13 Phase 1A, S15 offline approvals) · Pillar 04 (BE — MA-4 GovernanceAgent, Temporal signal payload)
**Related plan(s):** `docs/plans/roadmap-reset-master-plan.html` §4 row D-002 · `docs/design/ma-4-governance-and-audit-sdd.html`

---

## Context

Across the project (S13 Phase 1A, S15 offline approvals, MA-4 GovernanceAgent, audit drilldown) the approval reason payload has been described inconsistently in design docs. The actual ship implementation went one way; downstream design docs (and some draft tickets) describe a different `{category, note}` shape with different category vocabulary. Without an ADR, every new approval-related work item re-litigates the field names and category vocabulary, and Temporal signals + audit logs risk fan-out drift.

**Audit evidence (the source of truth — code already deployed):**

- `services/api/app.py:421-427` — `ApprovalDecision(BaseModel)` declares `reason_category: str | None` (comment: `compliance | risk | data_quality | process_exception | other`) and `reason_note: str | None`. Field names are snake_case.
- `services/api/app.py:444-453` — request handler composes a legacy `comment` from the two structured fields (prefix `[category] note`) for backward compatibility, and forwards both structured fields verbatim into the Temporal signal `approve` payload + audit log.
- `services/ui/src/pages-next/Approvals.tsx:22-23` — `REASON_CATEGORIES = ['compliance', 'risk', 'data_quality', 'process_exception', 'other'] as const` and `type ReasonCategory = typeof REASON_CATEGORIES[number]`.
- `services/ui/src/pages-next/Approvals.tsx:104-106` — `api.decide(id, status, { reason_category, reason_note })`; mutation typed payload mirrors BE.
- `services/ui/src/pages-next/Approvals.tsx:127-147` — validation rule: `category` required, `note.length >= 10`.

**Call sites NOT yet on the structured shape (need migration — see Implementation Tasks):**

- `services/ui/src/components/composite/ApprovalCard.tsx:1-41` — current composite renders `{title, summary, status}` and Approve/Reject buttons but does NOT collect reason at all (TODO comment line 22). When this card is reused on mobile / inbox surfaces it MUST collect reason before calling the mutation.
- `services/ui/src/hooks/useOfflineApprovals.ts` — offline queue must persist `{reason_category, reason_note}`; verify shape matches when W2.x picks up.

## Decision

All approval decisions (approve / reject) submitted to `POST /approvals/{approval_id}/decide` MUST carry the structured pair `{reason_category, reason_note}` in addition to the top-level `status`.

- `reason_category` MUST be one of the closed enum:
  `compliance | risk | data_quality | process_exception | other`
  exact spelling, lowercase, snake_case for `data_quality` and `process_exception`.
- `reason_note` MUST be a free-text string ≥ 10 characters (FE-enforced; BE accepts shorter but logs a warning — see Implementation Tasks).
- Legacy `comment` field stays accepted for backward compatibility but is deprecated; new clients SHOULD send the structured pair.
- The Temporal signal payload (`approve` workflow signal) and audit log MUST include both structured fields verbatim alongside the composed legacy `comment`.
- All UI surfaces that emit an approval decision (Approvals page, ApprovalCard, offline queue, command palette quick-action) MUST collect both fields BEFORE enabling the submit button.

Note: this ADR does NOT change the FE seed username `admin.platform` vs role string `platform.admin` mismatch (see ADR-0006 for RBAC inventory).

## Consequences

### Positive
- Audit log rows become machine-queryable by category — enables `category` facet in `/audit` filters.
- Governance agents (MA-4) can branch on `reason_category` without parsing the free-text `comment`.
- Mobile / offline surfaces get a clear contract — eliminates the "what do we send?" stalls.

### Negative
- All existing approval UI variants (card, swipe, command palette) MUST be migrated to collect category — see Implementation Tasks.
- Closed enum means adding a new category is a follow-up ADR (intentional friction; prevents drift).

### Neutral
- Field name lives in snake_case across both BE and FE for parity — opposite of the FE convention to camelCase response keys. The mutation payload keeps snake_case explicitly; the `api.ts` layer should NOT camelCase-transform these.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | `{category, note}` (drop `reason_` prefix) | Auto-locked: BE + FE already ship `reason_category` / `reason_note`. Renaming = breaking change for zero benefit. |
| A2 | Free-text `comment` only (status quo before D8) | Auto-locked away by current ship code. Was the source of audit-query pain. |
| A3 | Open enum / user-defined categories | Rejected: defeats the audit-query goal; categories must be governance-approved. |

## Implementation Tasks

### Backend (`services/api/`, `services/runtime/`)
- `services/api/app.py:421-427` — Tighten `ApprovalDecision.reason_category` to a `Literal["compliance","risk","data_quality","process_exception","other"]` (Pydantic v2 `Literal`). Currently typed as `str | None`. Reject unknown categories with HTTP 422.
- `services/api/app.py:445-453` — Add a server-side warning log when `reason_note` is `None` or shorter than 10 chars but the request was accepted (back-compat path). Increment `agentops.approvals.short_reason_note` counter (W2.x telemetry).
- `services/runtime/activities/governance.py` — When governance policy_evaluate receives a decision context including `reason_category`, persist it into `policy_decisions.reason_category` column (schema migration needed; coordinate with Phase 4C policy engine).

### Frontend (`services/ui/src/`)
- `services/ui/src/components/composite/ApprovalCard.tsx:1-41` — Extend props to accept `{category, note, onCategoryChange, onNoteChange}` and render the same `<Select>` + `<Textarea>` used in `Approvals.tsx`. Submit button disabled until both valid.
- `services/ui/src/components/composite/SwipeableApprovalCard.tsx` — Same migration; swipe gesture MUST open a reason modal before commit.
- `services/ui/src/hooks/useOfflineApprovals.ts` — Persist `{reason_category, reason_note}` in IndexedDB queue payload; replay must include them.
- `services/ui/src/lib/api.ts` (or `api.js` until typed): keep `decide(id, status, payload)` signature; ensure no camelCase transform on these snake_case keys.
- `services/ui/src/i18n/messages.*.ts` — Add localized labels for each category: `approvals.reason.category.compliance`, `…risk`, `…data_quality`, `…process_exception`, `…other`.

### Tests
- `services/tests/test_approvals.py` (new or extend) — Reject `reason_category="invalid"` with 422; accept the 5 valid values; verify Temporal signal payload contains both structured fields.
- `services/ui/src/__tests__/ApprovalCard.test.tsx` — Submit button disabled until both valid; verifies `onDecide` payload shape.
- E2E: `services/ui/src/__tests__/Approvals.test.tsx` — already covers the page; extend to swipe + offline replay.

### Documentation
- `docs/conventions/api-contract.md` (W2.1 will create) — Add "Approval decision payload" section quoting this ADR.
- `docs/conventions/ux-design-system.md` (W2.1) — Document the reason modal pattern.

## References

- Plan: `docs/plans/roadmap-reset-master-plan.html` §4 row D-002
- SDD: `docs/design/ma-4-governance-and-audit-sdd.html` (existing); `docs/design/roadmap-reset-master-sdd.html` W1.2 section
- Code evidence: `services/api/app.py:421-453`, `services/ui/src/pages-next/Approvals.tsx:22-147`
- Related ADRs: ADR-0006 (RBAC matrix — `finance.approver` is the role allowed to call this endpoint)
