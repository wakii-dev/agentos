# ams-w1-manual-monitor — Execution Prompt
> Plan: docs/specs/ams-w1-auto-access-monitor.html (Đợt 2, R-18..R-23, approved 2026-11-09) · Stages: 2 · Deliverables: T-20..T-26

## TASK
AMS tự gắn Monitor trên phiếu W1-02 (bắt buộc, popup 10 người); phiếu W1-02 hiện cho cả phòng AMS;
mọi ghi Jira W1-01/W1-02 đứng tên Monitor đã gắn; W1-01 rẽ nhánh theo Monitor (cách 2), không lặp.

## WORKING DIR
d:\project\agent\agentos, branch feat/dieppnn/ams-w1-manual-monitor (cut from ci 20ffe82a). No commit inside a stage.

## CONTEXT
- Approval card edit: services/runtime/approval_amendments.py + services/api/_approval_options.py + routes_approvals.py.
- Visibility: routes_approvals._only_assigned → workers/membership.visible_approvals (O-4 + R-9 assigned_sub).
- Handoff dedupe already exists: activities/handoff.live_handoff by item_key (W1-01 s07e lacks item_key ⇒ the TADS-66640 loop).
- Per-ticket actor PAT: item_actor_pat + for_each.actor_from (template: W1-01 s05_jira_add_comment).
- No EKS kubeconfig on this machine ⇒ PG-only tests cannot run here; run offline tests, compare red list with origin/ci.

## SHARED CONTRACT (all agents)
- editable_inputs entry: {"name": "monitor", "required": true,
  "x-agentos-options-from": {"table": "ams_monitors", "value": "username", "label": "label"}}
- GET /approvals editable field: "required": true when entry.required (entry wins over input spec).
- POST /approvals/{id}/decide status=approved, a required editable input empty (effective value + amendments)
  ⇒ 422 VALIDATION_ERROR, extensions.fields {name: "Ô này bắt buộc — chọn giá trị trước khi duyệt."}, nothing written.
- Options route for a "table" source: rows of pack_tables (run tenant, name, newest active version);
  item value = row[value], label = row[label].
- Approval step key "visible_to_roles": [roles]. A pending row hidden by O-4/assigned rules is still listed
  to a principal holding one of these roles (same tenant), with "can_decide": false and
  "decide_blocked_reason": "<VN text>". decide gates UNCHANGED (still 403 for them).

## STAGES (DAG)
### Stage 1 (parallel)
| Agent | T | FILES TO WRITE |
|---|---|---|
| A backend | T-20, T-21 (+ table source) | services/runtime/approval_amendments.py, services/api/_approval_options.py, services/api/routes_approvals.py, new services/api/_approval_visibility.py, new services/api/_approval_table_options.py, new services/tests/test_approval_required_visibility.py |
| B frontend | T-20/T-21 UI, docs | services/ui-v2/src/components/approvals/{ApprovalDecisionDialog.tsx,ApprovalDecisionDialog.messages.ts,ApprovalDecisionDialog.test.tsx,ApprovalList.tsx}, services/ui-v2/src/lib/approvalsApi.ts, services/ui-v2/src/i18n/en/*.json (approvals area), docs/guide/user-guide.html, docs/guide/agentops-user-guide.html |
| C pack | T-22, T-23, T-24, T-25 | services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json, services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl, wf_ams_w1_02.jsonl, services/tests/test_s1_w1_pack.py, services/tests/test_ams_w1_access_confirmation.py |
- Exit gate: each agent's tests green offline; FE `npm run check:fe` + vitest approvals; check_pack_versions --base origin/ci; goldens W1-01/W1-02 strict 1.0.
- Handoff: docs/_handoff/ams-w1-manual-monitor-stage-1-done.md (orchestrator aggregates).

### Stage 2: senior review (G8) → secret scan (G9) → report to user. Deploy CI + E2E (T-26) after user OK; commit only after user tests.
