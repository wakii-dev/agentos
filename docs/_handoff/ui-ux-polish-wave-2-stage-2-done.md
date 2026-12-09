# ui-ux-polish-wave-2 — Stage 2 done (R-A5, R-A6, R-A7)

Spec: `docs/specs/ui-ux-polish-wave-2.html`. Không commit, không push, không sửa `e2e/*`.

## File đã sửa / thêm (services/ui-v2/src)
| File | Việc | Dòng |
|---|---|---|
| `components/teach/TeachFileDrop.tsx` | viết lại: hàng chip (tên · số cột) + bảng xem trước dưới hàng chip + chip "Thêm file"; thêm `TeachFileHero` (vùng kéo lớn); export `SAMPLE_INPUT_ID` | 179 |
| `components/teach/TeachDropShell.tsx` (mới) | vỏ cột trái: onDragOver/onDragLeave/onDrop, `data-dragging`, viền đứt + nền khi kéo | 36 |
| `components/teach/TeachColumnTabs.tsx` (mới) | tablist 2 tab màn hẹp (`lg:hidden`), ←/→ | 63 |
| `components/teach/TeachChatPanel.tsx` | prop mới `samples`, `uploading`, `onFiles`; hero trong vùng log dưới câu "Ví dụ"; `TeachFileDrop` ngay trên form | 209 |
| `components/teach/TeachDraftSteps.tsx` | prop tuỳ chọn `onStepChange` (+1 effect báo bước đang hiện); không đổi cách chọn bước | 193 |
| `pages/TeachWorkflow.tsx` | cột trái bọc `TeachDropShell`; bỏ `TeachFileDrop` rời; tablist; ẩn/hiện cột bằng `hidden lg:flex` | 164 |
| `i18n/en/teach.json`, `i18n/vi.json` (sinh) | khoá mới | |

`scripts/.fe-i18n-baseline.tsv` chỉ đổi EOL ⇒ đã `git checkout`.

## Quyết định tự đưa ra
1. **Chỉ MỘT `<input id="teach-sample-files">`** nằm trong `TeachFileDrop` (luôn render, kể cả lúc chưa có chip). Nút "Chọn file từ máy" của hero gọi `document.getElementById(SAMPLE_INPUT_ID).click()`.
2. Lần đầu (`turns=0 && samples=0`): hero hiện trong vùng log, chip "Thêm file" ẩn (`showAdd=false`) để khỏi trùng. Có tin nhắn hoặc file ⇒ hero mất, chip "Thêm file" hiện.
3. Mỗi file = một `<article>` chứa nút chip. Bảng xem trước là `div role=region` nằm NGOÀI article, ngay dưới hàng chip (vì phải nằm dưới cả hàng). Hệ quả cho E2E: xem mục dưới.
4. Chip đang mở: `aria-expanded=true` + `aria-controls=teach-sample-preview`. State `openSlot` (useState, cho phép trong INV-1).
5. Nhãn tab "Bản nháp · n/4": **nâng bước đang mở lên trang bằng callback `onStepChange`** (không dời state `opened` khỏi TeachDraftSteps ⇒ allowlist `TeachDraftSteps.tsx: ["opened"]` giữ nguyên, test riêng của TeachDraftSteps không đổi). Trang giữ `draftStep` + `column` (state hiển thị tạm, trang không bị INV-1 quét).
6. Hai cột không unmount, ẩn bằng class (`hidden lg:flex`). Cột không gắn `role=tabpanel` (đã có tabpanel của TeachDraftSteps; thêm sẽ làm trùng `getByRole("tabpanel")`); tab chỉ dùng `aria-controls` trỏ tới id cột.
7. Chip "+ Thêm file" dựng bằng icon `Plus` + chữ "Thêm file" (tên truy cập: "Thêm file").
8. Câu "Ví dụ: …" giữ nguyên chữ, vẫn là `<p>`, không nút (OQ-2).
9. Bỏ `lg:max-h-56 lg:overflow-y-auto`; cột trái chỉ còn 1 vùng cuộn (log chat); bảng xem trước chỉ `overflow-x-auto scrollbar-ui`.
10. Dấu kéo thả: `dragLeave` chỉ tắt báo khi rời hẳn vỏ (relatedTarget ngoài vỏ).

