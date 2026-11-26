# ADR-0112 — WF-W1-02 conclusion lane: a conclusion with no PL/team is written through the auto-approvable card, Assignee = AMS Monitor

**Status:** Proposed — chờ B ký (rules P8.4 / G11: no ADR signed by B = no waiver)
**Date:** 2026-11-26
**Decider:** B (Builder). B decided the behaviour on 2026-11-25 (GitLab #2477, shipped in W1-02 1.44.0, MR !797); this ADR records that decision and still needs B's own signature.
**Affected pillars / streams:** Governance (delegation L3, approval gate) · AMS worker `wk_ams_w1` (`wf_ams_w1_02`) and every AMS use case that hands a conclusion to it
**Related plan(s):** `docs/specs/ams-w1-monitor-label-uc-classify.html` (R-12, T-10), GitLab #2477 (!797), #2474, #2482, precedent `0107-ams-w1-02-assign-only-auto-approve.md`, `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001)

---

## Context

`wf_ams_w1_02` writes to Jira on behalf of an AMS Monitor; these writes are L3 (ADR-0107 Context). Under rules P8.4 a write at L3+ needs a human approver unless B waives it in an ADR (G11).

W1-02 has two approval cards. `s05c_conclusion_approval` (the "conclusion lane", `s02h_ticket_state.conclusion_lane`) has no `editable_inputs` and declares `auto_approve_allowed: true`; a platform admin may set its policy to `auto` at /admin/auto-approval (`services/runtime/approval_step_policy.py`), so it is decided `system:auto` on behalf of the admin who saved the policy. `s05_approval` has editable inputs and always waits for a person.

Until W1-02 1.44.0 only a conclusion that named a PL or a team took the conclusion lane. A use case conclusion that names nobody (`uc_unassigned`, e.g. INC-21.1 8b: no PL, no team) fell to `s05_approval` and waited for a person, although nothing on the card needed a decision (CI: FADS-52605 `run_3d4bd24c69d047f9`, FADS-52616 `run_910785afbed142f0`, spec R-12). #2477 widened the conclusion lane to these runs. That widens the set of runs written without a human look, which is what this ADR records.

## Decision

B's decision of 2026-11-25: the conclusion of an AMS use case is written to Jira through the auto-approvable conclusion card `s05c_conclusion_approval`:

- **With PL / team** (`conclusion_run`, unchanged): assign the project team as before.
- **Without PL / team** (`uc_unassigned`, new in 1.44.0): write the comment, set Assignee = the ticket's AMS Monitor **only while the ticket is Open / Re-Open** (a ticket in any other status keeps its Assignee), keep the ticket status (no move to «1. Confirm»), still hand the reply to WF-W1-04.

**Who stands behind the write:** the platform admin who saved the `auto` policy of `s05c_conclusion_approval` (`approval_step_policies.set_by`; decision `system:auto` on their behalf). The Jira writes run in the Monitor's name (`mcp_server_strategies` `jira-write` / `jira-files-write` = `item_actor_pat`, the Monitor's own PAT). Note for B: #2477 said «Người đứng tên khi tự duyệt = Monitor của ticket»; in the platform the auto DECISION is recorded on behalf of the admin who saved the policy, while every Jira WRITE is made with the Monitor's PAT — sign knowing this split.

**Guards (all MUST hold; otherwise a person decides: Monitor outside AMS or missing ⇒ `s05_approval` as before; PAT missing, policy not `auto` or `needs_review` ⇒ the `s05c` card waits for a person):**

- The Monitor on the ticket is well-formed and is in `ams_monitors` (the same Monitor condition as the existing conclusion lane; no condition on the use case code).
- The Monitor has a Jira PAT; without one the card is not auto-approved (per-item PAT check of `approval_step_policy`, yellow "connect your account" banner).
- The card keeps no `editable_inputs`. Any change that widens the lane (another field, another actor, a Monitor outside AMS, an editable input) needs a new ADR.

**RAI waiver (P8.4):** as in ADR-0107, the checklist items this changes are `human_oversight_defined` and `stakeholder_approval_obtained`, waived for this lane only once B signs. `docs/governance/rai/ams-w1-ticket-coordination.json` is not edited by this ADR and MUST NOT be presented as re-signed.

## Consequences

### Positive
- Conclusions that name nobody no longer sit in the AMS inbox waiting for a click that decides nothing; the ticket gets the comment and an owner (the Monitor) at once.
- One path: the existing conclusion card and write steps (`s06kb_jira_add_comment`, `s06kc_jira_update_issue`), no new step and no per-use-case branch.

### Negative (residual risks)
- No human looks at the comment or the evidence before it is written to Jira. A wrong conclusion of the use case reaches the requester's ticket as is.
- On a Re-Open ticket that already has an Assignee, the Assignee is overwritten with the Monitor (case still without a test, #2482 item 6).
- Changing the card definition puts the `auto` policy into `needs_review` / `step_changed` (`step_fingerprint`); until an admin saves it again the card waits for a person (seen after !797; #2482 item 2 will need a re-save after deploy).

### Neutral
- Monitor outside AMS or no Monitor: unchanged, `s05_approval` with a human, no Assignee set.
- `monitor_only` / `fields_only` / `assign_only` / `transition_only` / `chat_decided` runs are unchanged.
- Rollback: set the policy of `s05c_conclusion_approval` back to `require` (every card then waits for a person), or revert W1-02 to 1.43.x.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Keep `s05_approval` for conclusions without PL/team | The card has nothing to decide; the inbox problem of #2477 stays. |
| A2 | A separate branch / card only for `uc_unassigned` | A second path next to the conclusion lane (G4) with the same writes and guards. |
| A3 | Write without the card (direct Jira write in the use case) | Loses the PAT gate, the audit trail and the item-keyed single card of W1-02. |

## Implementation Tasks

### Backend (`services/runtime/`)
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` — done in W1-02 1.44.0 (#2477): `s02h_ticket_state.conclusion_lane` = (`conclusion_run` or `uc_unassigned`) and the Monitor condition; `s02e_transform.assignee_final` falls back to the Monitor.
- `services/runtime/approval_step_policy.py`, `services/runtime/approval_auto_rules.py` — no change.

### Tests
- `services/tests/test_ams_2477_unassigned_conclusion_lane.py`, golden `services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl` (cases `uc_unassigned_ams_monitor_takes_conclusion_lane`, `uc_unassigned_monitor_outside_ams_keeps_editable_card`).
- `services/tests/test_ams_2482_handoffs_into_w1_02.py` — every finished-pack caller of W1-02 (incl. SR-04.2, SR-05.1) follows the #2393 rules.
- Missing (#2482 item 6): Re-Open ticket with an Assignee; reject of the card on a no-PL run; run `monitor` ≠ ticket Monitor.

### Documentation
- `docs/specs/ams-w1-monitor-label-uc-classify.html` (R-12) and `docs/specs/ams-inc-21-1-aegis.html` (Governance row, H-1) link to the behaviour.

## References

- GitLab #2477 (MR !797), #2474, #2482.
- Spec: `docs/specs/ams-w1-monitor-label-uc-classify.html` (R-12, T-10).
- Rules: `.kiro/steering/rules.md` P8.4, G11.
- Code: `services/runtime/approval_step_policy.py`, `services/runtime/approval_auto_rules.py`, `services/runtime/workers/delegation_hint.py::requires_human_approval`.
- Related ADRs: `0107-ams-w1-02-assign-only-auto-approve.md` (same waiver shape), `0010-ai-delegation-l0-l5.md`.
