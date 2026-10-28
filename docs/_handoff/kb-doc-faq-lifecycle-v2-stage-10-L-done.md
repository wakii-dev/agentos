# kb-doc-faq-lifecycle v2 — Stage S10 · Agent L · T-24 (code part) done

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 — R-48 (9-tab shell, order), R-36 (slugs `ai-dashboard`, `config`),
> R-41 (kill-switch banner on every tab), R-53 (e2e helper). Reads S9 F/G/H/I/J + S9b-K handoffs and the coordinator's
> two corrections (R-48 order wins; FAQ "Còn hoạt động" = Mở + Chờ duyệt; Cấu hình renders locked forms for non-`kb.config`).
> Worktree `tmp/wt-kb-lifecycle`. **Not committed. Real git index not touched** (guardrails + scan on a throwaway
> `GIT_INDEX_FILE`; deletions done with plain `rm`). `docs/guide/*` not touched (other agent).

## Location (rules §13.1)
Harness: Portal presentation of **Governance** (HITL kill switch, config gate, 2-level chain queues) + **Observability**
(Dashboard AI, gate log). Canonical paths: router `useSearchParams` only (no `window.location`), data via existing typed
clients (`kbWorklistApi`, `kbChatSwitchApi` inside the S9 components), semantic tokens only, tab list as DATA.
Template: the previous `KbAdmin.tsx` (tab strip, badge-by-`counts[t.id]`, `?tab=`) — same a11y ids `kb-tab-<id>` / `kb-panel-<id>`.

## Tab / slug table (`src/pages/KbAdminTabs.ts::KB_TABS`, R-48 order)

| # | Label | `?tab=` | Panel | Worklist badge key (`_kb_worklist_db._TAB_SIGNALS`) |
|---|---|---|---|---|
| 1 | Văn bản | `documents` | `DocumentsTab` | `documents` |
| 2 | FAQ | `faq` | `FaqTab` | `faq` |
| 3 | Đánh giá | `feedback` | `FeedbackTab` | `feedback` |
| 4 | Dashboard AI | `ai-dashboard` (was `quality`) | `QualityTab` | — |
| 5 | Từ điển | `dictionary` | `DictionaryTab` | — |
| 6 | Câu chưa trả lời được | `unanswered` | `UnansweredTab` | `unanswered` |
| 7 | Bảng bị giữ | `quarantine` | `QuarantineTab` (reads `?document_id=`) | `quarantine` |
| 8 | Nhật ký cổng | `gate` | `GateLogTab` | — |
| 9 | Cấu hình | `config` (new) | `LifecycleConfigTab` with `section`/`onSectionChange` ↔ `?section=`, `leading=[Kill switch → ChatSwitchPanel]` | — |

Cấu hình sub-tabs (`?tab=config&section=<id>`): `kill-switch` (default) · `categories` · `scopes` · `approval-chain` ·
`cancel-reasons` · `thresholds` · `sla-schedule`. Capability: the whole page stays on `kb.admin` (nav `lib/nav.ts`
unchanged, no per-tab capability exists); write gating inside Cấu hình is each panel's own `kb.config` check.

**Old slugs → redirect in-app** (`LEGACY_TAB_REDIRECTS`, URL replaced with `replace: true`, other params kept, the target
tab is selected on the first render — no flash):

