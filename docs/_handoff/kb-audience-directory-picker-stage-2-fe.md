# kb-audience-directory-picker — Stage 2 FE handoff
> Issue #2737 · T-4 (R-2, R-3), T-7 FE (R-7), T-8 (R-8) · worktree `wt-2737` / `services/ui-v2` · không commit.

## Files changed (lines)
| File | Lines | Note |
|---|---|---|
| `src/lib/kbAudienceApi.ts` (new) | 48 | `kbAudienceApi.audienceOptions()` → `GET /kb/audience-options`, types `KbAudienceOption(s)`, `AUDIENCE_OPTIONS_KEY`, staleTime 5 phút, `audienceFieldError(err)` (đọc `fields.audience` ở thân hoặc trong `detail`) |
| `src/components/kb/AudienceEditor.tsx` | 107 | props không đổi; câu giải thích R-3 ở cả 2 chế độ; hint "Tất cả trong tenant"; query chỉ `enabled` khi chế độ giới hạn; lỗi ⇒ radio giới hạn disabled + ErrorNote |
| `src/components/kb/AudienceRow.tsx` (new) | 109 | một dòng: select loại + ô lọc (`type=search`) + `<select>` danh bạ; giá trị cũ ngoài danh bạ hiện dạng chữ + "không còn trong danh bạ" + nút xóa |
| `src/components/kb/DocumentMetaForm.tsx` | 190 | khối Quyền xem từ `doc.audience`; PATCH chỉ gửi `audience` khi khác ban đầu (so không theo thứ tự); 422 `fields.audience` hiện dưới khối; invalidate `["kb","warnings"]`; header comment cập nhật (4 thuộc tính) |
| `src/components/kb/WarningsList.tsx` | 104 | prop `unavailable?`; liệt kê `unmatched`; ghi chú khi danh bạ không phản hồi, không hiện "đang ổn" |
| `src/components/kb/DocNeedsAction.tsx` | 51 | 1 dòng: `unavailable={w.data?.unavailable}` |
| `src/lib/kbLifecycleTypes.ts` | | `KbWarningKind += audience_unmatched`; `KbWarningItem.unmatched?`; `unavailable?` ở `KbWarningList` + `KbWarningCounts` |
| `src/lib/kbLabels.ts`, `kbLabels.messages.ts` | | `WARNING_KIND_LABELS.audience_unmatched` |
| `src/i18n/en/kb.json`, `src/i18n/vi.json` | | xem message ids |
| tests: `AudienceEditor.test.tsx` (new), `DocumentMetaForm.test.tsx` (new), `WarningsList.test.tsx` (new), `kbLabels.test.ts` | | |

Tất cả `.tsx` ≤ 300 dòng (lớn nhất 190). `AudienceRow.tsx` là file con được phép vì giữ AudienceEditor gọn.

## UI behaviour
- Chế độ giới hạn: mỗi dòng = chọn Nhóm/Vai trò + ô lọc + danh sách chọn từ danh bạ (không còn gõ tay). Đổi loại ⇒ xóa giá trị cũ. Dòng chưa chọn giá trị ⇒ ở tab Thông tin bị chặn gửi, báo ngay dưới khối.
- Danh bạ 503/lỗi: ErrorNote "Không tải được danh bạ…", radio "Giới hạn…" disabled, ẩn nút Thêm; dòng cũ vẫn hiện (không gắn dấu "không còn…" vì chưa kiểm được) và xóa được.
- Cảnh báo `audience_unmatched`: nhãn "Quyền xem không khớp danh bạ", hint, mốc `—`, liệt kê "Nhóm «ECOM» · Vai trò «x»".

## Message ids
Thêm (16): `kb.audience-editor.{all-hint,choose,error,explain,filter,filter-ph,loading,no-match,unknown}`, `kb.document-meta-form.audience-incomplete`, `kb.labels.warn-{text,hint,since}-audience-unmatched`, `kb.warnings-list.{audience-unavailable,unmatched-group,unmatched-role}`.
Xóa (1): `kb.audience-editor.ph`. Id cũ còn dùng, chuyển sang `AudienceRow.tsx`: `kind, group, role, value, remove-aria`.

## Tests
- `AudienceEditor.test.tsx` 9: giải thích ở 2 chế độ; không tải danh bạ ở chế độ Tất cả; chọn ⇒ onChange đúng value; đổi loại; ô lọc; giá trị cũ ngoài danh bạ + xóa; 503 ⇒ disabled + lỗi + xóa được; bật chế độ giới hạn; tên truy cập.
- `DocumentMetaForm.test.tsx` 5: không đổi ⇒ không có `audience`; đổi ⇒ có `audience` + invalidate warnings; dòng trống bị chặn; 422 `fields.audience` dưới khối; lỗi khác ⇒ ErrorNote chung.
- `WarningsList.test.tsx` 4: unmatched; ghi chú unavailable; rỗng + unavailable không nói "đang ổn"; rỗng bình thường vẫn nói "đang ổn".
- `kbLabels.test.ts`: 6 → 7 loại (đổi có chủ đích, đổi tên test).
- Lệnh: `npx vitest run AudienceEditor/DocumentMetaForm/WarningsList/DocumentDetailPanel/kbLabels` ⇒ **5 files, 88 tests passed**. `npx tsc --noEmit` exit 0; `eslint src/components/kb src/lib --max-warnings=0` exit 0; `check:tokens` OK; `check:i18n` OK (ids=6756, en=6756).

## Deviation / BLOCKER cần quyết định
`DocumentUploadForm.test.tsx` > "chuyển quyền xem sang nhóm/vai trò thì gửi đúng audience" **đỏ**: test gõ tay `finance.tax_lead` vào ô "Tên nhóm / vai trò 1" và không mock danh bạ. Đây là hệ quả trực tiếp của R-2 ("không còn gõ tay"); không thể vừa giữ test nguyên văn vừa bỏ ô gõ tay. Theo chỉ thị tôi KHÔNG sửa file này. Đề xuất sửa tối thiểu (orchestrator duyệt): mock `@/lib/kbAudienceApi` (`audienceOptions` ⇒ `{groups:[{value:"finance.tax_lead",label:"finance.tax_lead"}],roles:[]}`), `await findByRole("option",{name:"finance.tax_lead"})` rồi `fireEvent.change` như cũ. Mọi test khác của file này xanh.

Khác: repo không có matcher jest-dom nên test dùng `toBeTruthy/toBeNull/toHaveProperty`. `npm run i18n:extract` làm bẩn `scripts/.fe-i18n-baseline.tsv` (chỉ đổi kết thúc dòng); đã gửi lệnh `git checkout -- scripts/.fe-i18n-baseline.tsv` nhưng chưa xác nhận được kết quả (shell nghẽn) — orchestrator chạy `git status` và hoàn nguyên file này nếu còn sửa.

Chưa xác nhận: `npm run check:e2e` (bước cuối của `check:fe`) và lần chạy toàn bộ `vitest run src/components/kb src/lib` sau khi sửa matcher. Lần chạy toàn bộ trước khi sửa matcher chỉ đỏ ở test của chính tôi (đã sửa, 88/88 xanh) và ở `DocumentUploadForm.test.tsx` (blocker ở trên).
