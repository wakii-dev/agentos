# kb-doc-faq-lifecycle v2 — Stage S9 · Agent H · T-21 done (Portal tab "Từ điển")

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-51 + R-42…R-47, D-19) · ADR-0098 · business doc §10.5 ·
> mockup `renderDict` · reads S8 handoff + S7-D handoff. Worktree `tmp/wt-kb-lifecycle`. **Not committed.** Real git
> index NOT touched (new files are untracked; 4 tracked files deleted in the worktree only).

## Location (rules §13.1)
Harness: **Governance** (the UI follows the level matrix: `my_level` from the backend, HITL queue for AI / mined
proposals) + **Validation** (the 409/422 rule errors from `kb_shorthand_store` are shown with their real reason).
Canonical paths used: data only through `kbShorthandApi` (typed client → `lib/http.ts`) + TanStack Query; errors through
`faqErrorBody` / `faqErrorMessage` / `ERROR_CODE_MESSAGES`; dialogs through `components/sessions/Modal` (focus trap);
semantic tokens only. Template: the previous `DictionaryTab` split + `ChatSwitchPanel.test.tsx` (ApiError fixtures).

## Files
| File | Change |
|---|---|
| `components/kb/DictionaryTab.tsx` | rewritten — orchestrator: filters, 2 queries (`listShorthand` rows + `listSynonymSets`), `my_level`, 403 page, `DictionaryShowSetContext` provider (136 LOC) |
| `components/kb/DictionaryAddForm.tsx` | **new** — type radio Viết tắt / Bộ đồng nghĩa; Cấp 1 "Đề xuất mục từ điển" + note + "Gửi đề xuất", Cấp 2/QT "+ Thêm vào từ điển"; no `status` sent (backend decides by level) |
| `components/kb/SynonymTermRows.tsx` | **new** — 2–10 rows, "Thêm từ" (off at 10), "Xoá từ n" (off at 2), "Còn n chỗ" |
| `components/kb/DictionaryToolbar.tsx` | rewritten — search (any term), type filter (Cả hai / Viết tắt / Bộ đồng nghĩa), status tabs Tất cả / Đang dùng / Đề xuất / Đã bỏ |
| `components/kb/DictionaryTools.tsx` | **new** — lead/admin only: "Khi trùng nghĩa đang dùng" (`mode` keep/overwrite + hint), "Nhập hàng loạt từ tệp", "Gợi ý đồng nghĩa từ kho" (`suggestSynonymSets`), "Tìm từ mới…" (`mineShorthand`); after a scan the list filters to the matching Đề xuất queue |
| `components/kb/DictionaryImportDialog.tsx` | rewritten on `importDictionary(file, dryRun, mode)` — preview Dòng · Nội dung · Kết quả (new/overwrite/skip/error) · Lý do (reason label, current meaning, merged terms + set, code); "Xác nhận nhập N dòng" |
| `components/kb/DictionaryTable.tsx` | **new** (replaces `DictionaryFlatTable` + `SynonymGroupList`) — one table: Loại · Nội dung · Nguồn · Trạng thái · Thao tác; "Dùng chung" badge; pending "Đề xuất thêm vào bộ #X"; focused-set highlight + scroll |
| `components/kb/DictionaryRowActions.tsx` | **new** (replaces `ShorthandRowActions`) — abbreviation: Duyệt / Bỏ / Điền·Sửa nghĩa / Dùng lại (PATCH); set: Duyệt / Bỏ / Sửa bộ / Dùng lại (`transitionSynonymSet` + `row_version`), "Duyệt thêm" + "Bỏ “x”" per pending member (PATCH member id); shared ⇒ "Dùng chung — chỉ đọc"; Cấp 1 ⇒ "—" |
| `components/kb/DictionaryEditDialogs.tsx` | **new** — abbreviation meaning (PATCH `expansion`); set edit (PUT `terms` + `row_version`, pending members kept) |
| `components/kb/DictionaryErrorNote.tsx` | **new** — rule error with the backend reason; `SYNONYM_TERM_TAKEN` ⇒ button "Xem bộ #X đang giữ từ này" (filters to that set + highlights it) |
| `components/kb/DictionaryTestKit.tsx` | **new** — fixtures + render helper for the tab tests |
| `components/kb/DictionaryTab.test.tsx`, `DictionaryTab.wave4.test.tsx`, `DictionaryImportDialog.test.tsx` | rewritten for v2 |
| `lib/kbDictionaryUi.ts` (+ `.test.ts`) | **new lib file (fold into `kbShorthandApi.ts` later)**: `SYNONYM_SET_MIN/MAX`, `DICTIONARY_TYPES`, `dictionaryTypeLabel`, `DICTIONARY_STATUS_FILTERS`, `DICTIONARY_MODE_HINT`, `normalizeTerms`, `setLiveTerms`, `setPendingMembers`, `setMatchesStatus`, `DictionarySetMeta` + `setMetaByGroup`, `dictionarySourceLabel`, `DictionaryRuleError` + `dictionaryRuleErrorOf`, `DictionaryShowSet` + `DictionaryShowSetContext`, `mineNote`, `suggestNote` |
| deleted | `SynonymGroupList.tsx`, `DictionaryFlatTable.tsx`, `ShorthandForm.tsx`, `ShorthandRowActions.tsx` (no other importer — grep) |

