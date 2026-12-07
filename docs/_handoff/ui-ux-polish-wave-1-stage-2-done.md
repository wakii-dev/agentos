# ui-ux-polish-wave-1 — Stage 2 done (R-B4, R-B5, R-B6, U-1 ở Ca làm)

Sub-agent bị huỷ giữa chừng (B thấy chậm). Orchestrator rà lại phần đã sửa và tự chạy cổng kiểm. Không commit.

## File đã sửa
- `services/ui-v2/src/pages/Runs.tsx` (246 dòng): server lọc; bỏ lọc client và `filteredNote`; ô tìm debounce 250ms; đổi bộ lọc ⇒ trang 1; `ErrorNote onRetry`; ô quy trình lấy từ danh mục + ca trên trang; nút CSV `ml-auto shrink-0`.
- `services/ui-v2/src/lib/api.ts`: `listRuns` nhận `since, status[], workflow_id, q, mine` (mine chỉ gửi khi true).
- `services/ui-v2/src/lib/useWorkflowNames.ts`: trả thêm `items` từ Map đã nạp, không gọi API mới.
- `services/ui-v2/src/lib/labels.ts` + `labels.test.ts`: bỏ `queued` khỏi `WAITING_RUN_STATUSES` (xem Quyết định).
- Test: `Runs.test.tsx`, `Runs.pagination.test.tsx`, `Runs.error.test.tsx` (sửa theo hành vi mới), `Runs.filters.test.tsx` (mới).
- i18n: khoá `work.runs.list.filtered-note` đã bỏ (`check:i18n` xanh).

## Ánh xạ tab → params
- Của tôi ⇒ `mine=true`
- Cả nhóm ⇒ không thêm gì (như cũ, B quyết định)
- Đang chờ ⇒ `status=pending&status=awaiting_approval&status=awaiting_login`
- Lỗi ⇒ `status=failed`
- Mọi tab: `since` = now − 7/30 ngày, hoặc 00:00 ngày 1 tháng này giờ máy (ISO UTC), tính lại chỉ khi đổi khoảng ngày.

## Quyết định tự đưa ra
- `queued` không có trong `runs.status` (`_status_vocab`: pending, running, awaiting_approval, awaiting_login, degraded, succeeded, partially_failed, failed, cancelled). Gửi nó lên server ⇒ 422 cả tab "Đang chờ". Bỏ khỏi `WAITING_RUN_STATUSES`; `isWaitingRunStatus("queued")` giờ false — không ca nào mang trạng thái này nên không đổi hành vi hiển thị.
- Ô quy trình gộp danh mục + ca trên trang, để quy trình đã xoá nhưng còn ca vẫn chọn được.

## Cổng kiểm (orchestrator tự chạy)
- `npm run check:fe`: exit 0.
- `npx vitest run src/pages/Runs src/lib/labels src/lib/useWorkflowNames src/components/ui.test.tsx src/components/teach src/components/devices src/pages/Devices src/styles.contrast.test.ts`: 451/453 lần đầu; 2 đỏ do timeout `findBy*` khi máy tải nặng (Devices, WriteConfirmations). Chạy lại riêng: 31/31 xanh. Tổng 453/453.
- BE (stage 1b): 32/32 trên EKS.
