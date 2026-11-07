# ams-w1-auto-access-monitor — Execution Prompt
> Plan: docs/specs/ams-w1-auto-access-monitor.html (approved 2026-11-05) · Issue #1845 · Stages: 3 · Deliverables: T-1..T-12

## TASK
Luồng auto ticket phân quyền (SR-10.1): gắn Monitor (=Assignee) / PL / Epic sớm, kiểm đủ trước phiếu, phiếu chỉ Monitor duyệt,
W1-02/W1-04 tự duyệt từ lần sau, ô chọn group Jira từ project; sửa Lỗi 1–3 (route NaN/hoà điểm, username rỗng, chạy lặp).

## WORKING DIR
D:\project\agent\agentos\tmp\wt-1845 — nhánh feat/1845-ams-w1-auto-access-monitor (từ origin/ci). Không commit trong stage.

## CODE MAP (verified 2026-11-05, paths dưới services/)
- table_lookup = skill dữ liệu (library-table.json:29-105) → op merge `runtime/operations/merge.py:155-173` (pandas left join ⇒ NaN cột phải; `_join_status`). `_json_safe` workflow_resolve.py:158 giữ NaN.
- Guard: `runtime/specs/guard.py:234 eval_guard_tristate` (log rồi None), `_eval_guard` workflow.py:2162 → eval_guard(default=False) ⇒ skip im lặng `{"skipped":True,"guard":expr}` (workflow.py 1551/1623/1635/1669/1785). Degrade: `runtime/specs/run_terminal.py` (DECLARE_KEY:48, terminal_run_status ~108, skip_reasons_so_far:142 → `${_skip_reasons}` workflow.py:1333).
- Expr functions: `runtime/specs/expr_engine.py:475 SAFE_FUNCTIONS`, `_CALL_SHAPES`:547, VocabEntry ~680; helpers `runtime/specs/expr_text.py`. Không có hàm hash/random.
- Extraction evidence: `runtime/ai/extraction_contract.py:168-174` (_has_quote:26), content check `runtime/ai/eval/grounding.py:237 verify_span` (gọi từ ai/eval/extraction_validation.py:69).
- Handoff: `runtime/activities/handoff_compile.py`, `runtime/activities/handoff.py:157 start_handoff`, required-input check `runtime/triggers/targets.py:143 check_declared_inputs`, dedupe `live_handoff` handoff.py:138.
- MCP: `runtime/ai/mcp_step.py:143`, `runtime/activities/mcp_call.py:233` (lỗi upstream ~390-422 retryable trừ exc.final), schema `runtime/tools/mcp_client_hub.py:162 _validate / :429`, retry `runtime/workflow_step_policy.py:136/178` (max 3).
- Ticket poll: `runtime/triggers/ticket_poll.py:221 spawn_key(ORIGIN, tenant, trigger_key, it.key, it.version)`; `runtime/triggers/spawn.py:95 mint_spawned_run`; ledger `runtime/migrations/trigger_cursor.py:65`.
- Approvals: bảng `approvals` (migrations/base_schema.py:58); insert `runtime/store.py:565 create_approval` gọi từ workflow.py ~290; `runtime/workers/membership.py:418 may_decide / :445 decidable_run_ids`; `api/routes_approvals.py` (_only_assigned:46, _decidable:199, _assert_assigned_approver:113, approver_role_required:155, _assert_not_initiator:89). Mẫu migration cột: `runtime/migrations/approvals_tenant.py`, đăng ký `runtime/migrations/__init__.py:51,:334`.
- Auto rules: `runtime/approval_auto_rules.py` (step_refusal:90, _parent_rule:281, rule_for_run:313), call site workflow.py:271-283.
- Approval options: route `api/routes_approvals.py:224 GET /approvals/{id}/options/{input}` → `api/_approval_options.py:184 choices` (_source_of:55); suggested = `runtime/approval_amendments.py:80 suggested_values`. FE `ui-v2/src/components/approvals/ApprovalOptionPicker.tsx:54`, `ApprovalAmendFields.tsx:96`, `ui-v2/src/lib/approvalAmendments.ts:131`.
- Packs: `runtime/workforce_seed/packs/ams-w1-ticket-coordination.json`, `ams-w6-access-config-admin.json` (+ `drafts/`, `authoring/` — test ép pack = draft + overlay). Golden `tests/fixtures/workflow_golden/*.jsonl`, runner `runtime/ai/eval/workflow_golden_run.py`. Pin tests: tests/test_s1_w1_pack.py, test_s1_w6_pack.py, test_s3_w6_pack.py.

## STAGES (DAG)
### Stage 1 (song song — file không chồng)
| Agent | T | FILES TO WRITE |
|---|---|---|
| A-lookup | T-1 | runtime/operations/merge.py + tests/test_merge_unmatched_none.py |
| A-extract | T-3 | runtime/ai/extraction_contract.py, runtime/ai/eval/grounding.py (nếu cần) + tests/test_extraction_labelled_value.py |
| A-boundary | T-4, T-5 | runtime/triggers/targets.py, runtime/activities/mcp_call.py, runtime/tools/mcp_client_hub.py (chỉ nếu cần), runtime/triggers/ticket_poll.py, runtime/triggers/spawn.py + tests mới |
| A-approver | T-7 + guard-lỗi hiện lý do | runtime/migrations/approvals_assignee.py (mới) + migrations/__init__.py, runtime/store.py, runtime/workflow.py, runtime/specs/guard.py, runtime/workers/membership.py, api/routes_approvals.py + tests mới |
| A-expr | T-6 (hàm `pick_stable`) | runtime/specs/expr_engine.py, runtime/specs/expr_text.py + tests/test_expr_pick_stable.py |
| A-fe | T-11 | api/_approval_options.py, runtime/approval_amendments.py, ui-v2 approvals components + lib + i18n, docs/guide/user-guide.html, docs/guide/agentops-user-guide.html |
Exit gate: py_compile + test mới (chạy offline nếu không cần PG; cần PG ⇒ ghi rõ, orchestrator chạy test-eks), `npm run check:fe && npm run test` cho A-fe.
Handoff: docs/_handoff/ams-w1-auto-access-monitor-stage-1-done.md (orchestrator gộp).

### Stage 2: A-pack (T-2, T-8, T-9, T-10, T-12 golden) — mọi file pack/draft/authoring/golden + pack tests.
### Stage 3: test-eks đầy đủ, review, scan, cập nhật spec §Tasks.
