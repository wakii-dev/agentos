# ams-sr-data-export — Execution Prompt
> Plan: docs/specs/ams-sr-data-export.html (approved 2026-12-01) · Phase 1 only · Stages: 5 · Deliverables: T-1..T-8 (T-9 = A ký RAI)

## TASK            SR-06.1/07.1/08.1 thành quy trình điều phối (Phase 1: tới phiếu AMS, dừng mail_deferred).
## WORKING DIR     /home/dieppnn/agentos, branch feat/2613-ams-sr-data-export (cắt từ ci). Issue #2613.
## CONTEXT         Pack hoàn chỉnh = draft + overlay authoring/ ghép bằng hàm --finish (services/tests/_dwf_finish_support.py).
                   Test chạy trên EKS: bash scripts/test-eks.sh <files>. Tool chức danh ICT có trên aegis CI (aegis!460); LC mock.
## OWNER DECISIONS spec §Requirements Rev 2 + docs/requirements/ams-sr-data-export.md §12.
## CONSTRAINTS     G0, G4 (đọc module + caller + mẫu trước khi viết), P1.2 (không hardcode theo UC), P2.3, P5.
                   Sub-agent (Kiro) chỉ sửa file của task; không git commit/push, không kubectl ghi, không *agentops*.
## STAGES (DAG)    theo spec §Tasks: 1 (T-1 ∥ T-2 ∥ T-3) → 2 (T-4) → 3 (T-5 ∥ T-6) → 4 (T-7) → 5 (T-8).
                   Exit gate = lệnh ở cột Exit gate của spec. Handoff: docs/_handoff/ams-sr-data-export-stage-N-done.md.
## ORCHESTRATOR    Claude Code: giao task cho Kiro, kiểm cổng bằng lệnh, ghi handoff, quét bảo mật, commit, MR.
