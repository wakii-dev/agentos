# hr-bhxh-worker-consolidation — Execution Prompt
> Plan: docs/specs/hr-bhxh-worker-consolidation.html (approved 2026-11-03) · Stages: 4 · Deliverables: R-1…R-12 (T-1…T-9) · Issue #1775

## TASK
Gom WF-HR-08/12/12a/12b về một worker `wk_hr_h6` "An Xử Lý BHXH" (Phòng HCNS `hr-operations`), HR-12 chỉ
Long Châu, form chạy 2 cột (opt-in `form.columns`), icon xem trước / tải về cho mẫu lưu sẵn.

## WORKING DIR
`tmp/wt-1775`, nhánh `feat/1775-hr-bhxh-worker-consolidation` (cắt từ origin/ci @ c717d92f).

## CONTEXT
- Pack 12a/12b hiện ở `packs/hr-bhxh-decrease.json` 2.4.0 (worker `wk_hr_bhxh_decrease` "An Giảm BHXH").
- `wk_hr_h6` là pack nhà máy: `scripts/pack_from_template.py --finish` = drafts + authoring overlay.
- Shared pack instance id = `<id>.<tenant>` (`pack_v2.instance_id`); upsert workflow đã đổi `worker_id`.
- pytest chỉ chạy được qua `scripts/test-eks.sh` (PG trên EKS) — orchestrator chạy MỘT lần sau mỗi stage
  (context dir `tmp/test-eks/context` dùng chung ⇒ agent song song KHÔNG tự chạy).

## OWNER DECISIONS
Nhà = wk_hr_h6 · phòng = hr-operations · chỉ An BHXH gắn phòng · HR-12 (= wf_hr_12, 12a, 12b) chỉ long_chau ·
wf_hr_08 giữ cả hai tenant · form 2 cột opt-in · icon xem/tải ở form chạy + trang cấu hình.

## CONSTRAINTS
G0, G4 (đọc module + caller + 1 mẫu; canonical path), G5, P1.2 (không tên per-case trong code production),
P4 (token, typed client, i18n `t()`), không commit trong stage.

## STAGES (DAG)
### Stage 1: generic capabilities (song song)
| Agent | T | FILES TO WRITE | Mẫu |
|---|---|---|---|
| A1 | T-1 R-6 | scripts/_pack_from_template_finish.py, services/tests/test_s1d_finish.py | merge tables/mcp_servers, workflow_tenants narrowing |
| A2 | T-2 R-7 | services/runtime/workforce_seed/writers.py, pack_checks.py, services/tests/test_pack_worker_org_unit.py (mới) | owner_sub COALESCE |
| A3 | T-3 R-8 | services/runtime/workforce_seed/pack_sync.py, pack_sync_db.py, loader.py, services/tests/test_pack_sync_retire.py (mới) | _pack_ref, db.record |
| A4 | T-4 R-9 | services/ui-v2/src/pages/WorkflowRun.tsx, pages/workflowRunInputs.ts, lib/types.ts, test FE mới; BE endpoint cấp inputs + validator definition (KHÔNG pack_checks/loader/writers) | grid Tailwind |
| A5 | T-5 R-10 | services/api/routes_workflow_templates.py, services/runtime/report_delivery/template_store.py, ui-v2 lib/workflowTemplatesApi.ts, lib/artifactPreview/*, components/runs/preview/*, components/runs/RunFileField.tsx, components/workflows/StoredTemplateManager.tsx, src/i18n/en/*.json, src/i18n/vi.json, tests | /artifacts/{id}/download-url, ArtifactPreviewButton |
- Exit gate: `test-eks.sh` -k "finish or pack_sync or org_unit or stored_template or workflow_templates" xanh; `npm run check:fe && npm run test` xanh.
- Handoff: docs/_handoff/hr-bhxh-worker-consolidation-stage-1-done.md

### Stage 2: data (T-6) — Reads stage-1-done
Fragment 12a/12b, authoring hr-h6, --finish, xoá hr-bhxh-decrease.json, manifest retired, test pack + golden.
- Exit gate: --finish idempotent (`git diff --exit-code` lần 2), pack_lint, test-eks -k "hr_bhxh or s2_h6 or wf_readiness or manifest or intent".

### Stage 3: docs (T-7) ∥ deploy + E2E (T-8)

### Final: senior review (G8) → scan (G9) → B test → commit + MR `Closes #1775`

## ORCHESTRATOR
re-read spec mỗi stage · verify gate bằng lệnh · FAIL ⇒ G4.3 · ghi handoff · chạy stage sau.
## ERROR RECOVERY
agent thiếu ⇒ chạy lại phần thiếu · infra down ⇒ restart, không mock.
## FINAL EXIT
R/T 100% ✅ · E2E qua ingress EKS · review 0 P0–P1 · scan CLEAN · commit sau khi B xác nhận.
