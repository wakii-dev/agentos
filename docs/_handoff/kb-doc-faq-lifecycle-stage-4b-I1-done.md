# kb-doc-faq-lifecycle — Stage S4b / agent I1 done (T-9 part: Văn bản & FAQ core)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` (not edited) · 2026-10-27 · no commit.
> Reads: stage-4a, 2-B, 3-H handoffs; prototype `tmp/kb-faq-workflow/mockup-kb-doc-faq.html` + notes.

## Exit gate (run)
| Gate | Result |
|---|---|
| `npm run check:fe` (lint `--max-warnings=0` + tokens + tsc + e2e tsc) | **exit 0** |
| `npx vitest run src/components/kb src/lib src/test` | 79 files · **741 passed, 1 failed** |
| `npx vitest run` (whole ui-v2) | 184 files · **1607 passed, 1 failed** |
| The 1 red | `src/test/kbE2eDomContract.test.tsx › every admin tab label maps…` — expects 11 tabs, `KbAdmin.tsx` renders 14 (S4a added Cảnh báo / Chỉ số AI / Cấu hình vòng đời; `e2e/helpers/kbDom.ts::KB_ADMIN_TAB_ID` not updated). Not caused by I1 (KbAdmin + kbDom outside my list) → owner: orchestrator / S5. |

