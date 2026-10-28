# kb-doc-faq-lifecycle v2 — Stage S10 · Agent M · T-24 (user-guide part) done

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-25…R-53, D-16…D-25, T-24 / R-53 "user guide VN + EN theo 9 tab").
> Reads S9 handoffs F, G, H, I, J and S7-*. Worktree `tmp/wt-kb-lifecycle`. **Not committed; git index not touched.**

## Files
| File | Change |
|---|---|
| `docs/guide/user-guide.html` (VN) | `#kb-admin` section rewritten for v2; `#kb-chat` gets "Khi chatbot tạm dừng"; overview table row (line ~149) now lists the 9 tabs |
| `docs/guide/agentops-user-guide.html` (EN) | `#s6c-admin` rewritten as a mirror of VN; `#s6c-chat` gets a "Chatbot paused" step |

## Sections (VN id / EN id)
Intro (9 tabs + red kill-switch bar callout) · Ai làm gì `kb-admin-roles` / `s6c-admin-roles` (per-department role labels, admin = view + config only) ·
Quyền của tôi `kb-admin-permissions` (read-only, SSO/Keycloak, no permission admin screen) · Trạng thái `kb-admin-states` ·
**new** Tab Văn bản `kb-admin-documents` (7 columns, ⚠ line, Xử lý một phần = warning + link, 2-line status, row actions, chip "Cần xử lý · n") ·
**new** Tải văn bản lên `kb-admin-upload` (required code / effective date / category / scope, duplicate check, QMS read-once, no link-only) ·
**new** Trang chi tiết `kb-admin-doc-detail` (3 sub-tabs, OCR only on "Nội dung đã trích", Sửa ngày hiệu lực / Tải lại file / Gỡ văn bản / thay thế) ·
Tab FAQ `kb-admin-faq-tab` (filters, sub-tabs Cấp 1 / Cấp 2 / Tất cả FAQ, grouping, row content, display code VB-…-Fnnn) ·
Thao tác FAQ `kb-admin-faq-actions` (Duyệt / Duyệt thẳng, Sửa, Huỷ + 9 codes, Gỡ GO_LE no restore, Thêm FAQ, Vượt cổng; old buttons gone) ·
**new** Từ điển `kb-admin-dictionary` · **new** Các tab đọc `kb-admin-read-tabs` (Đánh giá Nguồn trả lời, Dashboard AI, Câu chưa trả lời được, Bảng bị giữ, Nhật ký cổng 7 sub-tabs + M1–M9 table) ·
**new** Cấu hình `kb-admin-config` (7 sub-tabs) · **new** Kill switch `kb-admin-kill-switch` · Job hằng ngày `kb-admin-daily-job` · Đường dẫn `kb-admin-links`.
EN uses the same suffixes under `s6c-admin-*`. Removed: tree view, Cảnh báo tab, Chỉ số AI name, Cấu hình vòng đời tab, "Tách người duyệt"/SoD,
Nguồn đồng bộ, Ngừng hiệu lực, link-only documents, member management. No other file links to the removed anchors (grep clean).

## Labels verified against (services/ui-v2/src)
`components/kb/`: MyPermissionsCard, DocumentsTab, DocListTable, DocListRow, DocNeedsAction, DocumentUploadForm, DocumentSourceFields,
DocUploadDuplicates, DocumentDetailPanel, DocDetailStats, DocLifecycleActions, DocDatesDialog, OcrReviewActions, DocReplacementActions,
DocumentRetireDialog, FaqFilters, FaqSubTabs, FaqGroupTable, FaqListRow, FaqRowActions, FaqRemoveDialog, FaqCancelDialog, DictionaryAddForm,
DictionaryTools, DictionaryRowActions, ApprovalStagesTab, ApprovalStagesLabels, CategoryCreateForm, LifecycleSettingSection, QualityFilters,
QualityMetricTiles, QuarantineTab, UnansweredTab, UnansweredFilters, FeedbackAnswerSource;
`lib/`: kbFaqLabels (5 FAQ / 8 doc states), kbLabels (WARNING_KIND_LABELS), kbFaqUi (sub-tab text), kbDocumentsUi (DOC_VIEWS),
kbReadTabsUi (CONFIG_SECTION_LABELS, GATE_LOG_TABS, CONFIG_READ_ONLY_TEXT), kbChatSwitchUi (CHAT_SWITCH_COPY, PAUSED_TURN_LABEL),
kbShorthandApi (DICTIONARY_IMPORT_MODES). Cancel codes: `services/runtime/migrations/kb_doc_faq_lifecycle_data.py::SEED_CANCEL_REASONS`.
Labels taken from S9 handoffs only (not re-grepped): "Vẫn tải lên như văn bản mới", "Xem Bảng bị giữ", "Bỏ lọc", "Sửa bộ", "Dùng lại", "Thêm từ",
"Xem bộ #X đang giữ từ này", "Xác nhận nhập N dòng".
Tab order taken from the S10 brief (Văn bản · FAQ · Từ điển · Đánh giá · Dashboard AI · Câu chưa trả lời được · Bảng bị giữ · Nhật ký cổng · Cấu hình);
`pages/KbAdmin.tsx` was still the old 14-tab strip when checked.

