# ams-inc-08-1-aegis (bản nháp 5) — Execution Prompt
> Plan: docs/specs/ams-inc-08-1-aegis.html (duyệt 2026-11-06) · Stages: 3 · Deliverables: T-17…T-23 · Issue #1888

## TASK            INC-08.1 tự giao PIC theo kết luận + đính kèm ảnh bằng chứng lên ticket (R-10…R-13).
## WORKING DIR     tmp/wt-1888, nhánh feat/1888-inc-08-1-evidence-pic (từ origin/ci)
## CONTEXT         Máy không có EKS: kiểm local bằng ruff, pack_lint, `pytest --noconftest -o addopts='' -p no:cacheprovider`; PG chờ pipeline. Không commit trong stage.
## OWNER DECISIONS Phương án A (ảnh từ API); paid + mismatch ⇒ ict; partly/not_paid ⇒ payment; AD-30…AD-36.
## CONSTRAINTS     G0, G4, G5, P1.2 (không hardcode theo use case trong code production), P7 (không host nội bộ).

## STAGES (DAG)
### Stage 1: phần dùng chung
| Agent | T | FILES TO WRITE | Mẫu |
| render | T-18 | services/runtime/report_delivery/renderers.py, services/runtime/operations/report.py (nếu cần), packs/library-report.json, test mới | table_report_file, _pdf_bytes |
| file-input | T-19 | services/runtime/tools/mcp_client_hub.py, tools/mcp_file_input.py (mới), tools/approval_preview.py, packs/library-atlassian-aegis.json, tools/mcp_mock/fixtures/jira-files-write.json (mới), infra/eks/mcp-mocks.yaml, docs/specs/_tools/dwf_catalog.py + dwf_server_notes.py, test mới | mcp_file_ingest.py, object_refs.py |
- Exit gate: ruff + test mới xanh; pack_lint 0 finding. Handoff: docs/_handoff/ams-inc-08-1-aegis-draft5-stage-1-done.md

### Stage 2: workflow — Reads stage-1-done
| w1 | T-20 | overlay + pack W1 (chỉ W1-02, AD-25), bảng ams_team_pic, golden W1-02 |
| w2 | T-21 | overlay + pack W2 (chỉ INC-08.1), bảng ams_w2_conclusions, golden INC-08.1 |
- Exit gate: golden exit 0, _broken exit 1; pack_lint 0 finding; workflow khác không đổi. Handoff: stage-2-done.

### Final: T-22 Console CI (tự phát hành) → G8 → scan → B test → commit → merge → T-23 chạy thật (hỏi trước khi ghi Jira).
