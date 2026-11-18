# ADR-0107 — WF-W1-02 `assign_only_run`: no human approver for "set Assignee = Monitor" (B waiver, one branch)

**Status:** Proposed — takes effect only when B signs it (rules P8.4 / G11: no ADR signed by B = no waiver)
**Date:** 2026-11-18
**Decider:** B (Builder). The spec that asks for this waiver, `docs/specs/ams-w1-02-single-card.html` (R-8, D-4), was approved by B on 2026-11-18; this ADR still needs B's own acceptance of the waiver.
**Affected pillars / streams:** Governance (delegation L3, approval gate) · AMS worker `wk_ams_w1` (`wf_ams_w1_02`, `wf_ams_w1_01`)
**Related plan(s):** `docs/specs/ams-w1-02-single-card.html` (R-8, D-4, T-4, T-7), GitLab #2259, `docs/roadmap/decisions/0010-ai-delegation-l0-l5.md`, `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001)

---

## Context

`wf_ams_w1_02` writes to Jira on behalf of an AMS Monitor (comment, labels, PL, Assignee, Monitor, attachments); spec #2259 D-4 treats these Jira writes as L3. Under rules P8.4 (`services/runtime/workers/delegation_hint.py::requires_human_approval`: level ≥ L3, or an unknown type) such a write needs a human approver, and a change at L3+ needs the Responsible AI checklist; only B may waive the checklist, and only through an ADR (G11).

W1-01 hands a ticket to W1-02 in one more case that carries no decision. The ticket already has a Monitor who belongs to AMS and only the Assignee is empty, and the use case says "Assignee = Monitor" (spec Context, "Phiếu thừa": W1-01 step `s07e` calls W1-02 in this case, flag `assign_pending` in spec D-4). The approval card then asks a person to confirm a value that the ticket already determines, and it sits in the inbox next to cards that need a decision.

The platform already has the mechanism for a card that needs no person: `services/runtime/approval_auto_rules.py` decides an approval step `approved` by `system:auto` when the step declares `"auto_approve_allowed": true` and has no `editable_inputs` (R-A7: allowlist, default deny). Until now it only runs on behalf of a person who turned it on for the step. This ADR uses the same flag for a step the definition itself marks as safe, in one branch.

## Decision

- B waives the human approver, and the RAI checklist that goes with it, for **one branch only**: `assign_only_run` of `wf_ams_w1_02`, which the spec adds in T-4.
- **Scope of the branch (all MUST hold, otherwise the normal card with a human approver runs):**
  - W1-01 passes `assign_only: true` only when the ticket has no Assignee, the ticket's current Monitor belongs to AMS, and the use case sets Assignee = Monitor (`assign_pending`).
  - The branch has its own approval step `s05a_assign_approval`. It carries **no** `editable_inputs` and declares `auto_approve_allowed: true`.
  - The only write is **Assignee = the ticket's Monitor**, executed as that Monitor (strategy `item_actor_pat`, the Monitor's own PAT). No comment, label, PL, Monitor change or attachment is written in this branch; those stay on the human card.
  - If the Monitor has no PAT for Jira, the card is **not** auto-approved. It stays pending and shows the yellow "connect your account" banner (spec R-7). No other person's PAT is borrowed.
- The auto-approval is decided by `system:auto` on behalf of the Monitor and keeps the existing audit trail of `approval_auto_rules` (`approvals.decided_by = system:auto`, `payload.on_behalf_of`, `_auto_approved_by_rule`), so every self-approved write is traceable to a run, a ticket and a Monitor.
- Any change that widens the branch (another field, another actor, a Monitor outside AMS, an `editable_inputs` entry) needs a new ADR. The pack test for #2259 must keep `assign_only_run` free of `editable_inputs`.
- **RAI waiver (P8.4):** the checklist items that the branch changes are `human_oversight_defined` and `stakeholder_approval_obtained`. B waives them for this branch only. The other eight items keep the sign-off recorded for `wf_ams_w1_02` in `docs/governance/rai/ams-w1-ticket-coordination.json`. The RAI record is not edited by this ADR and MUST NOT be presented as re-signed.

## Consequences

### Positive
- The inbox of AMS holds only cards that need a decision; the "Assignee = Monitor" tickets are fixed without a click.
- The write is the narrowest one W1-02 knows: one field, one actor, a value that the ticket already names.

### Negative
- A write at L3 happens without a human looking at it first. If the Monitor on the ticket is wrong (set by mistake, or changed a moment before), the wrong person becomes Assignee. The Monitor is the person the use case treats as the owner of the ticket, so this is the same value a human approver would have confirmed, but nobody confirms it now.
- The branch depends on W1-01 setting `assign_only` correctly. A bug there would send a ticket into the branch that should have had a human card; the allowlist (no `editable_inputs`, one write: Assignee = Monitor) limits what the branch can do. Whether W1-02 re-reads the ticket before the write (an Assignee set by someone else in the meantime) is a T-4 design point, not decided here.

### Neutral
- Other W1-02 branches, the W2/W3/W4 hand-offs into W1-02 and every other workflow keep the human approver.
- Rollback: W1-01 stops passing `assign_only` (or the step loses `auto_approve_allowed`); the ticket then gets the normal card. Nothing written by the branch needs undoing beyond setting the Assignee back by hand in Jira.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Keep the card for every "Assignee = Monitor" ticket | The card has nothing to decide; the spec's inbox problem stays. |
| A2 | Let each AMS person turn on "auto-approve this step" (existing R-A1 flow) | Works per person and per step, not per branch; every Monitor would have to find and enable it, and the flow could not be tested as part of the pack. |
| A3 | Write Assignee from W1-01 directly, without W1-02 | Opens a second write path next to the canonical one (G4); loses the PAT gate, the audit and the item-keyed duplicate guard of W1-02. |
| A4 | Auto-approve the whole W1-02 card | Covers PL, labels, comments and attachments, which need a person; far beyond the residual risk B can accept. |

## Implementation Tasks

### Backend (`services/runtime/`)
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (+ authoring overlay) — branch `assign_only_run` with step `s05a_assign_approval` (`auto_approve_allowed: true`, no `editable_inputs`) — spec T-4, not part of this ADR's task.
- `services/runtime/approval_auto_rules.py` — no change; the ADR relies on the existing allowlist (`ALLOW_FLAG`, `step_refusal`).

### Tests
- `services/tests/test_2259_w1_02_handoff_keys.py` — hand-offs into W1-02 carry `item_key` and `single_card` (spec T-6).
- A pack test for T-4 must assert that `s05a_assign_approval` has `auto_approve_allowed: true` and no `editable_inputs`, and that a Monitor without PAT is not auto-approved.

### Documentation
- `docs/specs/ams-w1-02-single-card.html` — §Design D-4 links to this ADR.

## References

- Spec: `docs/specs/ams-w1-02-single-card.html` (R-8, D-4, T-4, T-7).
- Rules: `.kiro/steering/rules.md` P8.4 (delegation L3+, waiver in an ADR), G11 (roles and waiver).
- Code: `services/runtime/workers/delegation_hint.py::requires_human_approval`, `services/runtime/approval_auto_rules.py` (R-A7), `services/api/_approval_actor_ready.py` (yellow banner, #2156).
- RAI: `docs/governance/responsible-ai-checklist.md`, `docs/governance/rai/ams-w1-ticket-coordination.json`.
- Related ADRs: `0010-ai-delegation-l0-l5.md`, `0103-item-actor-sso.md`, `0105-hr-07a-merge-before-rai-signature.md` (same waiver shape).
