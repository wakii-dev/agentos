# Stage 1 done — ams-approval-card-ticket-info (#2310)

Chi tiết từng task: `-stage-1-T1.md`, `-stage-1-T2.md`, `-stage-1-T3.md`; T-4 xem dưới.

| Task | Trạng thái | Kiểm tại máy (2026-11-20) |
|---|---|---|
| T-1 lõi `approval_ticket.py` (327 LOC) + 2 Counter + 2 getter | ✅ code | pytest `--noconftest`: 51 passed; ruff sạch |
| T-2 `server_serving_read` (`mcp_options.py` 499 LOC) | ✅ code | pytest `--noconftest` 4 passed; `test_approval_actor_ready.py` cần PG — chưa chạy |
| T-3 UI (`approvalTicketView.ts`, `TicketViewPanel.tsx` 112, `ApprovalList.tsx`, `fmtConversationTime` tạo mới, 8 khoá i18n) | ✅ code | `npm run check:fe` exit 0; 3 file test T-3: 43/43. Toàn `src/components/approvals src/lib`: 919 pass, 4 đỏ ở file KHÔNG bị nhánh chạm (`auditEventCatalog`, `kbDocLabels`, `roleLabels`, `useTabStrip`) — chưa so baseline sạch |
| T-4 bộ lọc khớp `issue_keys` | ✅ code | `test_approval_filters.py` import `services.api.app` ⇒ cần PG — chưa chạy |

Lệch spec do tác giả agent tự quyết (ghi vào §Design Autonomous Decisions khi cập nhật spec):
- T-3: phiếu tập ẩn 5 dòng trống (Tiêu đề/Ưu tiên/…) thay vì hiện "chưa có".
- T-3: chuỗi vi `ticket-set.summary` dùng `{count, plural, other {…}}` để qua `check:i18n` (en có plural).
- T-1: khối khai sẵn `issue_keys` (W1-03, run không có mã) vẫn được đóng `captured_at`, nguồn `declared`.

**Exit gate EKS stage 1: CHƯA CHẠY** (máy không có quyền EKS). Lệnh cần chạy trên máy có EKS: xem spec §Tasks "Exit gate từng stage", dòng 1.
