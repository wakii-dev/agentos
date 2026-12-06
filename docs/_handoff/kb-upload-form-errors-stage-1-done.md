# kb-upload-form-errors — Stage 1–2 done (T-1..T-6)
> Spec: docs/specs/kb-upload-form-errors.html · Issue #2735 · Branch feat/2735-kb-upload-form-errors (from origin/ci @ 288a4580)

## Files changed
| File | Why (R/T) |
|------|-----------|
| `services/ui-v2/src/components/ui.tsx` | R-1 · `Field.error` + `fieldErrorProps(id, error)` |
| `services/ui-v2/src/components/ui.field.test.tsx` (new) | R-1 |
| `services/ui-v2/src/lib/kbUploadForm.ts` (new) | R-2, R-3 · `uploadFieldErrors`, `uploadProblem`, `SERVER_FIELD_KEYS`, `UPLOAD_FIELD_ORDER` |
| `services/ui-v2/src/lib/kbDocLabels.ts` | re-export từ `kbUploadForm.ts`; gỡ `missingUploadField`, `uploadErrorMessage` |
| `services/ui-v2/src/lib/kbDocLabels.messages.ts` | chữ mới: `need-audience` (chuyển từ form), `blank-audience`, `server-down`, `network` |
| `services/ui-v2/src/lib/kbDocLabels.test.ts` | R-2, R-3 test bảng |
| `services/ui-v2/src/components/kb/DocumentUploadForm.tsx` | R-2, R-4, R-5 · `fieldErrors`, focus ô đầu, `onSource` reset, `accepted()` reset toàn bộ + `resetKey` |
| `services/ui-v2/src/components/kb/DocumentUploadForm.test.tsx` | R-2, R-3, R-4, R-5, R-7 |
| `services/ui-v2/src/components/kb/DocumentSourceFields.tsx` | `fileError`, `urlError` |
| `services/ui-v2/src/components/kb/UploadCategoryPicker.tsx` | R-7 · dòng giải thích, câu "chưa có cấp", `error` |
| `services/ui-v2/src/components/kb/ScopeMultiSelect.tsx` | `id="kb-scopes"` (focus) + `id="kb-scopes-error"` |
| `services/api/_kb_upload.py` | R-6 · `LINK_REASON_NOT_FOUND` (404/410) |
| `services/tests/test_kb_doc_link.py` | R-6 · 404/410 ⇒ `link_fetch_not_found`, 500 giữ `unreachable` |
| `services/ui-v2/src/i18n/en/kb.json`, `src/i18n/vi.json`, `scripts/.fe-i18n-baseline.tsv` | R-8 (vi.json + baseline sinh bằng `npm run i18n:extract`) |
| `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | R-8 |
| `docs/specs/kb-upload-form-errors.html` | §Design (kết quả T-1), §Tasks, Changelog |

Không sửa: `AudienceEditor.tsx`, `routes_kb_admin.py`, `routes_kb_doc_link.py`, file FAQ (G2 với hai spec song song).

## Contract / shape
- API → FE lỗi: `{detail: {error, detail?, message_vi?, fields?}}` không đổi. Khoá `fields` ánh xạ: `file→file`, `url→url`, `category_id→category`, `effective_to→effectiveTo`; khoá lạ hiện ở `ErrorNote`.
- `QMS_UNREADABLE.reason` thêm giá trị `link_fetch_not_found`; FE chỉ đọc `message_vi` + `reason_text`.

## Tests (đo thật)
- `ui.field.test.tsx` 2/2 · `kbDocLabels.test.ts` 34/34 · `DocumentUploadForm.test.tsx` 46/46 (trước khi thêm test "thẻ đề xuất AI" — cần chạy lại: 47).
- Toàn bộ vitest: 3496/3497. Đỏ duy nhất: `src/test/checkFeScripts.test.ts:190` (spawn `node_modules/.bin/formatjs` không có shell trên Windows ⇒ `status null`); không chạm file của spec; CI Linux không bị.
- `check:fe` lần 1: lint ✅, tokens ✅, i18n ❌ (chạy trước khi thêm khoá EN). Cần chạy lại.
- `check:fe` lần 2: xanh (i18n `en=6746 failures=0`).
- pytest `test_kb_doc_link.py` trên dev EKS: **34 passed** (gồm 404/410 ⇒ `link_fetch_not_found`, 500 ⇒ `link_fetch_unreachable`). Trước đó không chạy được vì — `scripts/lib/test-eks.sh::test_eks_sync_context` xoá mọi file trong thư mục con trên Windows (`os.path.relpath` trả `\`, danh sách git dùng `/`). Chạy qua bản sao tạm có vá (`%TEMP%\k2735\be2.sh`), không sửa repo. Đã ghi nợ: #2750 (`kind::tech-debt`, P2, area::test).

## Verified versions
Không thêm thư viện. `@tanstack/react-query` theo lockfile (`useMutation().reset`) — Context7 không có trong phiên ⇒ `unverified`.

## Còn lại
T-5/T-6 xác nhận bằng lệnh · T-7 E2E dev EKS (trình duyệt, user HR mẫu) · rebase `origin/ci` · commit + MR "Closes #2735" (chờ người dùng xác nhận).
