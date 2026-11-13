# ams-inc-08-1-aegis (bản nháp 7) — Execution Prompt
> Plan: docs/specs/ams-inc-08-1-aegis.html (B duyệt 2026-11-12) · Stages: 2 + final · Deliverables: T-25…T-29 · Issue #2007, #2008, #2009

## TASK            Phản hồi test AMS 12/11: R-16 ô đầu vào bỏ trống bị kết quả bước chiếm tên (lỗi PL), R-17 hộp duyệt, R-15 nhiều mã đơn.
## WORKING DIR     3 worktree từ origin/ci f10a17b3: tmp/wt-2007 (fix/2007-…, T-25 + spec), tmp/wt-2008 (feat/2008-…, T-26), tmp/wt-2009 (feat/2009-…, T-27, T-28).
## CONTEXT         Máy không có EKS (local-overrides): kiểm local bằng ruff, lint-guardrails, pytest --noconftest offline, npm check:fe/test; pytest PG + E2E ở chốt chặn trước MR. Không commit trong stage. Venv: <repo>/.venv.
## OWNER DECISIONS Gom một lần chuyển giao W1-02 mỗi ticket; ưu tiên kết luận là dữ liệu (AD-56); bỏ nhóm lý do, ghi chú chỉ bắt buộc khi Từ chối (ADR-0104); W1-01 danh sách để #2010.
## CONSTRAINTS     G0, G4 (file list cố định, đọc caller + mẫu trước khi viết), G5 (size budget, env allowlist), P1.2 (không hardcode theo use case trong code production), P4 (token/i18n/a11y), P7.

## STAGES (DAG)
### Stage 1 (song song, không chung file)
| Agent | T | FILES TO WRITE | Mẫu / canonical |
| engine | T-25 (#2007) | services/runtime/workflow.py, executor.py, workflow_frontier.py, module chung mới (khai vars input), test mới | `step_for_each.FOR_EACH_PATCH` (cách dùng workflow.patched) |
| approval | T-26 (#2008) | services/ui-v2/src/components/approvals/*, lib/approvalsApi.ts, các test liên quan, i18n en/vi, docs/roadmap/decisions/0104-*.md, docs/guide/user-guide.html + agentops-user-guide.html | `Field required` trong components/ui.tsx |
| shared | T-27 (#2009) | operations/transform.py, packs/library-table.json, specs/expr_text.py + expr_engine.py, intent/slots.py, test mới | `regex_extract`, `table_group_summary` |
- Exit gate: ruff + lint-guardrails xanh; test mới xanh và đỏ khi revert; npm check:fe + test (T-26). Handoff: docs/_handoff/ams-inc-08-1-aegis-draft7-stage-1-<agent>.md trong worktree của agent.

### Stage 2 — Reads stage-1 handoffs
| pack | T-28 (#2009) | pack W2 (authoring + drafts + thành phẩm qua finish), bảng ams_w2_conclusions, golden + fixtures | golden INC-08.1 hiện có |
- Exit gate: golden exit 0, _broken exit 1, pack_lint 0 finding, 12 workflow W2 khác không đổi.

### Final: T-29 review G8 → scan G9 → chốt chặn EKS/pipeline → B test → commit → MR (#2007 trước) → chạy lại FADS-51725 + ticket nhiều đơn trên CI.
