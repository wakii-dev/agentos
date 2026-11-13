# kb-doc-faq-lifecycle v2 — Stage S9 · Agent G · T-20 done (Portal tab "FAQ")

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 · R-50, R-34, R-36 (GO_LE), R-27 (role labels), R-32 (FAQ over SLA),
> BR-19 / D-12 (row_version, 409). Reads stage-8 handoff + S7-B. Worktree `tmp/wt-kb-lifecycle`. **Not committed;
> real git index NOT touched** (new files are untracked — orchestrator `git add`).

## Location (rules §13.1)
Harness component: **Governance** surface (HITL approval queue on the Portal) — buttons still come only from the server's
`allowed_actions`; the FE derives no permissions. Canonical paths reused: `kbFaqApi.listFaq` / `approveFaq` / …,
`kbLifecycleApi.{myPermissions, listLifecycleSettings, listCancelReasons, listWarnings}` + TanStack Query, `FaqRowActions`
+ `FaqGateFlow.readWriteError` (409 STALE_VERSION / 422 GATE_BLOCKED), `FaqEditDialog`→`FaqAddDialog`, `DocTreeFaqBits.FaqStateBadge`,
`DocumentPicker`. Template: mockup `mockup-kb-quan-tri_v2.html` §7 (`SUBS`, `inC1`/`inC2`, `fMatch`, `faqBody`, `altsBlock`, `faqRow`).

## Files
| File | Change | R |
|---|---|---|
| `services/ui-v2/src/lib/kbFaqUi.ts` | **new** (my lib file) — sub-tab predicates `inLevel1`/`inLevel2`/`inSubTab` (mockup inC1/inC2), `faqStateOf`, `roleLabelsFor` (dept row → shared row → default), `cancelByText`, `subTabText`, `FaqViewFilters` + `serverFaqFilters` + `matchesViewFilters`, `overSlaIds`, `groupByDocument`, `FAQ_PAGE_LIMIT`=500, `PARAPHRASES_SHOWN`=3 | R-50, R-27, R-32 |
| `services/ui-v2/src/lib/kbFaqUi.test.ts` | **new**, 7 tests | |
| `components/kb/FaqTab.tsx` | rewritten (142 LOC): filters card, sub-tabs with counts, grouped table, "Chỉ xem" for `admin_read_only`; removed `FaqApprovalBar` (old per-stage queue), the "FAQ sửa tay chờ xem lại" banner and the raw-status vocabulary | R-50, R-34 |
| `components/kb/FaqFilters.tsx` | rewritten: search (label kept = e2e `FAQ_SEARCH_LABEL`), status (Còn hoạt động · Mở + Chờ duyệt · Mọi · 5 states R-2; no `changes_requested`/`archived`), category, source doc, origin kind, cancel-by (role labels), cancel reason code, dup-only, overridden, over-SLA. `statuses` prop kept optional/@deprecated (DOM-contract test compiles) | R-50 |
| `components/kb/FaqSubTabs.tsx` | **new** — tablist Cấp 1 / Cấp 2 / Tất cả + counts + description, labels from `role_label_*` | R-50, R-27 |
| `components/kb/FaqGroupTable.tsx` | **new** — group by source document: code, title, "● Đang tra cứu"/"Chưa tra cứu", "n FAQ", "+ Thêm FAQ vào văn bản này" (opens add form preselected), collapse/expand (`aria-expanded`) | R-50 |
| `components/kb/FaqListRow.tsx` | **new** — row: code, question (opens history), answer, "Cách hỏi cùng ý (n)" 3 + "+n câu nữa"/"Thu gọn", dup badge, **"Huỷ bởi {role label} ({Cấp n}) · CODE — note"** from `cancel_by`/`cancel_level`, "Gỡ · label · GO_LE", "Đã vượt cổng bám văn bản — reason"; columns Nguồn sinh / Trạng thái (+vN) / Cập nhật / Thao tác (quick actions) | R-50, R-36 |
| `components/kb/FaqRowActions.tsx` | removed legacy `retract`/`restore`/`acknowledge` buttons + their mutation (never rendered on any screen, even if an old server sends them) — also affects the Văn bản tree (shared component) | R-34, §6 #13 |
| `components/kb/FaqRemoveDialog.tsx` | text `HR_GO_LE` → `GO_LE` | R-36 |
| `components/kb/FaqTab.test.tsx` | rewritten, 20 tests (fixture `HR_GO_LE` → `GO_LE`) | |

No `lib/kb*` shared file edited; no backend / contracts / KbAdmin / docs/guide touched. `FaqApprovalBar.tsx` /
`FaqApprovalActions.tsx` are now **unused by FaqTab** (still compile, their 25 tests green) — orchestrator decides deletion
(old e2e `approvalQueue(...)` helpers in `kb-quality-wave-2.spec.ts` / `kb-uat.spec.ts` still reference "Hàng chờ phê duyệt" → S10).

## Lib additions for the orchestrator to fold (from `kbFaqUi.ts`)
Labels/helpers: `roleLabelsFor`, `cancelByText`, `subTabText` → `kbFaqLabels.ts`; filters/predicates/grouping → keep as a
UI module or `kbFaqApi.ts`. No new types in shared files needed.