| Old `?tab=` | New |
|---|---|
| `quality` | `ai-dashboard` |
| `warnings` | `documents` (warnings = chip "Cần xử lý · n") |
| `sources` | `documents` (no sync-source screen any more, §6 #13) |
| `lifecycle-config` | `config` |
| `categories` | `config&section=categories` |
| `scopes` | `config&section=scopes` |
| `approval-stages` | `config&section=approval-chain` |

Unknown slug ⇒ `documents` (unchanged behaviour). Kill-switch banner (`ChatSwitchBanner`) sits above the tab strip,
`enabled={capability.allowed}`; its button ⇒ `?tab=config&section=kill-switch`. Documents → Bảng bị giữ link
(`kbQuarantineSearch` → `?tab=quarantine&document_id=N`) needed no change: slug `quarantine` kept, `KB_QUARANTINE_TAB` still matches.

## Files

| File | Change |
|---|---|
| `services/ui-v2/src/pages/KbAdmin.tsx` | rewritten: 9 tabs, `ConfigTab` (section ↔ URL, Kill switch leading), banner, legacy redirect effect (162 LOC) |
| `services/ui-v2/src/pages/KbAdminTabs.ts` | **new** — `KB_TABS`, `KbTabId`, `KB_SECTION_PARAM`, `KILL_SWITCH_SECTION`, `LEGACY_TAB_REDIRECTS`, `legacyTabTarget` |
| `services/ui-v2/src/pages/KbAdmin.test.tsx` | rewritten — 18 tests: tab order + ids, unknown slug, tab switch drops params, 7 legacy redirects (`it.each`) + param kept, Cấu hình sub-tab order/default/`?section=` read+write, banner hidden when on / shown + opens Kill switch when off / not queried without `kb.admin`, Dashboard AI → Văn bản, Văn bản → Bảng bị giữ `?document_id=` |
| `services/ui-v2/src/test/kbE2eDomContract.test.tsx` | mocks updated (removed tabs dropped; banner/panel stubbed); new pins: `KB_CONFIG_SECTION_ID` = Kill switch label + `CONFIG_SECTION_LABELS`; `FAQ_OPEN_LABEL` = `faqLifecycleLabel("open")` |
| `services/ui-v2/e2e/helpers/kbDom.ts` | `KB_ADMIN_TAB_ID` = 9 tabs / new slugs; **new** `KB_CONFIG_SECTION_ID`, `kbAdminConfigPath`, `FAQ_OPEN_LABEL`; `FAQ_NON_BUTTON_ACTIONS` += `retract`, `restore`, `acknowledge` |
| `services/ui-v2/e2e/helpers/kb.ts` | `openAdminTab` also opens a Cấu hình sub-tab by label (`#kb-tab-config` → `#kb-config-tab-<id>`); **new** `businessDay` (moved here, re-exported by `kbLifecycle.ts`), `KB_CATEGORY`, `fillUploadRequired` (R-28 effective date + category), `categoryIdBySlug`; re-export `FAQ_OPEN_LABEL` |
| `services/ui-v2/e2e/helpers/kbLifecycle.ts` | tree helpers replaced: `openDocInTree` ⇒ `openDocRow` (flat list row), **new** `openDocDetail(page,id,view)` (detail `?doc=&doc_view=`, returns `doc-lifecycle-actions-<id>`), **new** `openDocFaqs` (FAQ tab: "Văn bản nguồn" filter + "Mọi trạng thái" + sub-tab "Tất cả", returns `faq-group-doc-<id>`); `faqRow` → `faq-row-<id>`; `uploadDoc` always fills effective date via `fillUploadRequired` |
| e2e specs | see next section |

**Deleted** (plain `rm`; tracked files, unmodified before deletion). Evidence = `grep -rn "\b<Name>\b" src e2e` after the shell change:

| File | LOC | Grep evidence before delete |
|---|---|---|
| `components/kb/WarningsTab.tsx` + `.test.tsx` | 106 + 85 | only `src/test/kbE2eDomContract.test.tsx` (a `vi.mock` line, removed). `WarningsList.tsx` KEPT (used by `DocNeedsAction`) |
| `components/kb/SourcesTab.tsx` + `.test.tsx` | 237 + 234 | only the same `vi.mock` line |
| `components/kb/SourceCreateForm.tsx` | 223 | only `SourcesTab.tsx` |
| `components/kb/SyncRunReport.tsx` | 93 | only `SourcesTab.tsx` |
| `components/kb/FaqApprovalBar.tsx` + `.test.tsx` | 276 + 433 | only `FaqApprovalActions.tsx` + a doc comment in `FaqTab.tsx` (S9-G: unused) |
| `components/kb/FaqApprovalActions.tsx` | 117 | only `FaqApprovalBar.tsx` |
| `lib/kbSourceApi.ts`, `lib/kbSourceTypes.ts` | 99 + 141 | only the deleted Sources components (+ a doc comment in `kbFeedbackApi.ts`); no test file |

`DocTree*` were already deleted by S9-F; `DocumentSourcePreview.tsx` kept (used by `DocumentDetailPanel`).

## e2e changes per spec (type-checked by `npm run check:e2e`; to be RUN on kind in S11)

- **`kb-lifecycle.spec.ts`** — every `openDocInTree` replaced: FAQ actions via `openDocFaqs` + `faqRow`; document actions
  (Thêm FAQ vào văn bản / Tải lại tệp / Sửa ngày hiệu lực / Gỡ văn bản) via `openDocDetail`; status via `doc-status-<id>`
  ("● Đang tra cứu" + "1 FAQ" two lines, "Chờ hiệu lực", "Hết hiệu lực", "Bị thay thế"); replacement warning via
  `doc-warning-<id>`; "Ẩn văn bản ở trạng thái cuối" step removed; OCR: list has no approve button → "Đọc nội dung để duyệt
  OCR" → `doc-ocr-review` → "Duyệt văn bản OCR"; reject via `openDocDetail(…, "content")`; UC10 uses chip
  `doc-needs-action` ("Cần xử lý · n") instead of the Cảnh báo tab; admin config check → sub-tab "Mã lý do huỷ" (heading);
  "Chỉ số AI" → "Dashboard AI".
- **`kb-uat.spec.ts`** — 3-step chain → **2-level chain**: 10.2 upload with required fields, FAQ `review_state=open`, visible in
  Cấp 1 sub-tab; 10.3 + sub-tab "Tất cả"; 10.4 Chuỗi duyệt = fixed 2-level note, no "Tách người duyệt" column, read-only note;
  10.5 operator edits + approves ⇒ `pending`; 10.6 lead (default Cấp 2 sub-tab) approves ⇒ `approved`/`published` + doc
  serving; **old 10.7 (GĐ/PGĐ release) removed** (merged into 10.6); 10.8 unchanged; 10.9 remove from detail with
  mandatory reason ⇒ `lifecycle_status=removed`; 10.10 QMS: no "Chỉ lưu liên kết" option, "đọc nội dung một lần" note
  (no submit — fake URL would be 422 `QMS_UNREADABLE`); 10.12/13 OCR in the content tab ⇒ `effective` / `ocr_rejected`.
  `approvalQueue` / `documentRow` helpers removed.
- **`kb-quality-wave-2.spec.ts`** — chain W2-A1..A6 → 2 levels (A4/A5 merged: A2 asserts "not published" after Cấp 1, A3 Cấp 2
  ⇒ published); uploads fill required fields; W2-D1 (link_only) → unreadable link ⇒ 422 `QMS_UNREADABLE`, nothing stored;
  W2-D2 link body gains `doc_code`/`effective_from`/`category_id`, expects `status=processing`; W2-D4 "Nhập 2 dòng" →
  "Xác nhận nhập 2 dòng", "Đã nhập tệp: ghi 2 dòng.".
- **`kb-admin-wave-4.spec.ts`** — W4-F1 fills required fields + opens "Mọi trạng thái" + "Tất cả"; W4-D3 builds a 3-term set via
  `POST /kb/shorthand/synonym-sets`, filter `synonym` ("Bộ đồng nghĩa"), expects "3 từ ngang nhau" (no "n cách gọi"); W4-C1/C2
  (category write) now run as `admin.platform` (only `kb.config` holder, `_ADMIN_ONLY`); **new W4-C0**: Cấp 2 sees Danh mục
  read-only note + disabled inputs/button (locked form, per coordinator); W4-C3 (upload-form AI suggest) stays on lead.
- **`kb.spec.ts`** (grep hit: upload + FAQ + gate log) — upload fills required fields; doc status "Hiệu lực"; FAQ row via
  `faq-row-*` + sub-tab "Tất cả", group carries the document title, state badge `FAQ_OPEN_LABEL` ("Mở"), origin "AI sinh";
  after edit asserts "not Đã duyệt" (the old "sửa tay" + "Chờ duyệt" no longer hold for an AI row); gate log sub-tab
  "Duyệt cấp 2" instead of "Xuất bản".

## Exit gate (real output, 2026-10-28)

1. `cd services/ui-v2 && npx tsc --noEmit -p .` → no output (exit 0). `npm run check:fe` → **exit 0** (eslint `--max-warnings=0`
   clean · `check:tokens` "violations=0 … OK" · `check:ts` clean · `check:e2e` clean).
2. `npx vitest run src` → **187 files / 1746 tests passed**, exit 0 (KbAdmin.test 18, kbE2eDomContract 13).
3. `grep -rn "Nguồn đồng bộ\|DocTree\b\|HR_GO_LE\|FaqApprovalBar" src e2e` → 6 hits, all comments/doc-strings:
   `FaqTab.tsx:8` (history note: "FaqApprovalBar — tab con thay"), `kbFaqLabels.ts:120` (migration note for `HR_GO_LE`),
   `KbAdmin.test.tsx:104`, `KbAdminTabs.ts:45,47`, `e2e/helpers/kbDom.ts:21` (explain the removal). No code reference.
4. `scripts/lint-guardrails.sh --staged` on a throwaway index with the 12 touched files + 11 deletions → **ALL CLEAN**, exit 0.
   `scripts/secret-scan.sh --staged` same index → BLOCK=0 WARN=0 INFO=0 CLEAN. Largest: `kb-lifecycle.spec.ts` 503 (test
   budget 800), `e2e/helpers/kb.ts` 489, `KbAdmin.tsx` 162.

## Findings (not fixed — outside my files)

1. **P3 stale copy (user-visible)**: `QualityBreachList.tsx:52` says "thêm ở tab “Cấu hình vòng đời”" and
   `ThresholdSection.tsx:70` says "ở tab Chỉ số AI" — should read "Cấu hình → Ngưỡng cảnh báo AI" / "Dashboard AI".
   (ThresholdSection is owned by the read-only-lock agent; QualityBreachList by nobody this stage.)
2. **P3** doc comments still naming old tabs: `DocReplacementBanner.tsx:5`, `LifecycleConfigShared.tsx:2`, `QualityTab.test.tsx:101`.
3. **S11 risk — lane cleanup paths**: `kbUat.archiveLaneDocs` and W2-Z cleanup still `PATCH /kb/documents/{id} {status:"archived"}`
   (pre-lifecycle path); `kb-lifecycle` uses `POST /kb/documents/{id}/remove {reason,row_version}`. Not verified whether the
   PATCH path still archives lifecycle documents — check on kind in S11 and switch to `/remove` if it does not.
4. **S11 assumptions to confirm on kind** (could not be verified without the stack): `finance.lead` may upload into category
   `finance-accounting` and `hr.*` into `human-resources` (same slugs `kb-lifecycle` already uses); link route returns
   `status:"processing"` for a fetchable URL; v2 dictionary import still reports the line-4 row as an error for the W2/W4 CSV;
   a Cấp 2 edit of an AI FAQ in Mở does not move it to Đã duyệt (kb.spec asserts only "not Đã duyệt").
5. `FAQ_PENDING_LABEL` is now unused by specs (kept: still pinned in the contract test; harmless).

## Open questions

- OQ-L1: UAT pack row 10.7 (GĐ/PGĐ release, 3rd step) has no counterpart in the 2-level chain — the guide owner should drop/merge it
  in `docs/guides/kb-uat-pack.html` (not touched here).
- OQ-L2: `?tab=sources` redirects to Văn bản (no sync screen exists). Acceptable, or should it land on a "removed" notice?
