# run-input-sample-file — Execution Prompt
> Plan: docs/specs/run-input-sample-file.html (B duyệt 2026-11-13) · Stages: 4 · Deliverables: R-1…R-7

## TASK
Ô tệp tải mỗi lượt khai `"sample": true` có "file mẫu" (chủ quy trình lưu, có phiên bản) và nút "Tải file mẫu" trên form chạy Portal, thẻ Tím Portal, thẻ form Cowork; file mẫu không bao giờ thành dữ liệu lượt chạy. HR-07a dùng cho `contract_list`.

## WORKING DIR
`/Users/macbook/orca/workspaces/agentos/HR-07`, nhánh `feat/1997-run-input-sample-file` (từ `ci`). Không commit trong stage.

## CONTEXT
- Kho: `workflow_stored_templates` + `report_delivery/template_store.py` (500/500 LOC) + `routes_workflow_templates.py` (140) — xem spec §Design AD-1…AD-6.
- Test PG: `scripts/test-eks.sh` cần kubeconfig EKS (máy này không có) ⇒ test PG ghi "chưa chạy"; offline: `.venv/bin/python -m pytest --noconftest -o addopts='' <files> -q -p no:cacheprovider`.
- FE: `cd services/ui-v2 && npx vitest run <files> && npx tsc --noEmit -p tsconfig.json && npm run check:i18n`. Cowork: `cd apps/cowork && npx vitest run …`, host `cargo test` trong `apps/cowork/src-tauri`.

## QUYẾT ĐỊNH B
Bỏ luật tự suy mã mẫu; làm nút tải file mẫu. s04h HR-07a chỉ bắt buộc 5 cột (A, B, F, G, H). Nội dung file mẫu do chủ quy trình soạn (AD-6).

## CONSTRAINTS
Rules §0, §3.7 (token/router/typed api/a11y/i18n), §5 (PG-only, migration idempotent, soft-delete), §6 (size budgets; `template_store.py` không được vượt 500 ⇒ logic mới ở `template_sample.py`), §9, §13.

## STAGES (DAG)
### Stage 1
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| S1 | T-1: migration `role`, store `role`, `template_sample.py`, API `?role=`, lint stored∧sample, test | migrations/workflow_stored_templates.py (+ registry nếu cần), report_delivery/template_store.py, report_delivery/template_sample.py (mới), services/api/routes_workflow_templates.py, module lint pack, contracts/schemas/worker-pack.schema.json (+ generated), tests tương ứng |
- Exit gate: pytest offline các module đụng tới; PG tests ghi chưa chạy; `make contracts-check` (hoặc gate G pre-commit).
### Stage 2 (đọc stage-1-done)
| S2a | T-2 UI v2 form chạy + trang cấu hình + note | ui-v2 lib/workflowTemplatesApi.ts, components/runs/RunFileField.tsx, pages/WorkflowRun.tsx, components/workflows/StoredTemplateManager.tsx, pages/ActivatedWorkflowDetail.tsx, i18n en/work.json (+vi gen), tests |
| S2b | T-3 thẻ chat server | runtime/ai/chat_card_schema.py, chat_card_form.py, api/_intent_chat.py, runtime/ai/surface_cowork.py, contracts/schemas/chat-card.schema.json (+generated), tests |
| S2c | HR-07a fragment (sample, note, s04h 5 cột, 1.2.2), pack regen, tests hr07a | fragment wf_hr_07a.json, packs/hr-h5-labor-contract-review.json, services/tests/test_hr_07a_*.py, golden nếu cần |
### Stage 3
| S3a | T-4 IntentFormFileField + kbCardTypes + i18n kb | ui-v2 components/kb/*, lib/kbCardTypes.ts, en/kb.json |
| S3b | T-5 Cowork form.ts, cards.ts, FormCardView.tsx, ipc.ts + host Rust | apps/cowork/** |
### Stage 4: T-6 merge ci → deploy → lưu file mẫu v1 → Playwright/Cowork E2E; T-7 review, scan, commit.

## ORCHESTRATOR / ERROR RECOVERY / FINAL EXIT
Như rules §2 khuôn. FINAL: R-1…R-7 ✅, E2E EKS bấm tải được, review 0 P0–P1, scan CLEAN, MR `ci`.
