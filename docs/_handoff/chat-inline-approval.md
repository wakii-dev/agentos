# chat-inline-approval — Execution Prompt
> Plan: docs/specs/chat-inline-approval.html (duyệt 2026-11-06) · Stages: 3 · T-1…T-5 · Issue #1914

## WORKING DIR  tmp/wt-1914, nhánh feat/1914-chat-inline-approval (từ origin/ci)
## CONTEXT      Không có EKS: kiểm local (ruff, pytest --noconftest, check:fe, vitest); PG chờ pipeline. Không commit trong stage.
## CONSTRAINTS  G0, G4, G5, P1, P4; không mở route quyết định mới; không gọi LLM mới.
## STAGES
1. backend: T-1, T-2, T-3. Handoff: chat-inline-approval-stage-1-done.md
2. fe: T-4. Đọc stage 1. Handoff: chat-inline-approval-stage-2-done.md
3. G8 → scan → MR → deploy CI → T-5 chạy thật (hỏi B trước khi ghi Jira).
