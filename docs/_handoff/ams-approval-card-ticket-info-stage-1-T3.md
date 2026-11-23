# ams-approval-card-ticket-info — Stage 1 · T-3 done (UI tập ticket + mô tả + ghi nhận)

Worktree `tmp/wt-2310`, nhánh `feat/2310-ams-approval-card-ticket-info`. Chưa commit.

## Files (LOC sau sửa)
| File | LOC | Ghi chú |
|---|---|---|
| services/ui-v2/src/lib/approvalTicketView.ts | 108 | tập ticket, description, captured_at |
| services/ui-v2/src/components/approvals/TicketViewPanel.tsx | 112 | dòng Các ticket, Mô tả (thu gọn), dòng ghi nhận |
| services/ui-v2/src/components/approvals/ApprovalList.tsx | 156 | `ticketLine = ticketLineOf(ticket)` |
| services/ui-v2/src/lib/format.ts | 103 | thêm `fmtConversationTime` |
| services/ui-v2/src/lib/format.conversationTime.test.ts | mới | 7 test |
| TicketViewPanel.test.tsx / ApprovalList.test.tsx | mở rộng | |
| src/i18n/en/work.json, src/i18n/vi.json | +8 khoá | vi.json sinh bằng `npm run i18n:extract` |

## Export mới
- `approvalTicketView.ts`: `TicketView` thêm `issue_keys: string[]` (bắt buộc, [] khi không có), `description?`, `captured_at?`; `ticketSetLine(keys)`, `ticketLineOf(view)`. `ticketViewOf` đọc phòng thủ (issue_keys: trim, bỏ rỗng/trùng, tối đa 200; captured_at chỉ nhận chuỗi `Date.parse` hợp lệ); hasAny = issue_keys ∪ chuỗi, KHÔNG tính captured_at.
- `format.ts`: `fmtConversationTime(iso)` — **TẠO MỚI** (grep ban đầu không thấy). Giờ local, `dd/mm/yyyy · hh:mm`, 24h, đệm 0, vi = en, rỗng/sai ⇒ "—".

## i18n (8 khoá, vi defaultMessage + en)
work.approvals.ticket-view.{set-label, description, description-more, description-less, captured, captured-hint}, work.approvals.ticket-set.{summary, summary-more}.
Lưu ý: vi dùng `{count, plural, other {{count} ticket}}` (formatjs verify đòi cùng kiểu biến với en plural; thuần `{count}` bị fail check:i18n).

## Hành vi
- Danh sách: tập ⇒ "N ticket: A, B, C [và M ticket khác]"; một ticket đủ tiêu đề giữ "ưu tiên · mã · tiêu đề"; thiếu tiêu đề ⇒ "ưu tiên · mã" hoặc chỉ mã; không ticket_view ⇒ không dòng. Danh sách không đọc description/captured_at.
- Panel: phiếu tập hiện dòng "Các ticket"; các dòng Tiêu đề/Ưu tiên/Người tạo/Trạng thái/Mã trống bị ẩn khi là phiếu tập (quyết định nhỏ của T-3, tránh năm dòng "chưa có"); phiếu một ticket không đổi. Mô tả: `whitespace-pre-wrap break-words`, `line-clamp-5` khi chưa mở; nút `<button type="button" aria-expanded aria-controls>` Xem thêm/Thu gọn khi >5 dòng hoặc >350 ký tự. Dòng "Dữ liệu ticket ghi nhận lúc …" + chú thích chữ hiện sẵn, chỉ khi captured_at hợp lệ.

## Lệnh
- `npm ci` (ui-v2): OK.
- `npm run check:fe`: exit 0 (lint, tokens 0 vi phạm, i18n ids=6535 en=6535 failures=0, tsc, tsc e2e).
- `npx vitest run` 3 file T-3 (TicketViewPanel 26, ApprovalList + format.conversationTime): 43/43 pass.
- `npx vitest run src/components/approvals src/lib`: 71 file pass, 919 test pass, **4 file fail (4 test)** không thuộc T-3: `auditEventCatalog.test.ts` (7 loại sự kiện BE chưa có nhãn, do code backend khác trong worktree), `kbDocLabels.test.ts` (SubtleCrypto.digest trong môi trường Windows/jsdom), `roleLabels.test.ts` (`marketing.approver` chưa có nhãn). `authToken.test.ts` và `useTabStrip.test.tsx` đỏ khi chạy cả cụm nhưng xanh khi chạy riêng (nghi timeout dưới tải). Chưa đối chiếu với baseline `origin/ci` sạch (G4.3.7) nên chưa phải kết luận "red sẵn".
- Exit gate vitest chưa đạt 0 do các test ngoài phạm vi trên.