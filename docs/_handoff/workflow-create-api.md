# workflow-create-api — Execution Prompt
> Plan: docs/specs/workflow-create-api.html (approved 2026-12-15) · GitLab #3182 · Stages: 4 · Deliverables: T-0…T-8

## TASK
Đội chuỗi tạo quy trình mới từ source bằng kỹ năng, bảng, tool đã có: dry run → bản nháp →
chạy thử đúng bản nháp → kiểm kết quả → publish khi đạt. Chỉ cộng thêm (R-11).

## WORKING DIR
/home/hungnt49/agentos/tmp/wt-3182, branch `feat/3182-workflow-create-api` (cut from origin/ci).
Phần skill (`agentos-process-design`, T-8) nằm ở nhánh #3134 (`tmp/wt-3134`), làm sau khi API xong.

## CONTEXT
- `POST /workflows/{id}/source-edits` (#3078) đã biên dịch source như cài pack rồi publish ngay.
- `POST /runs` nhận `workflow_version_id`; quy trình chưa publish ghim bằng snapshot (`ensure_pin`).
- Test PG chạy trên EKS: pod ad-hoc ns `agentos-test` + PG sidecar (ECR bị chặn, #2982).
- Không có route tạo bản nháp trong allowlist `agentos-api` ⇒ T-0 tái hiện bằng test PG trên
  EKS với đúng code `ci`; phép thử thật trên CI nằm ở E2E cuối (T-6).

## OWNER DECISIONS (spec §Open Questions, B 2026-12-15)
OQ-1 gắn 1 pack · OQ-2 khoá `_source_pack` · OQ-3 tự đặt mã, chỉ chặn trùng (DB + file pack);
seed không ghi đè quy trình mang `_source_pack` · OQ-4 sống trong DB · OQ-5 bước L3+ cần
`publish_wide` · OQ-6 chủ worker/admin · OQ-7 chưa làm trigger · OQ-8 thiếu credential ⇒ từ chối +
rollback · OQ-9 KHÔNG đóng đường publish thô (R-6 out) · OQ-10 `source-edits` thêm `publish`, mặc
định `true` · OQ-11 publish bản nháp từ source cần lượt thử đạt hoặc `force` + lý do · OQ-12 đầu vào
ca thử do người dùng chọn.

## CONSTRAINTS
G0, G4 (đọc trước khi viết, đường chuẩn, không đường thứ hai), G5 (size budget), P3 (PG-only, EKS),
R-11 không phá cái đang có, không commit trong stage, không push.

## STAGES (DAG)
### Stage 0: rà thiết kế độc lập (read-only) — ROOT T
- Exit gate: "Rà thiết kế: ĐẠT" + danh sách file; ghi vào spec §Reviewer Log Pass 1.
### Stage 1: backend (T-0, T-2, T-3, T-7) — một agent (các file dính nhau)
- Exit gate: test PG trên EKS xanh cho test mới; bộ test hiện có của điểm chạm không có đỏ mới
  so với origin/ci.
- Handoff: docs/_handoff/workflow-create-api-stage-1-done.md
### Stage 2: contract + allowlist + tài liệu (T-4, T-5 phần API)
- Exit gate: `make contracts-check`; test allowlist agentos-api.
### Stage 3: review (G8) → deploy → E2E trên CI (T-6) → skill (T-8, nhánh #3134)

## ORCHESTRATOR
Đọc lại spec mỗi stage · kiểm exit gate bằng lệnh · lỗi ⇒ G4.3 · ghi handoff · stage tiếp.

## FINAL EXIT
R/T 100% ✅ · E2E trên CI (tạo nháp → chạy thử → kiểm → publish) · review 0 P0–P1 · scan sạch ·
commit sau khi B thử và xác nhận.
