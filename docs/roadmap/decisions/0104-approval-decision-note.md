# ADR-0104 — Approval decision: no reason category; note required only to reject

**Status:** Accepted — superseded in part by ADR-0115
**Date:** 2026-11-12
**Decider:** B (owner) — approved spec `ams-inc-08-1-aegis` bản nháp 7 (2026-11-12)
**Supersedes (in part):** ADR-0002 — the mandatory `reason_category` and the note being mandatory on **approve**. The rest of ADR-0002 (snake_case field names, `reason_note` ≥ 10 characters when given as a rejection reason, the composed legacy `comment`) stands.
**BMAD Delegation Level:** L1 (FE form rule; backend contract unchanged, reversible)
**Affected pillars / streams:** Governance (human-in-the-loop approval) · Pillar 03 (FE/UX — shared approval dialog)
**Related:** spec `ams-inc-08-1-aegis` (R-17, AD-59, T-26) · issue #2008 · ADR-0002

---

## Context

AMS UAT feedback (2026-11-12) on the shared approval dialog (`services/ui-v2/src/components/approvals/ApprovalDecisionDialog.tsx`, used by `/approvals` and the in-chat approval card): every decision forced the approver to pick a "Nhóm lý do" (one of `compliance | risk | data_quality | process_exception | other`) **and** type a note of at least 10 characters, even for a routine approve. Approvers typed filler text to get past the gate, so the note carried no information, and the category was never read by anyone downstream. Approvers also assumed the note was posted to the Jira ticket, which it is not.

What the backend does with these fields (`services/api/routes_approvals.py`, `ApprovalDecision` + `decide`): both `reason_category` and `reason_note` are optional; when present they are composed into the decision `comment` (`[category] note`) and forwarded into the Temporal `approve` signal + the approval log. Nothing posts the note to Jira.

## Decision

- The approval dialog MUST NOT ask for a reason category. The FE MUST NOT send `reason_category`.
- **Approve:** the note is OPTIONAL. An empty note is not sent (`reason_note` omitted).
- **Reject:** the note is REQUIRED, at least `REASON_NOTE_MIN` = 10 characters after trimming. The field shows a visible required mark with "(bắt buộc khi Từ chối)" before the user clicks; a short/empty note on Từ chối blocks the request, shows an inline error under the field (`role="alert"`, `aria-invalid`, `aria-describedby`) and moves focus to the field.
- The field's hint MUST state that the note is stored only in the approval log, not posted to Jira.
- The API keeps accepting `reason_category` (optional) for compatibility with older clients; no backend change.

## Consequences

### Positive
- Routine approvals take one click; notes that are written carry real information.
- A rejection is still traceable: the audit log keeps the rejection note (≥ 10 characters), so "why was this refused" stays answerable.
- No false expectation that the note reaches the Jira ticket.

### Negative
- New decisions no longer carry a category; any report grouping decisions by `reason_category` sees `NULL` for decisions made after this change.

### Neutral
- Historical decisions keep their `[category] note` comment unchanged.
- `reason_category` stays in the API model; it can be removed later in a separate, versioned change if no client sends it.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Keep category + note mandatory (ADR-0002 as is) | UAT showed it produces filler text and slows routine approvals. |
| A2 | Keep category optional in the UI | A select nobody reads is noise; the owner asked for its removal. |
| A3 | Make the note optional for reject too | A rejection without a reason is not traceable (compliance). |

## Implementation Tasks

### Frontend (`services/ui-v2/src/`)
- `components/approvals/ApprovalDecisionDialog.tsx` — remove the category select; note optional on approve, required (≥ 10) on reject with required mark, hint and inline error + focus.
- `components/approvals/useApprovalDecision.ts` — body sends `reason_note` only when non-empty; no `reason_category`. `onDecide(status, note, amendments?)`.
- `lib/approvalsApi.ts` — drop `REASON_CATEGORIES` / `ReasonCategory` / `REASON_CATEGORY_LABELS`; keep `REASON_NOTE_MIN`.

### Tests
- `components/approvals/ApprovalDecisionDialog.test.tsx`, `pages/Approvals.test.tsx`, `components/kb/ChatApprovalCard.test.tsx`, `lib/approvalsApi.test.ts`.

### Documentation
- `docs/guide/user-guide.html` (VN) + `docs/guide/agentops-user-guide.html` (EN) — approval dialog section.

## References

- Spec: `docs/specs/ams-inc-08-1-aegis.html` (R-17, AD-59, T-26)
- Related ADRs: ADR-0002 (`0002-approval-reason-schema.md`)