## Exit gate (real output)
1. `python3 -c "import html.parser…" docs/guide/user-guide.html docs/guide/agentops-user-guide.html` → clean. Open/close tag balance unchanged vs HEAD
   (section/div/ul/ol/table/tr/li/p/h3/h4/blockquote); no duplicate ids.
2. `grep -c "Ngừng hiệu lực\|Nguồn đồng bộ" docs/guide/user-guide.html` → **0** (whole file).
3. `bash scripts/secret-scan.sh docs/guide/user-guide.html docs/guide/agentops-user-guide.html` → BLOCK=0 WARN=0 INFO=0 CLEAN.

## Open questions / follow-ups
1. **Tab slugs:** the guide only names `tab=documents`, `doc=`, `doc_view=`. If S10 renames slugs (spec R-36 names `ai-dashboard`, `config`) or adds
   `section=` for Cấu hình sub-tabs, add them to "Đường dẫn chia sẻ" (both guides).
2. **Task brief vs build:** the brief lists "retract/restore" FAQ actions; S9-G removed those buttons (R-34) — the guide says they are gone and
   withdrawal = Gỡ (GO_LE, no restore). Confirm with B if a restore path is expected.
3. FAQ status filter "Còn hoạt động" is documented as built (Mở + Chờ duyệt + Đã duyệt, plus a separate "Mở + Chờ duyệt"); spec R-50 text says
   Mở + Chờ duyệt (S9-G OQ). Update the guide if the spec wording wins.
4. Tab order differs between spec R-48 (Từ điển after Dashboard AI) and the S10 brief (Từ điển third); guide follows the brief.
5. Screenshots: none added (text only, per brief).

## Follow-up pass (coordinator, 2026-10-28)
1. **Tab order = spec R-48** (Văn bản · FAQ · Đánh giá · Dashboard AI · Từ điển · Câu chưa trả lời được · Bảng bị giữ · Nhật ký cổng · Cấu hình)
   in the VN intro, the VN overview-table row and the EN intro. Subsection order follows it too: the read-tabs block was split into
   `kb-admin-read-tabs` / `s6c-admin-read-tabs` ("Đánh giá và Dashboard AI", keeps the department-scope note + M1–M9 table) → Từ điển →
   new `kb-admin-worklist-tabs` / `s6c-admin-worklist-tabs` (Câu chưa trả lời được · Bảng bị giữ · Nhật ký cổng). Supersedes OQ 4 above.
2. **Shareable links** rewritten from `services/ui-v2/src/pages/KbAdminTabs.ts`: `KB_TABS` slugs (documents, faq, feedback, ai-dashboard,
   dictionary, unanswered, quarantine, gate, config); `?section=` with `kill-switch` (`KILL_SWITCH_SECTION`) + `ConfigSectionId` values from
   `lib/kbQualityLabels.ts` (categories, scopes, approval-chain, cancel-reasons, thresholds, sla-schedule); `LEGACY_TAB_REDIRECTS` (quality →
   ai-dashboard; warnings, sources → documents; lifecycle-config → config; categories / scopes / approval-stages → their config section).
   `doc=` / `doc_view=` kept. Supersedes OQ 1.
3. **FAQ status filter**: "Còn hoạt động" (default) = Mở + Chờ duyệt only; "Mở + Chờ duyệt" option removed from the text; Đã duyệt / Huỷ / Đã gỡ via
   "Mọi trạng thái" or the single state (verified `components/kb/FaqFilters.tsx` options + `lib/kbFaqFilters.ts` `active` predicate). Supersedes OQ 3.
4. **Cấu hình read-only** = forms shown locked (disabled) + note `CONFIG_READ_ONLY_TEXT` (full text now quoted, from `lib/kbQualityLabels.ts`);
   verified `CategoriesTab` (`locked={!canConfigure}`), `ScopesTab` (`ConfigLock`), `ChatSwitchMessageForm` (`disabled={!canWrite}`). Kill switch:
   off/on buttons stay admin-only (`ChatSwitchPanel` renders them only when `canWrite`); state, log and locked notice form visible to others.
5. Retract/restore: unchanged (removed by R-34; Gỡ GO_LE final). OQ 2 closed.

Exit gate re-run: HTMLParser clean (tag balance 0, no duplicate ids) · `grep -c "Ngừng hiệu lực\|Nguồn đồng bộ" docs/guide/user-guide.html` → 0 ·
`secret-scan.sh` on both guides → BLOCK=0 WARN=0 INFO=0 CLEAN.
