# approval-policy-admin — stage 2 done (T-2 API ∥ T-5 remove old + pack)

Checks: NOT RUN. Exit gates to run:
- T-2: `bash scripts/test-eks.sh services/tests/test_admin_auto_approval_api.py services/tests/test_approval_step_catalog.py services/tests/test_rbac_matrix.py -o addopts=''` · `bash scripts/lint-guardrails.sh`
- T-5: `python scripts/check_pack_versions.py --base origin/ci` · `bash scripts/test-eks.sh services/tests/test_ams_sr10_status_flow.py services/tests/test_s1_w1_pack.py services/tests/test_ams_w1_02_conclusion_approval.py services/tests/test_2259_w1_pack.py services/tests/test_approval_decide_role_gate.py -o addopts=''`

## T-2 files
- NEW `services/api/routes_admin_auto_approval.py`, `services/runtime/approval_step_catalog.py`, `services/runtime/approval_step_log.py`, `services/tests/test_admin_auto_approval_api.py`, `services/tests/test_approval_step_catalog.py`
- EDIT `services/api/routes_admin_flags.py` (mount), `services/api/permissions.py` (`auto_approval.admin`, `_ADMIN_ONLY`, `admin_floor=True`), `services/runtime/tools/approval_preview.py` (`actor_kind`), `services/tests/test_rbac_matrix.py` (expected map + `_ADMIN_CLASS`)

## API shapes (snake_case)
- `GET /admin/auto-approval/steps` → `{workers:[{worker_key,name,flows:[{flow_key,name,steps:[Step]}]}]}`; `Step = {step_id,title,meaning,eligible,refusal,writes:[{step_id,title,server_key,server_name,skill_id,level}],tenants:[{tenant_id,workflow_id,version,writes_as:[{server_key,actor_kind}],uses_admin_pat,policy:null|{id,mode,fallback,status,status_reason,set_by,set_at,stale}}]}`
- `PUT /admin/auto-approval/steps/{flow_key}/{step_id}` body `{tenants,mode,fallback,confirm_own_pat}` (`extra=forbid`) → `Step`. 422 problem with top-level `reason` ∈ `not_allowed|editable_inputs|not_an_approval_step|bad_fallback|not_installed|confirm_own_pat_required|admin_not_eligible` and `tenants={tenant: code}` when per tenant.
- `GET /admin/auto-approval/log?kind=changes|decisions&flow_key&tenant_id&date_from&date_to&cursor&limit` → `{items,next_cursor,has_more}`.

## T-5 files
- TO DELETE (not deleted — no shell; run `git rm`): `services/api/routes_approval_auto.py`, `services/ui-v2/src/components/approvals/AutoApproveControls.tsx`, `services/ui-v2/src/components/approvals/autoApprove.messages.ts`, `services/ui-v2/src/components/approvals/autoApprove.test.tsx`, `services/ui-v2/src/components/workflows/WorkflowAutoApprovePanel.tsx`, `services/ui-v2/src/lib/approvalAutoApi.ts`
- EDIT `services/api/routes_approvals.py`, `ApprovalDecisionDialog.tsx`, `ActivatedWorkflowDetail.tsx`, `ActivatedWorkflowDetail.nav.test.tsx`, `i18n/en/work.json` (14 `work.approvals.auto.*` keys removed), pack `ams-w1-ticket-coordination.json` (flag removed, W1-04 1.9.0 → 1.9.1, `_comment` #2285), tests `test_ams_sr10_status_flow.py`, `test_s1_w1_pack.py`, `test_ams_w1_02_conclusion_approval.py`, `test_approval_decide_role_gate.py` (`test_2259_w1_pack.py` needed no change).
- `vi.json` not edited by hand (AD-11).
