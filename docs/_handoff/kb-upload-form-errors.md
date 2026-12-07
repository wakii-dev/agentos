# kb-upload-form-errors — Execution Prompt
> Plan: docs/specs/kb-upload-form-errors.html (approved 2026-12-04) · Stages: 3 · Deliverables: 7 (T-1..T-7) · Issue #2735

## TASK
Biểu mẫu "Thêm văn bản" của KB báo lỗi dưới đúng ô, đúng nguyên nhân, reset sau khi tải lên được nhận; lý do `link_fetch_not_found` cho link QMS 404/410; dòng giải thích dưới ô danh mục.

## WORKING DIR
`D:\Data\Work\FPT\AgentOS\agentos\tmp\wt-2735`, branch `feat/2735-kb-upload-form-errors` (cut from `origin/ci` @ 288a4580). MR vào `ci`, "Closes #2735". Không merge.

## CONTEXT
- Hai phiên khác chạy song song: `kb-audience-directory-picker`, `kb-faq-excel-import`.
- Test FE: `cd services/ui-v2 && npm run check:fe && npm run test`. Pytest: `scripts/test-eks.sh` (PG-only).
- Server đã trả `fields` theo khoá `file | url | category_id | effective_to` (đã grep `_kb_upload.py`, `routes_kb_admin.py`, `routes_kb_doc_link.py`).

## OWNER DECISIONS
- OQ-1: chưa làm "Giữ thông tin cho văn bản tiếp theo". OQ-2: ngoài phạm vi.
- Giữ lựa chọn nguồn (Tệp / Liên kết) sau reset. Lỗi quyền xem hiện bằng `ErrorNote` dưới khối, không sửa `AudienceEditor.tsx`.

## CONSTRAINTS
Rules G4 (không drift), G4.1 (file list dưới đây), P4 (token, i18n). Không commit trong stage. Không màu Tailwind thô.

## FILES (G4.1 / G2 conflict list)
Sửa/tạo: `services/ui-v2/src/components/ui.tsx`, `ui.field.test.tsx` (mới), `src/lib/kbDocLabels.ts`, `kbDocLabels.messages.ts`, `kbDocLabels.test.ts`, (nếu vượt ngân sách) `kbUploadForm.ts`, `components/kb/DocumentUploadForm.tsx` (+ `.test.tsx`), `DocumentSourceFields.tsx`, `UploadCategoryPicker.tsx`, `ScopeMultiSelect.tsx`, `services/api/_kb_upload.py`, `services/tests/test_kb_doc_link.py`, spec này.
Chỉ thêm khoá: `src/i18n/en/kb.json`, `src/i18n/vi.json` (sinh bằng `npm run i18n:extract`), `scripts/.fe-i18n-baseline.tsv`, `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html`.
KHÔNG sửa: `AudienceEditor.tsx`, `routes_kb_admin.py`, `routes_kb_doc_link.py`, file FAQ.

## READ-BEFORE-WRITE (T-1) — kết quả
- Caller `Field`: ~70 nơi, prop `error` tùy chọn nên không ảnh hưởng. `cn` dùng `twMerge`, nên class `border-status-err` thắng `border-line-field`.
- Token lỗi: `--color-status-err` / `-bg` có trong `@theme` (`styles.css`); không có token viền lỗi riêng, dùng `border-status-err`.
- `missingUploadField` chỉ dùng ở `DocumentUploadForm.tsx` + test; `uploadErrorMessage` chỉ ở `DocumentUploadForm.tsx`.
- `http.ts::call`: HTTP lỗi ⇒ `ApiError(status, statusText, body)`; lỗi mạng/timeout là `TypeError`/`AbortError` từ `fetch`, không bọc.
- `faqErrorBody` bóc `detail` (object, hoặc `{detail: string}`); `linkUnreadableOf` đọc `QMS_UNREADABLE`.
- `validateDocDates` ở `components/kb/DocLifecycleShared.ts`, không import `kbDocLabels` (không vòng).
- Template: `ScopeMultiSelect` đã có prop `error` kiểu `<p role="alert">`; giữ nguyên dạng đó cho consistency.
- API: `fetch_link_document` (`_kb_upload.py`) hiện gộp mọi status ≥400 (trừ 401/403) vào `link_fetch_unreachable`.

## STAGES
### Stage 1 (song song, không chung file): T-2 (`ui.tsx`), T-3 (`kbDocLabels*`), T-5 (`_kb_upload.py`)
- Exit gate: `npx vitest run src/components/ui.field.test.tsx src/lib/kbDocLabels.test.ts`; pytest `test_kb_doc_link.py` trên EKS.
- Handoff: `kb-upload-form-errors-stage-1-done.md`
### Stage 2: T-4 (form + ô con), T-6 (i18n + user-guide). Reads stage 1.
- Exit gate: `npm run check:fe && npm run test`, `npm run check:i18n`.
### Stage 3: T-7 E2E dev EKS, review G8, scan G9.

## ERROR RECOVERY
Hạ tầng lỗi ⇒ khởi động lại, không mock. Công cụ tra doc không có ⇒ ghi `unverified`.

## FINAL EXIT
R/T 100% ✅ · review 0 P0–P1 · scan CLEAN · rebase `origin/ci` · MR "Closes #2735".
