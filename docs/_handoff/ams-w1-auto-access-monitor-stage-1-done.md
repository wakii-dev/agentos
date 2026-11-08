# ams-w1-auto-access-monitor — Stage 1 done (2026-11-05)

Branch feat/1845-ams-w1-auto-access-monitor (worktree tmp/wt-1845). Not committed.

## Contracts now available to the pack stage
- **merge / table_lookup**: unmatched right-side cells are `None` (JSON null), not NaN (`operations/merge.py::_nulls_to_none`).
- **Expr `pick_stable(items, seed)`** in column_derive: sha256(str(seed)) → `items[n % len]`; `[]`/non-list → None.
- **Extraction**: `validate_raw_result(..., source_text=)` / `validate_extraction_result` recover a missing/invalid quote when the value is a whole token in the source (`grounding.ground_value_in_source`); metric `agentos_extraction_span_recovered_total{reason}`.
- **Handoff**: required target input `''`/whitespace = missing ⇒ `SpawnRefused(HandoffInputInvalid)` non-retryable (`triggers/targets.py`).
- **MCP**: blank required string arg rejected locally (`mcp_client_hub._reject_blank_required`), local schema failures `final`; server `invalid_arguments` / JSON-RPC -32602 final (`mcp_call.call_is_final`, `mcp_wire.py`).
- **Ticket poll**: newer ticket version held while a run for the same ticket is non-terminal (`spawn.open_spawned_run`); metric outcome `skipped_open_run`.
- **Approval step `approver_from: "${expr}"`** → `approvals.assigned_sub` (migration `approvals_assignee.py`). Person checked in directory (exists, same tenant, has step `approver_role` if platform role). Fail ⇒ no row, audit `approval.approver_missing`, metric `agentos_approval_assignee_total{outcome}`, run fails `ApproverMissing: <reason>`. Inbox (`GET /approvals`, `GET /inbox`) + decide gate: only that subject (admin bypass; SoD kept) via `membership.visible_approvals` / `may_decide(assigned_sub=)`. Patch ids `approval-approver-from-v1`, `guard-error-skip-reason-v1`.
- **Guard errors**: skip record carries `guard_error`; `run_terminal.degrade_causes` turns it into a reason (metric `agentos_step_guard_errors_total{kind}`).
- **Approval options**: editable entry may declare `suggested_from = {server, tool, arguments:{arg:"${input}"}, items, value}`; options API items carry `suggested: bool`, suggested first; `has_options` true when `suggested`/`suggested_from` exists. FE badge "Đề xuất".
  - Limitation: `jira_get_project_role_groups` needs ONE role id per call ⇒ `suggested_from` cannot recompute all project groups in one call (pack decides; else static `suggested`).

## Orchestrator small fixes
- `mcp_wire.py` -32602 → code `invalid_arguments`; `factory_metrics.RUN_OUTCOMES += skipped_open_run`;
  `test_dwf_trigger_ticket_poll.py::test_an_updated_ticket_is_a_new_run` marks run succeeded first (R-8);
  `routes_audit_inbox.py` uses `visible_approvals` + selects `assigned_sub`; FE audit label `approval.approver_missing`.

## Pre-existing (not ours)
- vitest `auditEventCatalog.test.ts`: `approval.auto_rule.{enabled,disabled,needs_attention}`, `pack.catalog.reseed` unlabeled (not in branch diff).

## Tests
New: test_merge_unmatched_none, test_extraction_labelled_value, test_expr_pick_stable, test_handoff_required_nonempty,
test_mcp_schema_reject_final, test_ticket_poll_open_run_dedupe (PG), test_approval_assigned_sub (3 PG), test_guard_error_reason,
test_approval_suggested_options. Non-PG runs green per agents (`--noconftest`); PG run on EKS: see stage gate.

## Stage 2 + review (2026-11-07)
- W1/W6 pack slices: see stage-2-w1-done.md / stage-2-w6-done.md. Orchestrator: `widen_contracts` now widens every
  dispatcher handoff key (optional inputs too) — 41 targets were refusing W1-01 hand-offs (pre-existing); W2/W3/W4/W5/W7
  regenerated from drafts (semantic-equal); W1 overlay s07c carries jira_project/jira_role/monitor.
- Senior review: P1 options `suggested` shape fixed; P3 constants; P2 merge NaN→None limited to non-float columns.
  Open P2 risks: R-8 hold drops a version updated while run open (only next update respawns); Monitor == initiator ⇒ SoD lock.
- Offline: no net-new reds vs clean baseline (tmp/wt-base-1845); FE check:fe green; vitest 719/720 (pre-existing audit labels).
- BLOCKED: PG tests + deploy + E2E need EKS kubeconfig (~/.kube/agentos-eks-dev.yaml, profile agentos-dev) — absent.
- TODO issue (GitLab 403 at the time): "Pack W1/W6 shipped lệch draft+overlay — golden SR-10.1 đỏ" (kind::tech-debt P2 area::ai).