## Autonomous decisions (record in spec §Design v2 if accepted)
1. **"Còn hoạt động"** = Mở + Chờ duyệt + Đã duyệt (mockup `fMatch` "active"), plus a separate **"Mở + Chờ duyệt"** option
   (mockup "waiting"). Spec R-50 text says "Còn hoạt động = Mở + Chờ duyệt" — the mockup (team's layout SoT) has both options
   and labels them this way; both filters exist, default = Còn hoạt động. → OQ for B/team if the spec wording should win.
2. **Default sub-tab** by the viewer's level from `GET /kb/me/permissions`: any `lead` → Cấp 2, else `author` → Cấp 1, else
   (admin) → Tất cả. Mockup always opens Cấp 1.
3. **Sub-tab role labels** use the viewer's department when they have exactly one; otherwise the shared row. Per-row
   "Huỷ bởi" uses the row's `department_slug`.
4. Legacy buttons removed outright (no tenant-without-chain branch on the FE) — acceptance §6 #13 says "any screen".
5. Over-SLA list read only when the filter is ticked (`/kb/warnings?kind=faq_over_sla`).

## Backend gaps (findings — NOT fixed)
1. **P2** `GET /kb/faq` has no params for `review_state` (R-2 states / "Còn hoạt động"), `origin_kind`, `cancel_by`,
   `cancel_reason_code`, overridden, over-SLA, sub-tab (Cấp 1/Cấp 2) or `display_code` search. These filters + sub-tab counts
   run client-side on one page of `limit=500` (server max). A tenant with > 500 FAQ matching the server-side filters would get
   incomplete counts. Fix: add these params (or a `queue=c1|c2` param mirroring `inC1/inC2`) in `faq_store.list_faq` before LIMIT.
2. **P3** search `q` does not match `paraphrases` ("Tìm theo … cách hỏi" in the mockup) nor `display_code`; FE matches
   `VB-…` codes client-side only.
3. **P3** no "can add FAQ to this document" flag on FAQ rows; the group "+ Thêm FAQ" button shows for non-terminal docs and the
   add dialog/server (`add_faq`, 409 `DOCUMENT_NOT_ELIGIBLE`) remain the gate.
4. `FaqAddDialog` hint still uses the default role names ("Nhân viên soạn" / "Trưởng bộ phận") instead of per-department
   labels (R-27 "every place") — needs the picked document's department; left for T-23/S10 (P3).

## Notes for S10 (e2e)
- testids kept: `faq-table`, `faq-search`, `faq-row-{id}`, `faq-status-{id}`, `faq-history-{id}`, `faq-action-*`; new:
  `faq-sub-{c1|c2|all}`, `faq-sub-count-*`, `faq-group-doc-{id}`, `faq-paraphrases-{id}`, `faq-cancel-{id}`, `faq-filters`.
- Default filter "Còn hoạt động" hides Huỷ / Đã gỡ rows; default sub-tab depends on the user's level (Cấp 2 user lands on
  Cấp 2 — Đã duyệt rows only in "Tất cả"). E2E that look up a published/cancelled FAQ must click `faq-sub-all` and/or set status.
- `e2e/helpers/kbDom.ts::FAQ_NON_BUTTON_ACTIONS` should add `retract`, `restore`, `acknowledge` (never buttons now).
- `e2e/kb-lifecycle.spec.ts:280-290` `HR_GO_LE` → `GO_LE`.

## Exit gate (real output)
1. `npx tsc --noEmit -p .` → 4 errors, **none in my files** (`DictionaryImportDialog.test.tsx`, `DictionaryTab.tsx` ×2,
   `DocumentsTab.tsx`, `kbReadTabsUi.ts` — other S9 agents' WIP). `npx eslint --quiet src/components/kb/Faq* src/lib/kbFaqUi*.ts` → clean.
2. `npx vitest run src/components/kb/Faq* src/lib/kbFaqUi.test.ts src/test/kbE2eDomContract.test.tsx` → **12 files, 103 tests
   passed** (FaqTab 20, kbFaqUi 7). Full `src/components/kb src/lib src/pages src/test` → 106 files, 1025 passed / 40 failed;
   all 40 reds are in files not mine and being edited by other S9 agents (CategoriesTab 4, DictionaryTab 12, DictionaryTab.wave4 6,
   DocLifecycleActions 6, DocumentsTab 2, QualityTab 2, QuarantineTab 4, UnansweredTab 1).
3. Each new behaviour has a render+interaction vitest: sub-tab counts/switching/role labels/default, grouping+collapse+add-to-doc,
   admin read-only, paraphrases 3/+n/collapse, cancel_by/level/GO_LE display, status options + filtering, overridden / origin /
   cancel-by / reason / over-SLA / code-vs-keyword search, no legacy buttons, "Duyệt thẳng" + row_version, 409 STALE_VERSION
   message + refetch, 422 verbatim, no "chờ xem lại" banner, R-5 section label.
4. `lint-guardrails.sh --staged` on a throwaway index with my 10 files → **ALL CLEAN**; `secret-scan.sh --staged` → BLOCK=0 WARN=0
   INFO=0 CLEAN. Sizes: FaqTab 142, FaqFilters 169, FaqListRow 125, FaqGroupTable 84, FaqSubTabs 40, kbFaqUi.ts 225, FaqTab.test 363.
