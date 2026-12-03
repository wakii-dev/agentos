# ui-ux-polish-wave-1 — Stage 1A done (Phần A, U-1..U-7)

Không commit, không push. Nhánh `fix/2612-ui-ux-polish-wave-1`. Các file Python đang hiện `M`/`A` trong worktree là của stage khác (Phần B), không phải của stage này.

## File đã sửa (services/ui-v2/src)
- `components/ui.tsx`: `ErrorNote` thêm `onRetry?` (nút ghost "Thử lại", id `shell.ui.retry`). `Button` chuyển hover/active sang `enabled:`, bỏ `disabled:opacity-50`, thêm `disabled:bg-none disabled:bg-line-soft disabled:text-muted disabled:border-line disabled:shadow-none`.
- `styles.css`: token `--color-line-field` (light + dark); 2 rule `.bg-gradient-ai:disabled` và `.glow-ai:disabled, .glow-ai-strong:disabled`.
- `components/TextInput.tsx`, `components/admin/adminUi.tsx` (`SelectInput`), `components/kb/LifecycleConfigShared.tsx` (`SELECT_CLS`): `border-line-field bg-card`. `SearchBox.tsx` KHÔNG sửa: ô input của nó là `TextInput`, nên tự hưởng.
- `components/sessions/useSessionsPage.ts`: trả thêm `refetch`. `pages/Sessions.tsx`: `ErrorNote ... onRetry={page.refetch}` (chỉ ở lỗi tải danh sách).
- `components/devices/WriteConfirmationsSection.tsx`: `onRetry` (`list.refetch`); rỗng ⇒ một `<p className="text-sm text-muted">`; bỏ import `EmptyState` và message `emptyHint`.
- `components/devices/CoworkDownloadCard.tsx`: mã kỹ thuật vào `<details><summary>Chi tiết kỹ thuật</summary>`; message `techDetail` thay bằng `techSummary` (`work.cowork.card.tech-summary`).
- `components/teach/TeachOwnerPicker.tsx`: `SEARCH_MIN_CANDIDATES = 6`; khung `max-h-72 overflow-y-auto scrollbar-ui`.
- `pages/Devices.tsx`: active ⇒ chỉ chip online/offline; revoked ⇒ chỉ chip trạng thái; còn lại như cũ.
- i18n: `src/i18n/vi.json` (extract), `src/i18n/en/shell.json` (+`shell.ui.retry`), `src/i18n/en/work.json` (`tech-detail`→`tech-summary`, bỏ `write.empty-hint`).

## Test mới / sửa
- Mới: `components/ui.test.tsx` (ErrorNote có/không onRetry, Button khoá, rule CSS), `components/teach/TeachOwnerPicker.test.tsx` (7 có ô tìm, 6 và 5 không, đang tìm ≤6 vẫn có, khung cuộn).
- Thêm: `styles.contrast.test.ts` (line-field ≥3:1 trên card/card-2/bg ở light+dark; line vẫn <3:1; muted/line-soft ≥4.5), `WriteConfirmationsSection.test.tsx` (rỗng = `<p>` muted, không intro/hint; lỗi tải ⇒ Thử lại gọi refetch).
- Sửa test cũ THEO SPEC:
  - `CoworkDownloadCard.test.tsx` (case "fail-loud"): cũ chốt `alert.textContent` chứa `Chi tiết kỹ thuật: <code>`; U-2 đưa mã vào `<details>` đóng, nên giờ chốt: có `<details>` không `open`, summary = "Chi tiết kỹ thuật", mã nằm trong details và không nằm ở `<p>` ngoài.
  - `Devices.test.tsx` "hiện tên máy, trạng thái…": cũ `getByText("Đang dùng")`; U-7 bỏ chip này với máy active ⇒ `queryByText("Đang dùng")` null.
  - `Devices.test.tsx` "máy đã thu hồi…": thêm khẳng định không có chip kết nối (U-7).
- Không thêm test riêng cho Sessions (chưa có file test trang này); `onRetry` được test ở `ErrorNote` và WriteConfirmations.

## Quyết định tự đưa ra
- Các class `.bg-gradient-ai`, `.glow-ai`, `.glow-ai-strong` nằm ngoài `@layer`, nên thắng utility `disabled:*` của Tailwind. Vì vậy `disabled:bg-none/shadow-none` một mình không đủ; thêm 2 rule `:disabled` trong styles.css (giữ utility theo spec). Tiền đề cũ: `hover:glow-ai-strong` trên class thường không sinh variant; giữ nguyên chỉ thêm tiền tố `enabled:`.
- WriteConfirmations: đoạn intro chỉ hiện khi có item, đang tải hoặc lỗi; rỗng chỉ còn một dòng `emptyTitle`.
- Sessions: nút Thử lại chỉ cho lỗi tải danh sách, không cho `captureError`.
- Nút Thử lại của ErrorNote là `Button variant="ghost" type="button"` đặt trong `div.mt-2` ngay dưới message.

## Token đã chọn và tỉ lệ đo được
| Theme | `--color-line-field` | card | card-2 | bg |
|---|---|---|---|---|
| light | `#7b8da6` | 3.39 | 3.04 | 3.16 |
| dark | `#5f7696` | 3.25 | 3.46 | 3.69 |
`--color-line` không đổi (so với card: light 1.28, dark 1.20). muted trên line-soft: light 4.61, dark 6.11.

## Kết quả gate (services/ui-v2)
- `npm run check:fe`: xanh (eslint 0 warning, check:tokens OK, check:i18n OK 6716 id en=vi, tsc, tsc e2e). `check:i18n` chạy lại sau extract: OK.
- `npx vitest run` toàn bộ: lần đầu 3371/3384 pass, 13 đỏ. 12 file đó đỏ do timeout 1s của `findBy*` khi máy quá tải. Chạy lại riêng từng file: 11 file xanh hoàn toàn (kể cả `WriteConfirmationsSection.test.tsx`, `Devices.test.tsx` 23/23). Còn 1 đỏ thật:
  - `src/test/checkFeScripts.test.ts` › "catalog = mảng AST theo thứ tự id đã sắp…" (`expected null to be +0`, tiến trình con bị kill). Đã chạy cùng test ở `d:\Work\agentos` (checkout `ci` gốc): đỏ giống hệt ⇒ có sẵn, không do thay đổi này (14/15 pass ở cả hai nơi).
- Tổng sau khi gộp: 3383/3384 pass, 1 đỏ có sẵn.
- `scripts/.fe-i18n-baseline.tsv` bị `i18n:extract` ghi lại chỉ khác EOL; đã `git checkout` về nguyên trạng.
- Kích thước .tsx sau sửa: ui.tsx 139, Cowork 124, WriteConfirmations 203, TeachOwnerPicker 122, Devices 289, Sessions 131 (đều ≤300, không vào baseline ratchet).