## Files
| File | Change |
|---|---|
| `components/kb/DocumentsTab.tsx` (167) | Tab = tree: upload form + server filters (`DocumentFilters`) + `DocTreeFilters` + Mở hết/Thu gọn + "Thêm FAQ" + `DocTree`; opens `DocumentDetailPanel` (doc actions = I2), `FaqEditDialog` (add/edit), `FaqHistoryDialog`. No longer renders `DocumentsTable` (now orphan except its own test — I2/orchestrator decide). |
| NEW `DocTree.tsx` (121) · `DocTreeDocRow.tsx` (115) · `DocTreeFaqBits.tsx` · `DocTreeFilters.tsx` (99) · `DocTreeState.ts` (195) | Tree, doc row, shared FAQ display bits (state badge, flags, cancel/removal info), lifecycle filters + quick chips, data hooks (`useDocTreeFaqs`, `useFaqStateOf`) + client filter predicates. |
| `FaqTab.tsx` (168) | Kept as the flat review list (approval bar + filters + table) — same `FaqRowActions` / `DocTreeFaqBits` / dialogs as the tree; history button on the question; no request-changes / delete. |
| `FaqRowActions.tsx` (113) | Buttons strictly from `allowed_actions`: approve ("Duyệt" / "Duyệt thẳng" when state=Mở ∧ `override_gate` / "Duyệt & phát hành" at a final queue stage), edit, cancel, remove, legacy retract/restore/acknowledge (no-chain tenants). `override_gate` is not a button. Delete + request_changes removed. Every write sends `row_version`. |
| `FaqApprovalActions.tsx` (117) | `QuestionActions` = `FaqRowActions` (row.allowed_actions, not `stage.can_act`); `DocumentRelease` sends `row_versions` read from the queue cache the reviewer saw (fallback: re-read the document's queue); 409 handled. `onRequestChanges` kept `@deprecated` in the type only (FaqApprovalBar still passes it). |
| `FaqEditDialog.tsx` (201) | Edit only: "bản N → N+1" + effect copy, `row_version`, 409 (message + refetch, typed text kept), 422 gate panel + "Vượt cổng & lưu" when `allowedActions` has `override_gate`. `faqId=null` delegates to `FaqAddDialog` (UnansweredTab keeps working). |
| `FaqRequestChangesDialog.tsx` | **Deleted** (send-back retired, R-3). |
| NEW `FaqAddDialog.tsx` (170) | UC13: eligible docs only (`status=ready` ∧ lifecycle ∈ {null, pending_effective, effective}, search box), prefilled from a doc row; result state + `warnings[]` (non-blocking "Nghi trùng"); 422 gate → override only if the caller holds the final stage of that doc's category chain (`approvalChain(slug).stages.some(is_final && can_act)`). |
| NEW `FaqCancelDialog.tsx` · `FaqRemoveDialog.tsx` | R-7 (codes from `kbLifecycleApi.listCancelReasons`, active only, `ocr_only` only for `source_kind=OCR`, `requires_note` ⇒ note ≤500 required) · R-8 (reason required). |
| NEW `FaqGateFlow.ts` · `FaqGatePanel.tsx` · `FaqGateDialog.tsx` | One write-error reader (`readWriteError`: 409 → `staleVersionText`, 422 → `gate`), `refreshFaqViews`, `useFaqApprove`; shared mismatch/override panel; approve-blocked dialog. |
| NEW `FaqHistoryDialog.tsx` · `FaqCompareView.tsx` | Detail + trace facts (origin kind, model/prompt, source kind, first decision, cancel level/stage/code/note/revision/edited-before, removal, gate override) + versions; cancelled FAQ ⇒ word-diff compare original (oldest revision) ↔ cancelled revision. |
| `lib/kbFaqLabels.ts` (290) | `rejected` → "Huỷ", `retracted` → "Đã gỡ"; NEW `FaqLifecycleState` + labels/tones, doc lifecycle labels/tones (8 states), `faqCancelLevelLabel`, `faqDisplayCode`, `staleVersionText`. |
| tests | NEW `DocTree.test` (6), `FaqGateDialog.test` (5), `FaqCancelDialog.test` (3), `FaqRemoveDialog.test` (2), `FaqHistoryDialog.test` (4), `FaqAddDialog.test` (2). Updated with intent kept: `FaqTab.test` (17), `FaqEditDialog.test` (14, +5 lifecycle), `FaqApprovalBar.test` (25; reject → cancel), `DocumentsTab.test` (7), `UnansweredTab.test` (add-form path), `test/kbE2eDomContract.test` (dropped `onRequestChanges` prop). Net new: **+33 tests**. |

## UX choices vs prototype (simplest option where the notes left it open)
1. Locked buttons are **hidden**, not greyed (notes Q1; Portal convention; server set only).
2. Override: approve → separate dialog; edit / add → inline in the form (notes Q7: kept both, as mockup).
3. "Cần tôi duyệt" = FAQ rows whose `allowed_actions` contains `approve`, counted over the loaded page (notes Q5: FAQ only; OCR / replacement belong to I2's warnings).
4. Document actions (OCR, dates, reupload, replacement, remove) are NOT in a tree row menu — the row's "Chi tiết" opens `DocumentDetailPanel` (I2's surface). Only "Thêm FAQ" sits on the row.
5. Chips "Trong danh sách cảnh báo" and "Cutover đang hoãn" not added (warnings = I2; no cutover field on list rows). Department filter not added (no department on document rows; server already scopes).
6. Default "Ẩn văn bản ở trạng thái cuối" = on (prototype default).
7. Cancel dialog shows "Huỷ ở Cấp 1 (đang Mở) / Cấp 2 (đang Chờ duyệt)"; level of the canceller is shown in history (server computes it).
8. FAQ tab kept as a flat review list (approval queue lives there) — one row/actions/dialog stack shared with the tree.

## Missing / thin API (not fixed — outside my files; for orchestrator)
- **`GET /kb/faq` list projection lacks** `display_seq`, `gate_override`, `cancel_by_level`, `cancel_note`, `removal_note`, document `display_code`. Effect: tree FAQ code falls back to `#id` until `display_seq` is on list rows (detail has it); "Đã vượt cổng" chip/flag and the cancel note only show when present. Suggest extending `faq_actions._CONTEXT_SQL` (one place).
- **No FAQ lifecycle state on rows**: Mở vs Chờ duyệt is derived client-side from `approval_stage_id` vs the first stage of `GET /kb/approval/chain?category=` (+ `listApprovalStages(true)` for alias ids). A server `lifecycle_state` would remove that derivation.
- **`GET /kb/documents` has no lifecycle filters** (lifecycle_status, serving, department) and no per-state FAQ counts ⇒ tree counts = one `listFaq({document_id, limit:500})` per visible doc (25/page), and lifecycle filters apply to the current page (the screen says so; >500 FAQ ⇒ "đếm chưa đủ").
- **No per-FAQ audit endpoint** (`/kb/gate-log` can't filter by subject) ⇒ history shows versions + trace columns, not the journal lines.
- `e2e/kb-admin-wave-4.spec.ts` compares DOM buttons to `allowed_actions` 1:1 — must now exclude `override_gate` (not a button) and `request_changes` (retired). S5.
- `lib/kbFaqApi.ts`: `deleteFaq` now has no caller; legacy optional `rowVersion` params can become required (4a decision 1).
No new `lib/kbFaqUiApi.ts` was needed.

## User guide (for S5)
**VN.** Tab **Văn bản** hiển thị cây *Văn bản → FAQ*. Mỗi dòng văn bản cho biết mã VB, trạng thái vòng đời (Chờ duyệt OCR, Chờ hiệu lực, Hiệu lực, Đã gỡ, Hết hiệu lực, Bị thay thế…), có đang tra cứu không và bao nhiêu FAQ đang phục vụ (đỏ khi 0), ngày hiệu lực và số FAQ theo trạng thái. Bấm mũi tên để mở danh sách FAQ: mỗi FAQ có mã `VB-…-Fnnn`, trạng thái (Mở, Chờ duyệt, Đã duyệt, Huỷ, Đã gỡ), nguồn sinh, cờ nghi trùng / đã vượt cổng, và chỉ những nút anh chị được phép: **Duyệt** (Nhân viên soạn → Chờ duyệt; Trưởng bộ phận → Đã duyệt, "Duyệt thẳng" khi FAQ đang Mở), **Sửa** (lưu thành phiên bản mới), **Huỷ** (chọn mã lý do; KHAC phải ghi chú) và **Gỡ** (FAQ Đã duyệt, bắt buộc lý do). Nếu cổng bám văn bản chặn, màn hiện chỗ lệch; Trưởng bộ phận có thể "Vượt cổng" kèm lý do. Nếu người khác vừa xử lý cùng FAQ, màn báo "Đã được … xử lý lúc …" và tải lại. Bấm vào câu hỏi để xem chi tiết, các phiên bản và (với FAQ Huỷ) so sánh bản gốc với bản bị huỷ. Bộ lọc nhanh "Cần tôi duyệt" gom các FAQ đang chờ anh chị. Nút **Thêm FAQ** chỉ cho chọn văn bản Chờ hiệu lực / Hiệu lực đã xử lý xong; nghi trùng chỉ cảnh báo, không chặn.

**EN.** The **Documents** tab shows a *Document → FAQ* tree. Each document row shows its VB code, lifecycle state, whether it is serving and how many FAQs are served (red at 0), effective dates and FAQ counts per state. Expand a row to see its FAQs: code `VB-…-Fnnn`, state (Open, Pending, Approved, Cancelled, Removed), origin, duplicate / gate-override flags, and only the buttons you are allowed to use: **Approve** (Level 1 → Pending; Level 2 → Approved, "Approve directly" from Open), **Edit** (saves a new version), **Cancel** (reason code required; KHAC needs a note) and **Remove** (Approved FAQs, reason required). When the source-grounding gate blocks, the screen shows the mismatch; a Level-2 lead may "Override" with a reason. If someone else just acted on the FAQ, the screen says who and when and reloads. Click a question for details, versions and, for cancelled FAQs, a side-by-side original-vs-cancelled comparison. The "Needs my approval" chip collects FAQs waiting for you. **Add FAQ** only offers documents that are Pending-effective / Effective and fully processed; possible duplicates warn but never block.
