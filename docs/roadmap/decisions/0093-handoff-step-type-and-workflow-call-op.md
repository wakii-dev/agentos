# ADR-0093 — Add the `handoff` step type and the `workflow_call` op

**Status:** Accepted (2026-10-25; proposed 2026-10-24, code landed in Stage 0C)
**Date:** 2026-10-24 (proposed) · 2026-10-25 (accepted)
**Decider:** khoipd (KhoiPD@fpt.com) — B, CTO, signing for the BOD. Authority, B in chat
2026-10-25, verbatim: *"khoipd full quyền cả tổ chức, CTO incharge, đại diện BOD ký hết các yêu cầu"*.
**Affected pillars / streams:** Pillar 04 (BE platform — Orchestration, Governance)
**Related plan(s):** `docs/specs/digital-worker-factory.html` §Design "Chuyển giao giữa workflow (AMS-61)", R-6, R-12, R-13, T-6; `docs/_handoff/digital-worker-factory.md` Stage 0C

---

## Context

The AMS pilot chains workflows: W1 intake classifies a ticket and hands it to one use-case
workflow, which ends by handing its result back to W1-02 / W1-04 (spec §Chuyển giao). Today
nothing can start a run of another workflow from inside a run: the only run doors are the API
(`routes_runs.start_run`), chat (`intent.dispatch`) and a schedule (`workflow.create_scheduled_run`
+ `ScheduledRunWorkflow`). `specs/step_vocab.EXECUTABLE_STEP_TYPES` is a closed set (AD-11), and
every op belongs to exactly one skill type (`skill_types.SKILL_TYPE_OP_FAMILY`, pinned by
`test_op_family.py`), so adding a handoff needs this decision.

## Decision

- `EXECUTABLE_STEP_TYPES` MUST include `handoff`. A `handoff` step's `inputs` are exactly
  `{target_workflow, inputs, item_key}` (`${ref}`-bound); its result is `{run_id, target_workflow}`.
- The op `workflow_call` (params `target_workflow`, `inputs`, `item_key`) MUST belong to skill
  type `action` and MUST be the skill's only op. It is never run by the interpreter: it is compiled
  to a `handoff` step (`activities/handoff_compile.py`, same seam as `ai/mcp_step.py`). The skill
  type count stays 17 — `handoff` is a step type, not a skill type.
- The engine (`RunWorkflow._execute_step`) runs a `handoff` step as: activity `start_handoff_run`
  (DB I/O, the `create_scheduled_run` mould) → `start_child_workflow("RunWorkflow", id=run_id,
  parent_close_policy=ABANDON, id_reuse_policy=REJECT_DUPLICATE)` → activity
  `mark_spawns_dispatched`.
- `start_handoff_run` MUST, in order, refuse non-retryably: missing parent run; target already in
  the parent chain (`runs.parent_run_id`) — **loop**; chain deeper than **3**; target of another
  tenant, not `published`, or not runnable by the acting person (`may_run_as_subject`, the person
  = the parent run's `_on_behalf_of`/initiator); credential readiness
  (`mcp_credential_gate.assert_run_ready`); `inputs` not matching the target's
  `definition.inputs` (unknown key, missing required, wrong type, outside enum) — **fail-loud**.
- It MUST be idempotent per `(parent run, step, item_key)`: one row in `run_spawns` per
  `spawn_key`, one run, one dispatch (the same ledger the ticket trigger uses, T-5).

## Consequences

### Positive
- One exactly-once door (`triggers.spawn.mint_spawned_run`) for every run the platform starts
  on its own (ticket, handoff); one workflow-side dispatcher (`triggers.workflows.dispatch_spawned`).
- Handoff cannot widen anything: tenant inherited, the person inherited, the target's own gates
  (assignment, readiness, published) re-checked.

### Negative
- A third run door to keep in parity with `start_run` and the schedule path (gates are shared
  functions, not copies, to limit drift).
- The dev `Executor` (in-process engine) does not run `handoff` (it is a Temporal-only step);
  recorded as debt in the stage handoff.

### Neutral
- `workflow_call` is effects-free toward company systems, so it does not need an `approval`
  ancestor; the TARGET workflow carries its own approvals.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Third shape of `tool_call` (`source: "workflow"`) | Overloads the MCP-write op that `mcp_gate` forces behind an approval; spec names `workflow_call`. |
| A2 | `type: "activity"` + an activity that starts the child through a Temporal client | Starting workflows from an activity loses the parent/child link and the deterministic dispatch; the schedule path already proved the activity-then-child pattern. |
| A3 | Do nothing — W1 calls the use-case workflow through the API | Bypasses the run gates and has no exactly-once key. |

## Implementation Tasks

### Backend (`services/runtime/`)
- `specs/step_vocab.py`, `dsl.py` — `handoff` member.
- `skill_types/__init__.py`, `ai/intake_mapper.py`, `specs/schemas/operation_kinds.schema.json` — `workflow_call` op of `action`.
- `activities/handoff_compile.py` (compiler), `activities/handoff.py` (`start_handoff_run`).
- `triggers/spawn.py`, `triggers/targets.py`, `triggers/workflows.py`; `workflow.py` (branch); `worker.py` (registration).
- Integration: call `compile_handoff_steps` next to `compile_mcp_steps` in `workforce_seed/loader.py` and `ai/spec_workflow.py`.

### Tests
- `services/tests/test_dwf_handoff.py`, `test_skill_types_registry.py`, `test_op_family.py`.

## Decision record

| Date | Status | By | Note |
|---|---|---|---|
| 2026-10-24 | Proposed | M | Code behind the proposal (Stage 0C, T-6). |
| 2026-10-25 | Accepted | khoipd | Signed under the authority quoted above; no change to the decision text. |
