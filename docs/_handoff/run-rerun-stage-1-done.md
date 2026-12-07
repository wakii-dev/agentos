# run-rerun — stage 1 done (2026-12-03)

Reads: run-rerun-stage-1-backend-done.md, run-rerun-stage-1-frontend-done.md, Reviewer Log Pass 1 trong spec.

## Exit gate (orchestrator chạy lại)
- ruff trên mọi file .py đổi: sạch.
- `npm run check:fe`: 0; `npx vitest run`: 331 file / 3421 test xanh.
- contracts-check (index tạm có contracts/ staged): OK.
- pytest `services/tests/test_run_rerun.py` + test start_run cũ: CHƯA CHẠY — `scripts/test-eks.sh` dừng ở
  `aws ecr get-authorization-token` (AccessDenied cho user của profile agentos-dev). Cluster vào được.

## Orchestrator thêm sau stage
- FE kiểm trước khi gửi "Chạy lại": ô bắt buộc của bản mới mà ca cũ không có ⇒ không gửi, sang form sửa
  (`runFormModel.rerunMissingRequired`), vì server không bắt buộc ô chữ/ngày thường (quyết định giữ nguyên hành vi server).
- Issue #2685 (P3 tech-debt): auditEventCatalog.test.ts quét scripts/contracts/.venv.

## Còn lại
- T-4 chạy pytest; T-7 deploy + E2E — cả hai cần quyền ECR hoặc pipeline GitLab.
