# ams-approval-card-ticket-info — Execution Prompt
> Plan: docs/specs/ams-approval-card-ticket-info.html (approved 2026-11-20) · Stages: 5 (+T-13 sau deploy) · Deliverables: T-1…T-13

## TASK
Phiếu duyệt AMS: bỏ mã/tên ticket khỏi tiêu đề, `ticket_view` chuẩn hoá ở tầng chung (`enrich_card`, 5 nguồn), tập ticket `issue_keys`, tiêu đề mặc định theo bước, mô tả ticket + `captured_at` (R-9).

## WORKING DIR
`tmp/wt-2310`, nhánh `feat/2310-ams-approval-card-ticket-info` (rebase lên `origin/ci` `bcfcea97` ngày 2026-11-20).

## CONTEXT
- Máy dev KHÔNG có quyền EKS (không AWS CLI, không kubeconfig) ⇒ không chạy được `scripts/test-eks.sh`, deploy, E2E.
- Owner chọn phương án (b) 2026-11-20: code toàn bộ, kiểm tại máy phần chạy được; pytest/E2E chạy sau trên máy có EKS.
- Kiểm tại máy: `npm run check:fe` + vitest (UI); `ruff`; pytest **thuần** (không DB) bằng `d:\Work\agentos\.venv\Scripts\python.exe -m pytest --noconftest -p no:cacheprovider <file>` — chỉ là kiểm sớm, KHÔNG thay exit gate EKS.
- Số liệu đổi so với spec (đo trên `bcfcea97`): `workflow.py` 2055 dòng (ratchet 2218); `wf_ams_w1_02` 1.29.1 (đích 1.30.0); `wf_ams_w1_01` 1.49.0.

## OWNER DECISIONS
OQ-1…OQ-9 trong spec (đã chốt 2026-11-19).

## CONSTRAINTS
G0, G4, G5 (budget, env chỉ trong config allowlist), P1.5, P2.3, P5. Không commit trong stage. Không sửa file ngoài danh sách của task.

## STAGES
Theo spec §Tasks (Stage 1: T-1, T-2, T-3, T-4 · Stage 2: T-5, T-6 · Stage 3: T-7, T-8, T-9 · Stage 4: T-10, T-11 · Stage 5: T-12 — cần EKS).
Handoff mỗi stage: `docs/_handoff/ams-approval-card-ticket-info-stage-N-done.md`.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu. Không có EKS ⇒ ghi "pytest EKS: chưa chạy" trong handoff, không mock infra.