**Deprecated exports:** no file in `src/` or `e2e/` uses `importShorthand`, `mineSynonyms`, `groupSynonyms`,
`KbSynonymGroup`, `SHORTHAND_IMPORT_CONFLICTS`, `DEFAULT_IMPORT_CONFLICT`, `shorthandImportActionLabel`,
`KbShorthandImportResult`, `KbSynonymMineResult`, `SHORTHAND_KINDS` any more (grep empty outside `lib/kbShorthand*`)
⇒ orchestrator may delete them; `KbShorthandListResponse.my_level`, `KbShorthand.group_id/row_version` can be narrowed.

## Requirements
| R | How | Test |
|---|---|---|
| R-51 type choice + set form 2–10 rows | `DictionaryAddForm` + `SynonymTermRows` | `DictionaryTab.test` "bộ: 2–10 dòng…" |
| R-51 search any term · type + status filters | `DictionaryToolbar`; `q` to both lists; Đề xuất includes live sets with pending terms | wave4 "ô tìm", "lọc loại", "lọc Đề xuất…" |
| R-42 shared read-only | "Dùng chung" badge, no actions; 409 `SHARED_ENTRY_READONLY` shown | "viết tắt → nghĩa…dùng chung", "mục dùng chung ⇒ 409" |
| R-42 1-1 abbreviation | 409 `TERM_EXISTS` shown | "viết tắt: POST không kèm status…" |
| R-43 set size / one set per term | client guard + 422 `SYNONYM_SET_SIZE`; 409 `SYNONYM_TERM_TAKEN` + set link | "bộ: 2–10…", "bộ trùng từ ⇒ 409…" |
| R-44 import keep/overwrite + preview 4 actions | `DictionaryTools` + `DictionaryImportDialog` | `DictionaryImportDialog.test` (4), wave4 "chọn Ghi đè…" |
| R-45 AI suggestions as proposals / "thêm vào bộ X" | `suggestNote`, pending row + Duyệt thêm / Bỏ | wave4 "Gợi ý từ kho…" (2), "lọc Đề xuất…" |
| R-46 fill meaning before approve | "Điền nghĩa" dialog; 422 `EXPANSION_REQUIRED` shown | "viết tắt chưa có nghĩa…", "Điền nghĩa ⇒ PATCH" |
| R-47 level gating | `my_level` → form label / tools / actions; 403 `DICTIONARY_FORBIDDEN` page | "Cấp 1…", "Cấp 2 / Quản trị…", "không có cấp ⇒ 403" |

