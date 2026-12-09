# ui-ux-polish-wave-2 — Stage 3 (E2E selectors) done

Không commit, không push, không sửa `src/`. Chỉ đổi bộ chọn / thao tác mở tab; không đổi khẳng định, ý nghĩa hay timeout.

## File
**Mới:** `services/ui-v2/e2e/helpers/teach.ts` — `draftPanel`, `stepActions` (`teach-step-actions` trong draftPanel), `openTeachStep(page, "Hiểu việc"|"Các bước"|"Chạy thử"|"Kích hoạt")` (bấm tab trong tablist "Các bước dạy việc", `exact`, rồi chờ `aria-selected=true`).

**Sửa:**
- `teach.spec.ts` (dùng helper; bỏ `draftPanel` cục bộ):
  - `stepCount` tự mở tab ② trước khi đọc (mọi poll `stepCount` đều đúng tab).
  - Test "kể việc": mở ① trước "Chưa có gì — hãy mô tả việc bên trái".
  - "kéo 2 file mẫu" và "O-5 F5": `card.locator("summary").click()` ⇒ `card.getByRole("button").click()`; `columnheader`/`cell` ⇒ `samplePanel(page)…`, kiểm ngay trong vòng lặp từng file.
  - "trả lời câu hỏi lại": sau poll `stepCount` mở ② rồi mới lấy `steps`; mở ① trước `understanding` (article.first()).
  - "chạy thử ⇒ phán quyết": mở ③; nút "Chạy thử" (exact) và `teach-readiness-reason` lấy từ `stepActions`.
  - "kích hoạt BẮT BUỘC chọn chủ": mở ④; nút "Kích hoạt quy trình" + `teach-activate-blocked` (2 chỗ) từ `stepActions`; `panel` (activatePanel) còn dùng cho "Ai phụ trách", "Tên quy trình", `teach-owner`.
  - "O-2 Xem chi tiết": mở ② trước nút "Xem chi tiết".
  - "O-2 hoàn tác": mở ① trước `understandingBefore`; poll so sánh mở ① mỗi lần.
  - "O-1 kích hoạt": mở ②, bấm "Chạy thử" ở thanh dưới (tự sang ③), mở ③ rồi kiểm `trial`; mở ④ cho tên/owner; nút "Kích hoạt quy trình" từ `stepActions`.
- `mcp-onboarding.spec.ts`: dùng helper (bỏ `draftPanel` cục bộ); mở ② sau `goto` ở test 1 và sau `reload` ở test 2 (cũng phủ `devicePanel`, `[data-step-system]`, "Chờ duyệt").
- `teach-lesson.spec.ts`: `freshLesson` mở ② trước khi chờ `lesson-panel` (mọi pha dùng chung).
- `teach-recorded.spec.ts`: test 1 mở ② trước `device-step`. Test 2 (`teach-run-result`) giữ nguyên theo handoff stage 1A.

## Kết quả lệnh (services/ui-v2)
- `npm run check:e2e` (tsc e2e): exit 0.
- `npx eslint e2e --max-warnings=0`: KHÔNG chạy được, eslint config bỏ qua toàn bộ `e2e/` ("all of the files matching the glob pattern e2e are ignored", exit 2). Không phải lỗi do thay đổi.
- E2E thật: **chưa chạy** (cần cluster).

## Lưu ý / chưa kiểm
- `getByRole("button")` trên article file mẫu giả định mỗi article chỉ có một nút (chip) theo handoff stage 2; chưa xác nhận trên trình duyệt.
- Test "chạy thử" bấm "Chạy thử" ở ③ khi chưa có kết quả; nếu bản nháp 0 bước nút bị khoá (như hành vi mới của spec).
- Viewport project teach là 1440×900 (playwright.config) nên không cần tab "Bản nháp" của tablist hẹp.
