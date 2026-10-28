# kb-doc-faq-lifecycle v2 — Stage S9 · Agent F · T-19 done (Portal tab "Văn bản")

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-28, R-29, R-30, R-49; R-48 chip; D-24) · reads S8 handoff
> (`-stage-8-done.md`) + S7-B (contract of upload / link / duplicate-check / processing_warning).
> Worktree `tmp/wt-kb-lifecycle`, branch `feat/kb-doc-faq-lifecycle`. **Not committed. Real git index NOT touched**
> (guardrails + secret scan ran on a throwaway `GIT_INDEX_FILE`). New files are untracked → orchestrator `git add`.

## Location (rules §13.1)
Harness: Governance surface (FE) — every button = server `allowed_actions`; no rule re-derived in FE.
Canonical paths reused: typed clients `kbApi` / `kbLifecycleApi` (`duplicateCheck`, `linkUnreadableOf`, `listWarnings`) /
`kbFaqApi.listFaq` + TanStack Query; router `useSearchParams` / `useNavigate`; semantic tokens only.
Template: existing `DocumentsTab` / `DocTreeDocRow` / `DocumentDetailPanel` (structure, tests).

## Files
| File | Change |
|---|---|
| `components/kb/DocumentsTab.tsx` | rewritten: flat list, filters, chip "Cần xử lý", deep link `?doc=&doc_view=`, upload form hidden for `admin_read_only` |
| `components/kb/DocListTable.tsx` **new** | 7-column table (Văn bản · Trạng thái · Danh mục · Phạm vi áp dụng · Hiệu lực · Quyền xem · Thao tác) |
| `components/kb/DocListRow.tsx` **new** | ⚠ row (first + "(+n)"), separate "Xử lý một phần — n bảng bị giữ · m trang…" row + "Xem Bảng bị giữ", 2-line status, actions Chi tiết / Đọc nội dung để duyệt OCR / Xác nhận thay thế |
| `components/kb/DocNeedsAction.tsx` **new** | chip "Cần xử lý · n" (n = distinct documents in `GET /kb/warnings`) + list view (`WarningsList`) |
| `components/kb/DocumentDetailPanel.tsx` | rewritten: 3 sub-tabs driven by URL, actions, summary, stats, add FAQ; "Ngừng hiệu lực" + legacy retire buttons removed |
| `components/kb/DocDetailSummary.tsx` **new** | badges (status, serving, effect, audience), partial note + link, all ⚠ notes |
| `components/kb/DocDetailStats.tsx` **new** | tiles + FAQ by state with **Huỷ bởi Cấp 1 / Cấp 2** split, FAQ thêm lẻ, tỷ lệ huỷ (from the doc's FAQ rows) |
| `components/kb/DocContentReview.tsx` **new** | tab "Nội dung đã trích": OCR review box (`OcrReviewActions`) above the extracted text — the ONLY OCR approve/reject place |
| `components/kb/DocLifecycleActions.tsx` | no OCR buttons, no `compact`; `onReadOcr` ("Đọc nội dung để duyệt OCR"), `onAddFaq` (`add_faq`); labels "Sửa ngày hiệu lực" / "Tải lại file" |
| `components/kb/OcrReviewActions.tsx` | button text "Duyệt OCR"; docstring (mounted only by `DocContentReview`) |
| `components/kb/DocReplacementActions.tsx` | `confirmOnly` prop (list shows only "Xác nhận thay thế") |
| `components/kb/DocumentRetireDialog.tsx` | removal only (`POST …/remove`, reason required); `mode` / "Ngừng hiệu lực" / PATCH branch removed |
| `components/kb/DocDatesDialog.tsx` | R-28: effective date cannot be cleared (FE message; server 422 stays authoritative) |
| `components/kb/DocumentUploadForm.tsx` | required doc code + effective date + category + scope; duplicate check before upload; QMS 422 handling; no `link_only` |
| `components/kb/DocUploadDuplicates.tsx` **new** | `useDocDuplicateGate` (SHA-256 → `duplicateCheck`) + `DocDuplicateNotice` (pick as replacement / "Vẫn tải lên như văn bản mới") |
| `components/kb/DocumentSourceFields.tsx` | `link_only` checkbox removed; QMS note "đọc nội dung một lần…" |
| `components/kb/DocumentIngestOutcome.tsx` | `link_only` branch removed |
| `components/kb/DocReplacementPicker.tsx` | accepts a value set from outside (`label` prop); `onChange(id, label)` |
| `components/kb/UploadCategoryPicker.tsx` | required ("Danh mục nghiệp vụ *", "Chọn danh mục…") |
| `components/kb/DocumentFilters.tsx` | "Trạng thái" = `lifecycle_status` (no processing states / "Chỉ có liên kết") |
| `components/kb/DocTreeState.ts` | trimmed to FAQ-of-a-document loading (`useDocTreeFaqs`, used by stats) |
| `components/kb/DocTree.tsx`, `DocTreeDocRow.tsx`, `DocTreeFilters.tsx`, `DocTree.test.tsx` | **deleted** (tree replaced by the flat list; FAQ grouping is the FAQ tab, R-50). `DocTreeFaqBits.tsx` kept (FaqTab imports it) |
| `components/kb/kbIngestRefresh.ts` | also invalidates `["kb","warnings"]` (chip count) |
| `lib/kbDocumentsUi.ts` **new (my lib file)** | `docWarnings`, `partialWarningText`, `PARTIAL_NOTE`, `servingView`, `activeFaqCount`, `canReviewOcr`, `formatDay`, `effectText`, `docFaqStats`, `DOC_VIEWS`/`DocView`/`KB_DOC_VIEW_PARAM`/`parseDocView`, `kbQuarantineSearch`, `QMS_LINK_HINT`, `sha256Hex`, `uploadErrorMessage`, `missingUploadField`, `DOC_LIST_STATES` → **fold into `kbLabels.ts` / `kbDocTypes.ts`** |
| tests | rewritten `DocumentsTab.test.tsx`, `DocumentUploadForm.test.tsx`, `DocumentRetireDialog.test.tsx`; updated `DocLifecycleActions.test.tsx`, `DocLifecycleDialogs.test.tsx`, `DocReplacementPicker.test.tsx`, `kbIngestRefresh.test.ts`; **new** `DocumentDetailPanel.test.tsx`, `lib/kbDocumentsUi.test.ts` |

Deprecated exports I stopped using (orchestrator may now narrow): `KbDocumentLinkMode` `"link_only"` (form sends `mode:"auto"`),
`KbDocumentLinkResult` link_only fields; `kbLabels.processingLabel` (old "Xử lý một phần" = no approved FAQ) and `effectiveWindow`
("Không khai hiệu lực") are no longer used by tab Văn bản — `processingLabel` now has no consumer in my files.

## Requirement → evidence
| R | What | Test |
|---|---|---|
| R-49 flat list, 7 columns | `DocListTable` | `DocumentsTab.test` "đúng 7 cột…" |
| R-49 / §6 #2 ⚠ under the name, not in status | `docWarnings`, `DocListRow` | "cảnh báo ở dòng ⚠ … (+n)", "0 FAQ Đã duyệt ⇒ ⚠ đỏ", lib tests |
| R-49 / §6 #3 2-line serving | `DocStatusCell` | "“● Đang tra cứu” và “n FAQ” luôn ở 2 dòng riêng" |
| R-48 chip "Cần xử lý · n" | `DocNeedsAction` | "n = số văn bản khác nhau…" |
| R-30 / §6 #1 no OCR approve/reject on list; read button opens content tab | `DocListRow`, `DocumentsTab`, `DocContentReview` | "chỉ có “Đọc nội dung để duyệt OCR”…", `DocumentDetailPanel.test` R-30 ×2, `DocLifecycleActions.test` R-30 |
| R-49 detail 3 sub-tabs; Cấp 1 / Cấp 2 cancels, thêm lẻ, tỷ lệ huỷ | `DocumentDetailPanel`, `DocDetailStats` | `DocumentDetailPanel.test` |
| R-29 / D-24 partial = warning, tables + link to Bảng bị giữ by document | `partialWarningText`, row + summary | "Xử lý một phần … link …", "chưa có FAQ duyệt … KHÔNG có", detail test |
| R-28 required effective date + doc code (+ category, scope) | form, `missingUploadField`, `DocDatesDialog` | "v2 R-28 — trường bắt buộc" ×5, dates dialog test |
| R-49 duplicate check before upload (SHA-256, Web Crypto) | `DocUploadDuplicates` | "v2 R-49 — kiểm trùng…" ×5, `sha256Hex` known-vector test |
| R-33 / OQ-12 QMS note, `QMS_UNREADABLE`, no `link_only` | source fields + form | "v2 R-33 …" ×6 |
| Remove "Ngừng hiệu lực" / "Không khai hiệu lực" | detail, dialog, `effectText` | detail + retire tests |

## Exit gate (real output)
1. `npx tsc --noEmit -p .` → no output (clean, whole project incl. other agents' current files). `npx eslint --quiet` on all my files → exit 0.
2. `npx vitest run src/components/kb src/lib src/pages src/test` → **110 files, 1144 tests passed**, 0 red.
   My 11 test files: **127 tests passed**.
3. Every changed user-visible behaviour has a render+interaction vitest (table above).
4. `scripts/lint-guardrails.sh --staged` on a throwaway index with my 36 paths → **ALL CLEAN** (largest: `DocumentUploadForm.tsx` 227,
   `kbDocumentsUi.ts` 224, `DocumentUploadForm.test.tsx` 512). `scripts/secret-scan.sh --staged` → BLOCK=0 WARN=0 INFO=0 CLEAN.

## Autonomous decisions
1. **Category required on upload** (mockup marks it required; R-25 department fail-closed; `duplicate-check` needs `category_id`).
2. **Chip opens the warnings list** instead of filtering the table: `GET /kb/documents` cannot filter by a set of ids, so filtering the
   current page would silently miss documents on other pages. n counts distinct documents across ALL warning kinds (incl.
   `expiring_soon`, to keep R-15 coverage; the mockup's needsAction excluded "info").
3. **Duplicate check fails loud**: endpoint error ⇒ message, no upload (retry by pressing again). Duplicates never hard-block: pick as
   replacement (file path only) or tick "Vẫn tải lên như văn bản mới". A duplicate equal to the chosen replacement target is ignored.
   Changing source / file / URL / code / category discards the previous check.
4. **"Ẩn văn bản ở trạng thái cuối"** checkbox and the tree quick chips (Cần tôi duyệt, Nghi trùng, …) dropped — not in the v2 mockup /
   R-49; FAQ-level filters live in the FAQ tab (R-50).
5. **Legacy (pre-lifecycle) "Ngừng hiệu lực / Gỡ" buttons removed**; after `kb_reset` only lifecycle documents (and eval golden, which
   nobody may act on) exist. Retire dialog is removal-only.
6. Sub-tab on the URL: `?doc_view=info|source|content` (English, does not collide with S10's `?section=` for Cấu hình).
7. Upload form hidden only when `admin_read_only === true` (if `/kb/me/permissions` fails the form still shows; server enforces).
8. Stats split by cancel level comes from the document's FAQ rows (`listFaq document_id, limit 500`) — `faq_counts` has no level split;
   >500 FAQ ⇒ note "số đếm chỉ tính 500 FAQ đầu".

## Findings / contracts for other agents (not fixed — not my files)
1. **S9-J / S10 (Bảng bị giữ)**: the partial-processing link navigates to `?tab=quarantine&document_id=<id>` (`kbQuarantineSearch`).
   `QuarantineTab.tsx` currently does NOT read `document_id` from the URL (backend `GET /kb/tables?document_id=` exists since S8) — wire it,
   and keep / map the tab slug if S10 renames `quarantine`.
2. **S10 (`WarningsTab` removal)**: `WarningsList.tsx` stays (used by my chip). The documents-tab slug in `kbDocumentSearch` is still
   `documents`.
3. **S10 e2e (`e2e/helpers/kbLifecycle.ts`, `kb-lifecycle.spec.ts`)**: tree is gone — `openDocInTree` expand toggle "Mở FAQ của …",
   `tree-faq-row-*`, and the "Ẩn văn bản ở trạng thái cuối" checkbox no longer exist; `doc-row-<id>`, `#kb-eff-from`, `#kb-eff-to`,
   `#kb-category`, labels "Tệp văn bản" / "Tiêu đề" / "Mã văn bản" (now "Mã văn bản *", substring still matches) / "Văn bản thay thế",
   "Tìm văn bản", button "Tải lên", text "Đã xử lý xong — văn bản sẵn dùng." are kept. `uploadDoc` must now always fill code + effective
   date + category (it already does when `from` is passed). OCR approve is reached via "Đọc nội dung để duyệt OCR" → button "Duyệt OCR".
   New test ids: `doc-list`, `doc-status-<id>`, `doc-warning-<id>`, `doc-partial-<id>`, `doc-needs-action`, `doc-detail-stats`,
   `doc-ocr-review`, `doc-upload-duplicates`.
4. **Backend gap (P3)**: upload still validates `category_id` but does not write it at ingest (S7-B open item 2) ⇒ FE keeps the 2-step
   PATCH. Carrying `category_id` in `ingest_payload` would remove the window where a new document has no department.
5. **User guide** (`docs/guide/*`) not touched (S10 owns).

## Open questions
- OQ (mockup tiles "Xem ở tab FAQ →"): detail tiles do not deep-link to the FAQ tab filtered by document — needs a URL contract with the
  FAQ tab (S9 FAQ agent / S10). Not built (no gold-plating).
- OQ-14 still open (Cấp 1 approving OCR of a Cấp 2 upload) — FE follows `allowed_actions`, so a server change needs no FE change.
