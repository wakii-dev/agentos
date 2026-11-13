# kb-doc-faq-lifecycle — Stage S4b, agent I2 done (T-9 part: document lifecycle actions + Cảnh báo tab)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` R-1, R-11, R-12, R-13, R-15, R-22, D-9, BR-07 · 2026-10-27 ·
> no commit, spec not edited. Reads: stage-4a, 3-D, 3-F handoffs; mockup `tmp/kb-faq-workflow/`.

## Exit gate (run)
| Gate | Result |
|---|---|
| `npx vitest run` on my 9 test files (DocLifecycle*, DocReplacementPicker, DocumentRetireDialog, DocumentUploadForm, DocumentsTable, WarningsTab, lib/kbLabels) | **9 files / 109 tests passed** |
| `npx vitest run src/components/kb src/lib` | 66 files passed, **4 files / 10 tests red — all I1's in-flight FAQ files** (`FaqTab`, `FaqApprovalBar`, `FaqEditDialog`, `UnansweredTab`: `FaqRequestChangesDialog.tsx` deleted, `FaqRowActions` props changed). None imports a file of mine. |
| `npm run check:fe` | lint (`--max-warnings=0`) **clean**, tokens **OK (0 violations)**, `check:e2e` clean; `check:ts` red ONLY in `FaqTab.tsx` + `src/test/kbE2eDomContract.test.tsx` (I1's, same cause). `tsc` filtered to my files: 0 errors. |
| `.tsx` ≤ 300 LOC | largest: `DocumentUploadForm.tsx` 283; `kbLabels.ts` 463 (≤ 500) |

## Files
| File | Change |
|---|---|
| `components/kb/DocLifecycleActions.tsx` (NEW, 98) | **`DocumentLifecycleActions`** — the one mountable component |
| `components/kb/DocLifecycleShared.ts` (NEW) | `validateDocDates` (BR-07), `todayLocal`, `docWriteError` (stale/USE_LIFECYCLE_ROUTE/message_vi), `useDocLifecycleRefresh`, `kbDocumentSearch` + `KB_TAB_PARAM`/`KB_DOC_PARAM`, `isCutoverDeferred`, `DOC_TEXTAREA_CLS`, `REASON_MAX` |
| `components/kb/DocDatesDialog.tsx` (NEW) | UC11 sửa ngày — sends only changed dates + `row_version`; "Văn bản sẽ rời tra cứu" warning |
| `components/kb/DocReuploadDialog.tsx` (NEW) | UC6 two-step: preview `message_vi` → file → confirm → poll `getJob` |
| `components/kb/DocReplacementActions.tsx` (NEW) | UC8 confirm (3 outcomes told before, real `outcome` after) / reject (reason required) |
| `components/kb/DocReplacementBanner.tsx` (NEW) | deferred-cutover banner |
| `components/kb/DocDuplicateWarnings.tsx` (NEW) | R-22 layer 1 warnings + "dùng thay thế" hint + "Mở văn bản trùng" (router) |
| `components/kb/DocLifecycleOcrDialogs.tsx` (NEW) | UC3 "Sửa chữ OCR" (PATCH ocr-text) + UC4 "Từ chối OCR" confirm (optional note) |
| `components/kb/DocReplacementPicker.tsx` (NEW) | upload "Văn bản thay thế": search, only Chờ hiệu lực/Hiệu lực selectable, others shown disabled with state |
| `components/kb/WarningsTab.tsx` (stub filled) · `WarningsList.tsx` (NEW) | R-15 tab |
| `components/kb/OcrReviewActions.tsx` | optional `lifecycle` prop (row_version, expiry block, edit text, reject dialog); without it = old behaviour (DocumentsTable tests unchanged/green) |
| `components/kb/DocumentRetireDialog.tsx` | managed doc (`lifecycle_status != null`) ⇒ `removeDocument` with required reason + row_version; `expire` mode on a managed doc explains "dùng Sửa ngày" (no action); optional `onChanged`; legacy path unchanged |
| `components/kb/DocumentUploadForm.tsx` | BR-07 via `validateDocDates`; `DocReplacementPicker` instead of `DocumentPicker`; 409/422 show `message_vi` (REPLACE_TARGET_* / REPLACEMENT_IN_PROGRESS / VALIDATION_ERROR) |
| `lib/kbLabels.ts` | `docLifecycleLabel`, `WARNING_KIND_LABELS`/`warningKindLabel`, `REPLACEMENT_OUTCOME_LABELS` |
| tests | NEW `DocLifecycleActions.test.tsx` (12), `DocLifecycleDialogs.test.tsx` (8), `DocLifecycleShared.test.ts` (9), `DocReplacementPicker.test.tsx` (1), `WarningsTab.test.tsx` (5); extended `DocumentRetireDialog.test.tsx` (+2), `DocumentUploadForm.test.tsx` (date test rewritten to BR-07 + 3 new), `kbLabels.test.ts` (+3) |

## Mount contract — for I1 / orchestrator
```tsx
import { DocumentLifecycleActions } from "@/components/kb/DocLifecycleActions";
<DocumentLifecycleActions
  doc={row}            // KbLifecycleDocumentDetail — list row or GET /kb/documents/{id}
  onChanged={refetch}  // optional; called after each successful write AND on 409 STALE_VERSION
  compact              // optional; true = buttons only (tree row); default also shows
/>                     //   deferred-cutover banner + duplicate_warnings (detail only)
```
- Renders nothing when `lifecycle_status` is null (pre-lifecycle) or terminal. It already invalidates `["kb","documents"|"faq"|"warnings"|"gate-log"]`.
- Needs `row_version`, `lifecycle_status`, `serving`, `supersedes_id`, `replace_confirmed`, `effective_from/to`, `display_code` on the row (all in `DOC_COLS`, list + detail). `duplicate_warnings` only on detail → mount the non-compact form in the detail view.
- **Where to mount:** I1's tree row (`DocTreeDocRow`, `compact`) and the detail panel (`DocumentDetailPanel.tsx` — not in my list): for a managed doc the detail panel's "Ngừng hiệu lực"/"Gỡ văn bản" buttons should be replaced by `<DocumentLifecycleActions doc={doc} />` (its expire button now only explains). `DocumentsTable.tsx` (not mine) still mounts `OcrReviewActions` without `lifecycle` ⇒ a managed OCR doc there gets 422 (no row_version) — pass `lifecycle={{rowVersion, effectiveTo, onChanged}}` or mount `DocumentLifecycleActions`.

## Deep link (Cảnh báo → Văn bản)
`navigate({ search: "?tab=documents&doc=<id>" })` (same pathname `/kb-admin`; `kbDocumentSearch(id)` in `DocLifecycleShared.ts`). **Readers to add (not my files):** `pages/KbAdmin.tsx` must read `?tab=` (today `useState("documents")`), and the Văn bản tab (I1, `DocumentsTab`/`DocTree`) must read `?doc=` to open/scroll to that document. Until then the link changes the URL only.

## UX choices vs prototype
1. Buttons hidden when not applicable by **state columns only** (null/terminal, `ocr_review`, unconfirmed replacement); role/level is NOT re-derived — server answers `LEAD_ONLY`/`FORBIDDEN_LEVEL`/`DOCUMENT_SERVING` and the `message_vi` shows in the dialog (mockup Q1 default = hide; we cannot hide by role without the API saying so).
2. Re-upload hidden in `ocr_review` (use "Sửa chữ OCR"); serving doc: button visible, preview returns 409 `DOCUMENT_SERVING` before any file is chosen.
3. OCR reject: confirm dialog, note optional (mockup Q6). OCR approve disabled + reason when `effective_to ≤ today` (BR-07; server also 409 `EXPIRY_PASSED`).
4. Warnings: department filter server-side, kind = chips over the loaded list using server `counts`; department options derived from the unfiltered list (no department list API for `kb.read`). Rows link to the document; no write buttons in the warning row (items carry no `row_version`).
5. "Sắp hết hiệu lực" kept inside the Cảnh báo tab (mockup Q9 default).

## Missing API / gaps (for orchestrator)
1. **Document rows have no `allowed_actions`** (FAQ rows do) — UI can't hide buttons per role/level; relies on server error codes. Proposed: add `allowed_actions` to `DOC_COLS` projection (same `faq_actions`-style resolver).
2. **No raw OCR text endpoint**: "Sửa chữ OCR" pre-fills from `/content` sections = post-redaction chunk text; saving it would write redacted placeholders into `content`. The dialog warns; proposed: return `kb_document.content` (kb.admin, OCR-review only) or a `GET …/ocr-text`.
3. **No way to mark an already-uploaded document as replacement** (`supersedes_id` only at upload) — duplicate warning can only advise "gỡ rồi tải lại với ô Văn bản thay thế".
4. `warningCounts()` not used by this tab (counts come with the list); available for a tab badge — `KbAdmin` badge comes from `/kb/worklist/counts`, which has no `warnings` key yet (backend registry row).
5. Deferred-cutover banner is inferred from columns (`replace_confirmed && !serving && open`); an "independent" outcome whose new doc is not serving for another reason would also show it — a `cutover_pending` flag on the row would remove the inference.

## User guide paragraph (to fold into docs/guide — not edited here)
**VN —** *Vòng đời văn bản.* Ở mỗi văn bản theo vòng đời có các nút: **Sửa ngày** (ngày hết hiệu lực phải sau hôm nay và sau ngày hiệu lực; dời ngày hiệu lực sang tương lai thì văn bản rời tra cứu), **Tải lại tệp** (xem trước "Sẽ gỡ N FAQ, trong đó M FAQ thêm thủ công" rồi mới chọn tệp), **Gỡ văn bản** (bắt buộc lý do; FAQ đang phục vụ bị rút). Văn bản scan chờ duyệt OCR có **Duyệt**, **Sửa chữ OCR**, **Từ chối OCR** (trạng thái cuối). Khi tải lên có thể chọn **Văn bản thay thế** (chỉ văn bản Chờ hiệu lực/Hiệu lực); Cấp 2 **Xác nhận thay thế** (cutover ngay, hoãn, hoặc thành văn bản độc lập) hoặc **Từ chối thay thế** (bắt buộc lý do). Tab **Cảnh báo** liệt kê văn bản 0 FAQ khi đang tra cứu, thiếu FAQ, cutover hoãn quá hạn, OCR quá hạn duyệt, sắp hết hiệu lực — lọc theo phòng ban, bấm **Mở văn bản** để xử lý.

**EN —** *Document lifecycle.* A lifecycle-managed document offers **Edit dates** (expiry must be after today and after the effective date; moving the effective date into the future takes the document out of answering), **Re-upload file** (preview "N FAQ will be removed, M of them manual" before choosing the file) and **Remove** (reason required; serving FAQ are withdrawn). A scanned document awaiting OCR review has **Approve**, **Edit OCR text** and **Reject OCR** (final). On upload you may pick a **Replaced document** (only Pending/Effective ones); a level-2 lead then **Confirms** (cut over now, deferred, or independent) or **Rejects** it (reason required). The **Warnings** tab lists serving documents with 0 FAQ, documents missing FAQ, overdue deferred cutovers, OCR reviews past SLA and documents expiring soon — filter by department and use **Open document** to act.
