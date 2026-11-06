# Stage 2 done — FE (T-4), 2026-11-06

Files: ChatApprovalCard.tsx (mới), useApprovalDecision.ts (mới), kbCardTypes.ts, runResultPoll.ts, IntentRunCards.tsx, IntentCards.tsx, ChatBubble.tsx, useKbChat.ts, Approvals.tsx, KbChat.tsx, i18n, 2 guide.
Thẻ: nút "Xem và duyệt" chỉ khi `can_decide === true`; còn lại chỉ đọc + `blocked_reason`. Sau quyết định: invalidate hội thoại, nonce poll.

Số đo: check:fe OK; vitest 2 đỏ trùng origin/ci (#1792), 24 test mới.
Chưa kiểm: trình duyệt thật, ca ký nhiều người (nút có thể còn sau chữ ký một phần). Tạm miễn G13 (local-overrides), chạy ở chốt chặn trước commit/MR.
