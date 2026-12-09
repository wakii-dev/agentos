# ui-ux-polish-wave-2 — Stage 1b (R-B1, R-B2) done

## File đã sửa (chưa commit)
- `services/ui-v2/src/pages/Approvals.tsx` — TABS: pending, failed, approved, rejected, all (281 dòng). `useApprovalFilters` `TAB_IDS` chỉ là tập hợp lệ, không đổi. `useTabStrip` đọc theo DOM nên phím ←/→ theo thứ tự mới.
- `services/ui-v2/src/components/approvals/FailedRunsPanel.tsx` — SearchBox (hideLabel) cùng hàng flex-wrap với KindFilter, chỉ hiện khi `all.length > 0`. Lọc `item_key` (trim, không phân biệt hoa thường) AND với loại lỗi. State `useState`, không đổi URL. Placeholder dùng lại `FILTER_MSG.searchPlaceholder` (229 dòng).
- `FailedRunsPanel.messages.ts` — thêm khoá mới, đổi chữ `emptyFiltered`.
- `src/i18n/en/work.json` — bản EN của hai khoá trên.
- Test: `Approvals.test.tsx`, `FailedRunsPanel.test.tsx`.

## Khoá i18n
| id | vi | en |
|---|---|---|
| `work.approvals.failed.search-label` (mới) | Tìm theo mã ticket | Search by ticket key |
| `work.approvals.failed.empty-filtered` (ĐỔI chữ) | Không có dòng nào khớp bộ lọc. (cũ: "Không có dòng nào thuộc loại này.") | No rows match the filters. (cũ: "No rows of this kind.") |

Ghi chú: chữ cũ của `emptyFiltered` không chứa "khớp" nên đổi để đúng spec và đúng cho cả ô tìm. `vi.json` chưa cập nhật, orchestrator chạy `npm run i18n:extract`. Không test nào khác dùng chữ cũ.

## Test
- Sửa `Approvals.test.tsx`: test "tab Chạy lỗi đứng sau Tất cả…" chốt thứ tự cũ, đổi thành R-B1 kiểm đúng 5 nhãn theo thứ tự Chờ duyệt · Cần xử lý · Đã duyệt · Đã từ chối · Tất cả (giữ kiểm viên đếm). Test `?tab=failed` có sẵn vẫn xanh.
- Thêm `FailedRunsPanel.test.tsx`: R-B2, gõ " tads-6850 " ⇒ 2 dòng TADS-6850x; kết hợp loại needs_review ⇒ 1 dòng; "zzz" ⇒ "Không có dòng nào khớp…"; kiểm placeholder và nhãn ẩn.

## Kết quả lệnh (services/ui-v2)
- `npx tsc --noEmit` exit 0
- `npx eslint src/pages/Approvals.tsx src/components/approvals --max-warnings=0` exit 0
- `npx vitest run src/pages/Approvals src/components/approvals` 18 file, 307 test xanh