## Khoá i18n mới
- `teach.file-drop.add` — "Thêm file" (EN "Add file")
- `teach.teach-workflow-page.columns-tablist` — "Chọn phần hiển thị"
- `teach.teach-workflow-page.tab-chat` — "Trò chuyện"
- `teach.teach-workflow-page.tab-draft` — "Bản nháp · {step}/{total}"
Khoá `teach.file-drop.{drop,drop-hint,choose,...}` dùng lại. Các khoá đã có không bị sắp xếp lại.

## Test
Thêm:
- `TeachFileDrop.test.tsx` (mới, 5): chip tên + số cột trong article; bấm chip mở bảng/aria-expanded, chip khác đóng chip trước, bấm lại đóng; "Thêm file" kích `#teach-sample-files` + onFiles; spinner khi busy, không `overflow-y`, có `overflow-x-auto`; `TeachDropShell` thả file ⇒ onFiles, dragging bật/tắt.
- `TeachChatPanel.test.tsx` (+4): lần đầu có hero + "Ví dụ" không phải button + đúng 1 input; có tin nhắn ⇒ hero mất, còn chip; có file ⇒ hero mất, còn chip; panel chỉ 1 `overflow-y-auto`.
- `TeachWorkflow.layout.test.tsx` (+4): cột trái (chat thật) đúng 1 `overflow-y-auto`, không `max-h-56`, hero nằm trong vùng đó; tablist 2 tab có `lg:hidden`, nhãn "Bản nháp · n/4" đổi theo bước; đổi tab đổi class hidden, không unmount, cả hai có `lg:flex`; ←/→.
Sửa test cũ:
- `TeachChatPanel.test.tsx`: helper `renderChat` + 1 chỗ `rerender` thêm 3 prop bắt buộc mới (`samples`, `uploading`, `onFiles`).
- `TeachWorkflow.layout.test.tsx`: (a) mock chat thành công tắc stub/thật (`vi.hoisted`), bỏ mock `TeachFileDrop`; (b) `getByRole("tablist")` ⇒ `getByRole("tablist", { name: "Các bước dạy việc" })` vì giờ trang có 2 tablist. Test lưới #1649 giữ nguyên (cột trái vẫn là `chat.parentElement.parentElement`).
- `teachInv1.test.ts`: allowlist `TeachFileDrop.tsx: ["openSlot"]` (thay `dragging`), thêm `TeachDropShell.tsx: ["dragging"]`.

## Kết quả lệnh (services/ui-v2)
- `npm run check:fe` → xanh (eslint, tokens, i18n en==vi 6861 ids, tsc, tsc e2e).
- `npx vitest run src/components/teach src/pages/TeachWorkflow` → 39 file, 378 test, xanh.
- `npm run i18n:extract` đã chạy (vi.json sinh lại).

## Bộ chọn E2E cần đổi ở stage 3 (`e2e/teach.spec.ts`)
- Giữ nguyên: `#teach-sample-files` (setInputFiles), `section[aria-label="File mẫu"]` (`samplePanel`), `article` lọc theo tên file, `card.getByText("N cột")` (số cột là span riêng trong chip, khớp exact).
- **Đổi:** `card.locator("summary").click()` (2 chỗ, dòng ~257 và ~299) ⇒ `card.getByRole("button").click()` (chip, `aria-expanded`).
- **Đổi:** `card.getByRole("columnheader"/"cell", …)` ⇒ `samplePanel(page).getByRole("columnheader"/"cell", …)`: bảng xem trước nằm dưới hàng chip, ngoài `article`. Vì một chip mở một lúc, phải bấm chip rồi kiểm bảng NGAY trong vòng lặp từng file (đúng thứ tự hiện tại: bấm → kiểm → file kế).
- O-5 (sau F5): vẫn đúng 2 `article`; bảng chỉ có tên cột (không dòng) + ghi chú "columnsOnly", giữ như cũ.
- Ô nhập hội thoại `#teach-message` không đổi. Hero lần đầu có nút "Chọn file từ máy" (cùng input). Chip mới "Thêm file" chỉ hiện khi đã có tin nhắn/file.
- Màn hẹp (< lg): nếu e2e chạy viewport hẹp thì cột phải bị ẩn cho tới khi bấm tab "Bản nháp · n/4"; viewport desktop không đổi.