## Exit gate (real output)
1. `npx tsc --noEmit -p .` → **0 errors** (whole project, at the last run). `npx eslint --quiet` on my 16 files → clean.
2. `npx vitest run src/components/kb/Dictionary src/lib/kbDictionaryUi` → **4 files, 28 tests passed**.
   `npx vitest run src/components/kb src/lib src/pages` → 104 files, **61 failed / 996 passed**; every red is in another
   S9 agent's in-flight files (ApprovalStagesTab 6, ChatSwitchPanel 1, DocumentUploadForm 21, DocumentsTab 5,
   LifecycleConfigTab 16, QualityTab 2, QuarantineTab 4, UnansweredTab 1) — **none in Dictionary*/Synonym*/kbDictionaryUi**.
3. Every user-visible behaviour above has a render + interaction vitest.
4. `lint-guardrails.sh --staged` on a throwaway copy of the worktree index holding my 16 files + the 4 deletions:
   **ALL CLEAN**; `secret-scan.sh --staged` same index: **BLOCK=0 WARN=0 INFO=0 CLEAN**. Largest `.tsx` 168 LOC.

## Findings / backend gaps (not fixed — not my files)
1. **P3** PATCH `/kb/shorthand/{id}` cannot change `term` (mockup's abbreviation edit allows editing the word). UI edits
   the meaning only; changing the word = Bỏ + thêm mới. → OQ below.
2. **P3** `GET /kb/shorthand/synonym-sets?status=proposed` does not return LIVE sets that carry pending additions
   (AI "added_to"). UI loads sets without a status filter and filters client-side (`setMatchesStatus`); fine up to
   `LIST_LIMIT`=200 sets. A server `has_pending` filter would remove this.
3. **P3** `KbSynonymSet` has no `source` / `created_by` / `note`; the "Nguồn" column of a set is taken from the member
   rows returned by `GET /kb/shorthand` (same `q`). A set whose members are past the 200-row list limit shows "—".
4. Row-level `row_version` is not sent on PATCH (S8 finding #3 — backend does not check it on PATCH).

## Follow-ups for S10 / S11 (not my files)
- `e2e/kb-quality-wave-2.spec.ts` (Từ điển block ~L429–500) and `e2e/kb-admin-wave-4.spec.ts` (~L140–260) target the
  pre-v2 UI: confirm button is now **"Xác nhận nhập N dòng"** (was "Nhập N dòng"), applied text **"Đã nhập tệp: ghi N
  dòng."**, summary "n thêm mới · n ghi đè/gộp · n bỏ qua · n lỗi.", type option **"Bộ đồng nghĩa"** (was "Đồng nghĩa"),
  no "n cách gọi" groups (sets show "n từ ngang nhau"), mode select values `keep`/`overwrite` (was `upsert`). Kept
  stable: "Tìm trong từ điển", "Xoá ô tìm", "Không tìm thấy mục nào", "Lọc theo loại", "Khi trùng nghĩa đang dùng",
  "Nhập hàng loạt từ tệp", "Tệp danh sách", "Xem trước", "Huỷ", "Gợi ý đồng nghĩa từ kho", aria "Duyệt / Bỏ mục từ điển …".
- `docs/guide/user-guide.html` + EN guide: tab Từ điển section needs the v2 text (T-24 owns the guides).

## Open questions
- OQ-H1: should "Sửa" on an abbreviation also change the word (backend PATCH has no `term`)? Today: meaning only.
- OQ-H2: mode labels come from S8 `DICTIONARY_IMPORT_MODES` ("Giữ mục đang có" / "Ghi đè bằng tệp"); the mockup says
  "Giữ nghĩa đang dùng" / "Ghi đè bằng nghĩa mới". Orchestrator may align the shared labels when folding.

## Autonomous decisions
1. Abbreviations come from `listShorthand` (status filtered client-side so set "Nguồn" stays complete); synonym rows in
   that list are used only as source metadata — sets come from `listSynonymSets` only.
2. Client guard for set size (same message as `SYNONYM_SET_SIZE`) before calling the server; all other rules are left
   to the server (single validation path) and shown verbatim.
3. Approving an abbreviation with an empty meaning is NOT blocked client-side: the server's 422 `EXPANSION_REQUIRED` is
   the message shown (R-46 "Lỗi 409 / 422 hiện đúng lý do").
4. Set edit starts from all non-rejected members (incl. pending) so a PUT never silently drops an AI proposal.
