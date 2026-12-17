# ADR-0115 — Approval decision: the note is asked only when rejecting

**Status:** Accepted
**Date:** 2026-12-17
**Decider:** B (owner) — requested the change on 2026-12-17; spec `approval-mail-row-reject-note` (OQ-2)
**Supersedes (in part):** ADR-0104 — only the rule that the note is OPTIONAL when approving, which meant the Portal showed a note field on every pending approval. The rest of ADR-0104 stands: no reason category, and a rejection note of at least `REASON_NOTE_MIN` = 10 characters after trimming.
**BMAD Delegation Level:** L1 (FE form rule; backend contract unchanged, reversible)
**Affected pillars / streams:** Governance (human-in-the-loop approval) · Pillar 03 (FE/UX — shared approval dialog)
**Related:** spec `approval-mail-row-reject-note` (R-4, R-5, R-6, R-8) · ADR-0104 · ADR-0002

---

## Context

ADR-0104 removed the reason category and made the note optional on approve and required on reject. The shared approval dialog (`services/ui-v2/src/components/approvals/ApprovalDecisionDialog.tsx`, used by `/approvals` and the in-chat approval card) kept one **Ghi chú** field at the bottom of every pending approval for both decisions.

In practice the field is only needed for a rejection. On an approval it is an empty box the approver has to read past, and it suggests a note is expected. The owner asked (2026-12-17) that the note stop showing on every approval and appear only when the approver clicks **Từ chối**.

What the backend does is unchanged (`services/api/routes_approvals.py`, `ApprovalDecision` + `decide`): `reason_note` is optional on the request; when present it is stored in the approval log and forwarded in the `approve` signal. Nothing posts the note to Jira.

## Decision

- The approval dialog MUST NOT show a note field, label or hint. Clicking **Đồng ý duyệt** sends the decision at once and the FE sends no `reason_note`.
- Clicking **Từ chối** opens a small separate dialog **Từ chối phiếu** over the approval, with the cursor in the note field. The note is REQUIRED, at least `REASON_NOTE_MIN` = 10 characters after trimming. The dialog has two buttons: **Huỷ** and **Xác nhận từ chối**. Only **Xác nhận từ chối** sends the decision; **Huỷ** or `Esc` closes that dialog only, the approval stays open and nothing is sent.
- A short or empty note blocks the request and shows an inline error under the field (`role="alert"`, `aria-invalid`, `aria-describedby`) with focus kept in the field. A server error is shown in the reject dialog, which stays open with the typed text intact; while the request is in flight the buttons are disabled, so it cannot be sent twice.
- The field's hint MUST state that the note is stored only in the approval log, not posted to Jira.
- The API does not change: `POST /approvals/{id}/decide` still accepts an optional `reason_note` on approve, and older clients that send one keep working. The change is a Portal rule only.

## Consequences

### Positive
- An approval is one click, with no field to read past on every ticket.
- A rejection is still traceable: the audit log keeps the rejection note (≥ 10 characters), and the reject dialog puts the question exactly where it is needed.

### Negative
- An approver can no longer attach an optional comment to an approval from the Portal. The approval log has no note for decisions made after this change, so a report that expects one on approvals sees an empty value.

### Neutral
- Historical decisions keep their note unchanged.
- The API still accepts `reason_note` on approve, so another client (or a later UI) can send one without a backend change.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Keep the field on every approval (ADR-0104 as is) | The owner asked for it to appear only on reject. |
| A2 | Hide the field and collapse it behind a link on approve | Still a control nobody asked for on approve; the reject dialog is the one place the note is needed. |
| A3 | Make the rejection note optional | A rejection without a reason is not traceable (compliance); ADR-0104 A3 stands. |

## Implementation Tasks

### Frontend (`services/ui-v2/src/`)
- `components/approvals/ApprovalDecisionDialog.tsx` — remove the note field and its state; **Từ chối** opens the reject dialog; **Đồng ý duyệt** sends no note.
- `components/approvals/ApprovalRejectDialog.tsx` — new: the **Từ chối phiếu** dialog with the note field, the 10-character check, inline error, **Huỷ** / **Xác nhận từ chối**.
- Strings through `t()` with VN and EN.

### Documentation
- `docs/guide/user-guide.html` (VN) + `docs/guide/agentops-user-guide.html` (EN) — approval dialog section.
- `docs/roadmap/decisions/0104-approval-decision-note.md` — Status line points to this ADR.

## References

- Spec: `docs/specs/approval-mail-row-reject-note.html` (R-4, R-5, R-6, R-8, OQ-2)
- Related ADRs: ADR-0104 (`0104-approval-decision-note.md`), ADR-0002 (`0002-approval-reason-schema.md`)
