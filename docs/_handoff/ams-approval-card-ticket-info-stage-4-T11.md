# ams-approval-card-ticket-info — Stage 4 · T-11 (tài liệu) done (#2310)

Worktree `tmp/wt-2310`, nhánh `feat/2310-ams-approval-card-ticket-info`. Chưa commit.

## File sửa
- `docs/guide/user-guide.html` (mục `approvals-ticket-view`): "mọi phiếu AMS có gắn ticket" thay cho chỉ W1-02; dòng Mô tả (bản chụp lúc tạo phiếu, tối đa 2000 ký tự, Xem thêm/Thu gọn); dòng "Dữ liệu ticket ghi nhận lúc …" kèm chú thích; phiếu cũ không có hai thứ này; phiếu gom nhiều ticket ("N ticket: …") không có Mô tả; tiêu đề không còn lặp mã ticket; dòng danh sách thiếu tiêu đề hiện "ưu tiên · mã".
- `docs/guide/agentops-user-guide.html`: cùng nội dung bằng tiếng Anh, trích đúng chuỗi UI (`Description`, `Show more`/`Show less`, `Ticket data recorded at …`, hint, `Tickets`).
- `docs/specs/ams-approval-card-ticket-info.html`: Changelog 2026-11-20; D-7 sửa version (INC-15.1 → 1.11.2 → 1.11.3, W1-02 1.29.1 → 1.30.0); D-11 thêm AD-20…AD-26; §Tasks T-1…T-11 = 🔄 kèm bằng chứng, T-12/T-13 giữ ⬜; Reviewer Log không đổi.

## Kiểm
- html.parser: không thẻ lệch (table/tr/td/th/section/ul/li/p/b/i/code/div) ở cả ba file.
- `git grep "ghi nhận lúc" -- docs/guide` thấy user-guide.html; EN guide có "recorded at".
- Chưa chạy pytest/E2E trên EKS nên không đánh ✅.
- T-10: chưa có handoff số liệu (chỉ thấy file `test_ams_approval_title_rules.py` chưa commit); ghi đúng như vậy trong §Tasks.
