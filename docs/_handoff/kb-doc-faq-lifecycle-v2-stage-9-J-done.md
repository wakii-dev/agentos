# kb-doc-faq-lifecycle v2 — Stage S9 · Agent J · T-23 done (Portal read tabs + Cấu hình sub-tabs)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-26, R-27, R-32, R-37, R-38, R-39, R-52; T-23) · reads S8 (`-stage-8-done.md`),
> S7-E (read scope) and S7-F (gate-log `origin` + sub-tab mapping). Worktree `tmp/wt-kb-lifecycle`. **Not committed. Real git
> index not touched** (see "Incident" below — one accidental index write, reverted immediately).

## Location (rules §13.1)
Portal (`services/ui-v2`) presentation of harness components **Governance** (department read scope, kb.config gate, D-15
admin read-only) and **Observability** (gate log, Dashboard AI). Canonical paths: typed clients `kbFeedbackApi`, `kbLifecycleApi`,
`kbFaqApi`, `kbWorklistApi`, `kbApi` + TanStack Query; router `Link`/`useSearchParams`; semantic tokens; `useCapability("kb.config")`
(via `useCanConfigure`). Template: existing tab of the same file (each was edited in place, sub-components split for the 300-LOC budget).

## Files
| File | Change | R-x |
|---|---|---|
| `src/lib/kbReadTabsUi.ts` | **new (lib addition — fold into shared kb labels after S9)** — `departmentLabel`, `NO_DEPARTMENT_LABEL`, `readScopeNote`, `excludedDepartmentsNote`, `ANSWER_SOURCE_CAPTIONS`/`answerSourceCaption`, `KB_QUARANTINE_DOC_PARAM`, `KB_QUARANTINE_TAB`, `kbQuarantineSearch(docId)`, `parseDocumentIdParam`, `GATE_LOG_TABS` + `gateLogRowLabel`, `ConfigSectionId`, `CONFIG_SECTION_LABELS`, `CONFIG_READ_ONLY_TEXT`, `ROLE_LABEL_KEYS`/`isRoleLabelKey`, `FIXED_CHAIN`, `ROLE_LABEL_MAX` | all |
| `FeedbackTab.tsx` (+ new `FeedbackFilters.tsx`, `FeedbackAnswerSource.tsx`), `FeedbackDetailDialog.tsx` | cột **Nguồn trả lời** (FAQ code → opens `FaqHistoryDialog`; "Tìm trong văn bản" + doc code → `Link ?tab=documents&doc=`; "Không có căn cứ"; FAQ chưa cấp số ⇒ `#id`), cột **Phòng ban**; same in detail dialog | R-39, R-37, R-52 |
| `QualityTab.tsx`, `QualityFilters.tsx`, `QualityMetricTiles.tsx` | "Dashboard AI" naming; **Phòng ban filter only for `kb.config`** (`showDepartment`); scope line "tất cả" / "theo phòng ban của anh chị"; `excluded_departments` note (OQ-16); separate **"Vượt cổng" tile** (`gate_overridden.ai`, "mọi nguồn" `.all`) replacing the two summary cells; FORBIDDEN_DEPARTMENT text | R-38, R-52 |
| `UnansweredTab.tsx` (+ new `UnansweredFilters.tsx`) | department line per row ("Chưa phân loại" = OQ-15); **"Đã tạo VB-…-Fnnn · trạng thái"** (opens FAQ history) / "✓ Đã xử lý"; **no create button when `/kb/me/permissions.admin_read_only`** (D-15); scope note | R-37, R-52 |
| `QuarantineTab.tsx` | reads `?document_id=` (invalid ⇒ ignored) → `kbWorklistApi.quarantine({document_id})`; "đang lọc theo văn bản … · Bỏ lọc" bar (removes the param, keeps tab); column **Văn bản** (link to doc, title, department) | R-29, R-37, R-52 |
| `GateLogTab.tsx` (+ new `GateLogConflicts.tsx`, unchanged behaviour) | 7 sub-tabs from `GATE_LOG_TABS` (Tất cả · Duyệt cấp 1 `stage_approved` · Duyệt cấp 2 `published&origin=human` · Huỷ `rejected&human` · Gỡ `retracted` · Cổng chặn `rejected&system` · Vượt cổng `overridden`); row label by sub-tab (`gateLogRowLabel`); column **Phòng ban**; server `message_vi` on error | R-52, R-37 |
| `CategoriesTab.tsx` (+ new `CategoryCreateForm.tsx`), `CategoryRowOwner.tsx` | **write UI only for `kb.config`** (others: read-only note, no form/owner edit/archive); **mã phòng ban bắt buộc** on create and on row save (FE check + server 422 `DEPARTMENT_REQUIRED` text shown); column "Mã phòng ban" (missing ⇒ "Chưa có — cần bổ sung") | R-25, R-26 |
| `ScopesTab.tsx` | form + archive only for `kb.config`; read-only note; server `message_vi` on errors; mockup note "phạm vi ≠ phòng ban sở hữu" | R-26 |
| `ApprovalStagesTab.tsx` (+ new `ApprovalStagesLabels.tsx`); **deleted** `StageSodSelect.tsx` (no other importer) | chain is fixed: no add-step form / SoD select / archive (server `CHAIN_FIXED`); info note; **label editor per department** (`role_label_author`/`role_label_lead` via `putLifecycleSetting`, `department_slug`), resolution dept → tenant → shared → default ("Nhân viên soạn"/"Trưởng bộ phận"); saved note shows `previous_value → value`; inputs disabled + no save without `kb.config`; stored stages listed read-only | R-27 |
| `LifecycleSettingSection.tsx` | sub-tab title "SLA & lịch job"; `role_label_*` keys excluded (edited in Chuỗi duyệt); `faq_review_sla_business_days` via server `keys`; 503 `SCHEDULE_UPDATE_FAILED` shows server text, no "đã lưu" | R-32 |
| `LifecycleConfigShared.tsx` | `ConfigReadOnlyNote` text = `CONFIG_READ_ONLY_TEXT` (kept "Chỉ xem" prefix — S9-I's ChatSwitchPanel test asserts it) + `data-testid="kb-config-read-only"` | R-48 |
| `LifecycleConfigTab.tsx` | **rewritten as the Cấu hình sub-tab shell**: `CONFIG_SECTIONS` (categories · scopes · approval-chain · cancel-reasons · thresholds · sla-schedule), props `section?`, `onSectionChange?`, `leading?: ConfigSectionEntry[]` (for Kill switch); no-props use still compiles in current `KbAdmin.tsx` | R-48 (shell), T-23 |
| Tests: `FeedbackTab`, `QualityTab`, `UnansweredTab`, `QuarantineTab`, `GateLogTab`, `CategoriesTab`, `ApprovalStagesTab` (rewritten), `LifecycleConfigTab` (3 sections rendered directly + shell + R-32 block), **new** `ScopesTab.test.tsx` | — | — |

`CancelReasonSection`, `ThresholdSection`, `MyPermissionsCard`, `AudienceEditor`, `Scope{Banner,MultiSelect,Options}`,
`CategorySuggest`, `Quality{BreachList,DocumentList,ReasonBars}` unchanged (already read-only by role / not in T-23).

## For S10 (wiring — not done here, `KbAdmin.tsx` not touched)
- Cấu hình tab: `<LifecycleConfigTab section={params.get("section")} onSectionChange={(id) => setParams({tab:"config", section:id})} leading={[{ id: "kill-switch", label: "⏻ Kill switch", Panel: <S9-I panel> }]} />`.
  Remove the standalone `categories`, `approval-stages`, `scopes`, `lifecycle-config` tabs; rename "Chỉ số AI" → "Dashboard AI" (slug `ai-dashboard`).
- Documents tab "Xử lý một phần" link: `kbQuarantineSearch(documentId)` (`?tab=quarantine&document_id=N`). If S10 renames the quarantine slug, update `KB_QUARANTINE_TAB`.

## Exit gate (real output)
1. `npx tsc --noEmit -p .` → **0 errors** (whole ui-v2 at the time of the run). `npx eslint --quiet` on my 21 source + 9 test files → clean.
2. `npx vitest run src/components/kb src/lib src/pages` → **107 files, 1128 tests passed**. (First run had 1 red in S9-I's `ChatSwitchPanel.test.tsx` caused by my read-only text change; fixed by keeping the "Chỉ xem" prefix — now green.)
   My 10 test files: **106 tests** (Feedback 8, Quality 11 + Filters 5, Unanswered 15, Quarantine 7, GateLog 13, Categories 17, Scopes 3, ApprovalStages 6, LifecycleConfig 21).
3. Every new behaviour has render + interaction tests (answer-source 3 kinds + FAQ dialog; admin vs Cấp filter; eval note; Vượt cổng tile;
   created-FAQ line + admin no-create; `?document_id` + Bỏ lọc; 7 sub-tabs × params; dept-required create/row/422; read-only Categories/Scopes/Chain;
   role-label PUT + previous_value + 403; SLA FAQ key, role keys hidden, 503 SCHEDULE_UPDATE_FAILED; shell order/controlled/leading).
4. `scripts/lint-guardrails.sh --staged` on a throwaway index copy (my 30 files + StageSodSelect deletion) → **ALL CLEAN** (after removing
   the word "agent" from two comments — T-20 legacy-name check). `scripts/secret-scan.sh --staged` → BLOCK=0 WARN=0 INFO=0 CLEAN. Throwaway index deleted.
   Largest file: `UnansweredTab.tsx` 184 LOC; all `.tsx` ≤ 300.

## Incident (own mistake, reverted)
While deleting `StageSodSelect.tsx` I ran `git rm --cached` against the **real** index (staged a deletion). Noticed at once and ran
`git reset -q HEAD -- services/ui-v2/src/components/kb/StageSodSelect.tsx`; the index entry is back to HEAD. Current state:
` D services/ui-v2/src/components/kb/StageSodSelect.tsx` (unstaged deletion only). No other index change.

## Findings / backend gaps (not fixed — not my files)
1. **P3 mockup vs backend wording, "Vượt cổng"**: the mockup tile says "không tính vào M1–M6", but `faq_quality_sql` only counts
   `gate_overridden` apart; overridden FAQs **are** inside M1–M6. The tile states the backend truth ("vẫn có trong các tỷ lệ"). → OQ below.
2. **P3** `KbGateLogEntry` TS type lacks `actor_role`, `stage_key`, `stage_label` that the route serves (S7-F list) — not needed by T-23; S8 type gap.
3. Gate-log row has no FAQ display code / document code (mockup shows `VB-…-Fnnn` + doc code). The route returns ids only → rows show `FAQ #id`. Backend addition if wanted.
4. FAQ deep link: no `?faq=` param exists on the FAQ tab, so the FAQ code in Đánh giá / Câu chưa trả lời opens `FaqHistoryDialog` in place
   (props `{faqId, code, onClose}` — owned by the FAQ agent; if they change the signature, my 2 call sites must follow).
5. Unanswered "Quản trị không có nút tạo" uses `/kb/me/permissions.admin_read_only` (admin who is not a department member, D-15) — an admin who
   is also a member keeps the button (server allows). The Dashboard department filter and the "mọi phòng ban" scope notes use `kb.config` as the admin signal (`_ADMIN_ONLY`).
6. Category with a legacy empty owner and **shared** status can't be fixed from the UI (shared rows are read-only; PATCH ⇒ 409). Admin re-posts the slug (override) — same as before.

## Open questions (B)
- OQ-J1: "Vượt cổng" — should overridden FAQs be **excluded** from M1–M6 (mockup) or only counted apart (current backend)? UI follows backend.
- OQ-J2: "Duyệt cấp 2" sub-tab uses `published&origin=human` (spec v2 Autonomous Decision). Gate auto-publishes (no chain) appear only under "Tất cả" as "Xuất bản".
- OQ-J3: Cấu hình read-only mode hides write forms (Categories/Scopes/Cancel reasons/Thresholds/SLA) instead of rendering disabled inputs as in the mockup; Chuỗi duyệt uses disabled inputs. Acceptable for R-48 "ô bị khoá"?

## Deprecated exports
None of my files use S8's `@deprecated` exports (grep clean for `importShorthand|mineSynonyms|groupSynonyms|link_only|HR_GO_LE` in my files).
