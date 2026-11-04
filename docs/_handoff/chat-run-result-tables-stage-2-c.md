# chat-run-result-tables — stage 2 · agent C (T-3 Portal, 2026-11-04)

> Không commit. Không sửa spec / user guide (agent F). Chạy ở `services/ui-v2`.

## Files (đều trong danh sách được giao, + 1 file test nằm chỗ khác)
- `src/components/runs/RunResultTables.tsx` (106 → 163): `ResultTable` export, id tiêu đề = `useId()` (bỏ prop `index`); prop tuỳ chọn `maxRows`, `runId`; hàm thuần `resultHeader`, `resultCellText`; `MoreRowsLink`; hằng `TOO_LARGE_FOR_CHAT`; `STATUS_NOTE.too_large_for_chat`. Trang `/runs/:id` vẽ như cũ (không `maxRows` ⇒ mọi dòng + câu "Chỉ hiện…" như trước), chỉ thêm nhãn cột/giá trị khi có khai.
- MỚI `src/components/runs/ChatRunResults.tsx` (100) + `ChatRunResults.test.tsx` (149, 12 test).
- `src/components/kb/IntentCards.tsx` (203 → 208): `case "run_result"` ⇒ `<ChatRunResults results={card.results} runId={card.run_id} />`.
- `src/lib/kbCardTypes.ts`: `KbRunResultCard { card: "run_result"; run_id; results?: RunSummaryResultTable[] }` vào union `KbChatCard`.
- `src/lib/teachRunResultApi.ts`: `RunSummaryResultTable` thêm `column_labels?`, `value_labels?`, `headline_column?`, `key_columns?` (khớp OpenAPI stage 1).
- `src/components/teach/TeachRunResultCard.tsx` (89 → 93): `<ChatRunResults>` dưới `RunSummaryNumbers`; `previewFromCard` mang `results` của thẻ.
- `src/components/runs/RunResultTables.test.tsx` (+2 test), `src/components/kb/KbChatRunResultPoll.test.tsx` (+1 test).
- **Ngoài danh sách nhưng là test của component đã chạm:** `src/components/teach/teachRecordedCards.test.tsx` (+3 test cho `TeachRunResultCard`).
- `src/i18n/en/work.json` (+5), `src/i18n/vi.json` (sinh bằng `npm run i18n:extract`; `scripts/.fe-i18n-baseline.tsv` không đổi).

## Component API
- `ResultTable({ table, maxRows?, runId? })` — có `maxRows` + `runId` (chế độ chat) ⇒ cắt hiển thị `maxRows` dòng, "Còn {row_count − số dòng hiện} dòng — xem chi tiết" (`Link` `/runs/:id`), không vẽ câu "Chỉ hiện…"; `status === "too_large_for_chat"` + `runId` ⇒ câu too-large là `Link` tới `/runs/:id`.
- `resultHeader(table, i)` = `column_labels[i]` (chuỗi không rỗng) ?? `columns[i]`.
- `resultCellText(table, column, value)` = `value_labels[column][value]` khi `value` là chuỗi (khớp nguyên văn) hoặc số nguyên (so theo `String`), không khớp ⇒ `formatResultCell(value)`. Cùng luật với Cowork (agent D).
- `ChatRunResults({ results, runId })` — `results` rỗng/vắng ⇒ `null`. Bảng 1 `succeeded` + `headline_column ∈ columns` ⇒ mỗi dòng (≤ 20) "Kết luận: <ô>" **nguyên văn** (`formatResultCell`, KHÔNG áp `value_labels` — R-3) + `<dl>` các `key_columns` có trong `columns` (nhãn cột: giá trị đã áp nhãn); ngược lại ⇒ `ResultTable` thường (trạng thái skipped/failed/… dùng đúng câu của trang lượt chạy). Bảng 2 ⇒ `ResultTable maxRows=20`. Bảng 3+ ⇒ `<details>`/`<summary>` gốc "Xem thêm {count} bảng". Vùng ngoài `<section aria-label="Kết quả trong tin">`.
- `CHAT_RESULT_MAX_ROWS = 20` (mirror `chat_card_run_result.CHAT_RESULT_MAX_ROWS`).

## i18n keys thêm (vi defaultMessage / en)
- `work.runs.result-tables.too-large` — "Bảng này lớn — xem ở trang lượt chạy." / "This table is large — see it on the shift page."
- `work.runs.chat-results.more-rows` — "Còn {count} dòng — xem chi tiết" / "{count} more rows — see details"
- `work.runs.chat-results.region` — "Kết quả trong tin" / "Results in this message"
- `work.runs.chat-results.conclusion` — "Kết luận: {text}" / "Conclusion: {text}"
- `work.runs.chat-results.more-tables` — "Xem thêm {count} bảng" / "Show {count} more tables"
Nhãn cột/giá trị và tiêu đề bảng là dữ liệu (`data-i18n="user-content"`), không qua `t()`.

## Cổng thoát (đã chạy)
- `npm run check:fe` → exit 0 (lint + tokens + i18n `ids=6219 en=6219 failures=0` + tsc + tsc e2e).
- `npx vitest run src/components/runs src/components/kb src/components/teach` → 97 file, **848 test passed**.
- Đỏ khi bỏ sửa: áp `value_labels` lên dòng kết luận / bỏ trần 20 dòng ⇒ 2 test `ChatRunResults` đỏ; khôi phục ⇒ 12/12.
- `wc -l`: RunResultTables.tsx 163 · ChatRunResults.tsx 100 · IntentCards.tsx 208 · TeachRunResultCard.tsx 93 (≤ 300).
- `bash scripts/secret-scan.sh <12 file đổi>` → BLOCK=0 WARN=0 INFO=0 CLEAN; `lint-copy-jargon` 0.

## Ghi chú cho orchestrator
- Kiểu `results` của Portal là `RunSummaryResultTable[]` (định nghĩa tay ở `teachRunResultApi.ts`, như trước) — không import union tuple sinh ra.
- `<details>` dùng phần tử gốc: bàn phím (Enter/Space trên `summary`) do trình duyệt; jsdom không mô phỏng phím nên test mở bằng click.
- Agent F (user guide) cần mô tả: dòng "Kết luận", trường chính, "Xem thêm N bảng", "Còn N dòng — xem chi tiết", câu bảng quá lớn.
