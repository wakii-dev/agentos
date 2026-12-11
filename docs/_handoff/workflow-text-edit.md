# workflow-text-edit — Execution Prompt
> Plan: docs/specs/workflow-text-edit.html (approved 2026-12-10) · Stages: 3 · Deliverables: T-1..T-5 · GitLab #3053

## TASK
Hai route: liệt kê câu chữ hiển thị sửa được của một quy trình, và áp danh sách sửa rồi xuất bản thành version mới. Thêm vào skill `agentos-api`.

## WORKING DIR
Checkout chính `/home/hungnt49/agentos`, nhánh `feat/3053-workflow-text-edit` (từ `ci`). Không tạo worktree.

## CONTEXT
- Khuôn mẫu: `restore_workflow_version` (`services/api/_workflows_lifecycle_routes.py`).
- Test PG chạy trên EKS, không chạy pytest `services/` trên máy dev.
- Skill `agentos-api` vào `ci` qua MR !1413; T-3 làm sau khi MR đó merge.

## OWNER DECISIONS
OQ-1 version mới hơn thì giữ, không làm cơ chế giữ câu · OQ-2 trường v1: tiêu đề bước, nhãn/ghi chú ô nhập, title/summary/approver_hint của thẻ duyệt.

## CONSTRAINTS
G0, G4 (không thêm ngoài spec), G5 (route ≤ 400 dòng, khác ≤ 500), P1.2 (không tên use case trong code production), P3.3 (route không prefix /api). Không commit trong stage.

## STAGES (DAG)
### Stage 1: T-1 → T-2 — một agent
FILES: `services/runtime/workflow_text_fields.json`, `services/runtime/workflow_text_edit.py`, `services/api/_workflows_text_edit.py`, `services/api/routes_workflows.py` (một dòng include), `contracts/` (+ generated), `services/tests/test_workflow_text_edit.py`, `services/tests/test_workflow_text_edit_route_pg.py`.
- Exit gate: test thuần xanh tại chỗ · test PG xanh trên EKS, không đỏ mới so với `origin/ci` · ruff · `make contracts-check` · `scripts/lint-guardrails.sh`.
- Handoff: `docs/_handoff/workflow-text-edit-stage-1-done.md`
### Stage 2: T-3 (skill) → T-4 (review, scan, MR, merge khi pipeline xanh)
### Stage 3: T-5 E2E trên CI bằng skill trên `wf_hr_12a.long_chau`

## FINAL EXIT
R/T 100% ✅ · review 0 P0–P1 · scan CLEAN · HR-12a có version mới với câu chữ đã sửa.
