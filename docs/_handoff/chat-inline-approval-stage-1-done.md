# Stage 1 done — backend (T-1, T-2, T-3), 2026-11-06

Files: chat_run_chain.py (mới), _kb_chat_viewer.py (mới), _kb_chat_follow.py, routes_approvals.py (`decide_refusal`), routes_kb_chat.py, chat_card_schema.py, chat_cards.py, chat_run_followup.py, kb_run_message.py, contracts sinh lại.

## Hợp đồng cho FE (T-4)
- Thẻ approval: thêm `can_decide?: boolean`, `blocked_reason?: string|null`. `approval_id`, `run_id` đã có. Thiếu `can_decide` = chỉ đọc. Không lưu trong transcript; `done` và `GET /kb/conversations/{id}` phủ theo người xem.
- `next_step`: `{run_id, kind, phase, cards, chain_run_ids?}`; `run_id` là lượt hiệu lực.
- Quyết định: `ApprovalDecisionDialog` + `POST /approvals/{approval_id}/decide`.
- Sau quyết định: invalidate `conversationKey(id)` và reset đồng hồ poll (`useRunResultPoll` khoá `since` theo hội thoại + tập pending; thêm nonce).
- `pendingRunIds`: đánh dấu `latest` cho mọi id trong `chain_run_ids ?? [run_id]`, dedupe theo `run_id`.
- Lượt con lỗi: lý do ở `run_status.status_text`.

## Quyết định orchestrator
- Lượt con degraded không có chip kiểm lại; chat nêu lý do + link. Đủ cho đợt này.
- Lượt con dùng lại ở 2 hội thoại: mở issue P3.
- `awaiting_login` hiện cho người không phải người duyệt: kiểm ở T-5.

## Số đo
ruff sạch; 224 test chat không cần PG xanh (70 mới); không chuyển giao: khung stream giống hệt origin/ci dc19754e; budget đạt; scan sạch.

## Chưa kiểm
Test PG/app (test_kb_chat_run_followup, test_approvals_separation_of_duties…), SQL thật, E2E. Tạm miễn G13 (local-overrides), chạy ở chốt chặn trước commit/MR.
