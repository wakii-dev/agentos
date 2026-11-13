# chat-run-result-tables — stage 2 · agent D (T-4 Cowork, 2026-11-04)

> Không commit. Không sửa spec (ô T-4 để orchestrator đánh dấu).

## Files
- MỚI `apps/cowork/src/ui/RunResultTablesView.tsx` (210 dòng ≤ 300) — `RunResultTablesView({results, runId})` + hàm thuần `formatCell`, `resultHeader`, `resultCellText`, `hiddenRows`, `statusNote`; hằng `CHAT_RESULT_MAX_ROWS = 20`, `TOO_LARGE = "too_large_for_chat"` (mirror `services/runtime/ai/chat_card_run_result.py`).
- MỚI `apps/cowork/src/ui/RunResultTablesView.test.tsx` (10 test).
- `apps/cowork/src/ui/RunResultView.tsx` (257 → 262) — `{card.results && <RunResultTablesView …/>}` sau dòng quy tắc, ở CẢ hai variant (`full` = tab Lượt chạy / Dạy việc, `summary` = chat).
- `apps/cowork/src/ui/RunResultView.test.tsx` (+2 test).
- `apps/cowork/src/cards.ts` (390 → 419) — `export type { RunResultTable }` (kiểu sinh ra); `isResultTable` + `isRunResultExtras` kiểm `results` nếu có (hỏng ⇒ bỏ cả thẻ, như `diff`); KHÔNG kiểm trần 20 dòng (F-10).
- `apps/cowork/src/cards.test.ts` (+3 test; gồm `summaryCard` vì `runLive.test.ts` ngoài danh sách file).
- `apps/cowork/src/runLive.ts` (271 → 273) — `summaryCard` chép `results` NGUYÊN VẸN (không cắt dòng).

## Luật vẽ (spec R-3/R-4/R-7, §6)
- Bảng 1 có `headline_column` (∈ `columns`) ⇒ mỗi dòng (≤ 20): `Kết luận: <ô>` — ô NGUYÊN VĂN (chỉ `formatCell` cho kiểu không phải chuỗi; KHÔNG áp nhãn giá trị) + `<dl>` các `key_columns` (nhãn cột : `resultCellText`). Không khai ⇒ bảng thường.
- Bảng 2 ⇒ bảng đủ cột (≤ 20 dòng). Bảng 3+ ⇒ `<details>` "Xem thêm N bảng".
- Nhãn cột = `column_labels[i] ?? columns[i]`. Nhãn giá trị: chuỗi khớp nguyên, số nguyên theo `String(int)`, kiểu khác không đổi; không khớp ⇒ giá trị thô. Ô: rỗng/null "chưa có", bool "Có"/"Không", số `vi-VN` không làm tròn, object JSON — như `RunResultTables.tsx::formatResultCell`.
- Dư dòng = `row_count − min(rows.length, 20)` ⇒ "Còn N dòng — xem chi tiết": trên máy (`isDesktopHost()`) là nút gọi `portalOpen("/runs/<id>")` (đường mở Portal có sẵn, host ghép origin, `isPortalPath` chặn path lạ; lỗi ⇒ `ErrorNote`); web bundle ⇒ chữ thường.
- Trạng thái ≠ `succeeded` ⇒ câu y hệt `STATUS_NOTE` trang lượt chạy (skipped/failed/not_run/no_table/unreadable, còn lại "Bước này chưa có kết quả.") + `too_large_for_chat` "Bảng này lớn — xem ở trang lượt chạy."; không dòng, không "Còn N dòng".
- Chữ tiếng Việt viết thẳng (quy ước Cowork, không có `t()`); a11y: vùng `role="region"` + `aria-label`, bảng cuộn `role="region"`+`tabIndex`, `th scope="col"`, `<details>/<summary>` gốc; chỉ token (`text-ink`, `text-muted`, `border-line`, `bg-card-2`, `text-accent`).

## Tương thích ngược (R-9)
- Thẻ không `results` ⇒ không vùng bảng, vẽ như cũ (test `RunResultView.test.tsx`; `isChatCard(SAMPLES.run_result)` vẫn true; `summaryCard(base)` không có khoá `results`).
- Bản Cowork cũ: chép `HEAD:apps/cowork/src/cards.ts` ra file tạm, chạy `isChatCard({...SAMPLES.run_result, results:[bảng]})` ⇒ `true` (1 passed) — guard HEAD không kiểm khoá lạ ⇒ bỏ qua trường. File tạm đã xoá.
- Rust: `cargo test contracts` 3 passed (không đổi).

## Cổng thoát (đã chạy)
- `npm run typecheck` exit 0.
- `npx vitest run src/cards.test.ts src/ui/RunResultView.test.tsx src/ui/RunResultTablesView.test.tsx src/ui/rowEnrichCards.test.tsx`: 4 file, 48 passed.
- `npx vitest run` (cả bộ): 410 passed, 0 đỏ.
- `(cd src-tauri && cargo test contracts)`: 3 passed.
- Red-when-reverted: bỏ kiểm `results` trong `isRunResultExtras` + bỏ dòng chép trong `summaryCard` ⇒ 3 test `cards.test.ts` đỏ; đã khôi phục.
- `bash scripts/secret-scan.sh` 7 file code + handoff này: BLOCK=0 WARN=0 INFO=0 CLEAN.
