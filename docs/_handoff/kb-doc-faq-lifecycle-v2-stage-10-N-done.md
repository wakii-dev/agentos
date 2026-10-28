# kb-doc-faq-lifecycle v2 — Stage S10 · Agent N · FE conformance fixes (R-50 FAQ status filter, R-48 Cấu hình read-only)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 **R-50**, **R-48** (approved spec wins over the team mockup where S9-G / S9-J
> followed the mockup). Reads `-stage-9-G-done.md`, `-stage-9-J-done.md` (OQ-J3 answered here: disabled inputs, not hidden forms),
> `-stage-9b-K-done.md`. Worktree `tmp/wt-kb-lifecycle`. **Not committed. Real git index not touched** (lint/secret scan on a
> throwaway index copy, deleted after). Not edited: `pages/KbAdmin*`, `e2e/**`, `docs/guide/*`, backend, contracts, `ChatSwitchPanel`.

## Location (rules §13.1)
Portal `services/ui-v2`, presentation of harness **Governance** (kb.config write gate, R-26/R-48) and the FAQ worklist filter (R-50).
Canonical paths kept: `useCanConfigure()` (= `useCapability("kb.config")`), typed clients + TanStack Query, `ConfigReadOnlyNote`.
Generic tier: one new shared wrapper `ConfigLock` in `LifecycleConfigShared.tsx` (a `<fieldset disabled>`, the HTML-native way to
lock every descendant input/select/button) used by every Cấu hình form — no per-field `disabled` lists to keep in sync.

## FIX 1 — R-50 "Còn hoạt động" = Mở + Chờ duyệt
| Before (S9-G) | After |
|---|---|
| "Còn hoạt động" = Mở + Chờ duyệt + **Đã duyệt**; extra option "Mở + Chờ duyệt" (`waiting`) | "Còn hoạt động" (`active`, still the default) = **Mở + Chờ duyệt** only; `waiting` option and type member removed |
| Options: Còn hoạt động · Mở + Chờ duyệt · Mọi trạng thái · 5 states | Options: Còn hoạt động · Mọi trạng thái · Mở · Chờ duyệt · Đã duyệt · Huỷ · Đã gỡ |

Sub-tab counts (R-50): Cấp 1 / Cấp 2 rows are by definition Mở / Chờ duyệt, so their counts are unchanged by the filter. "Tất cả"
counts the filtered set, so with the default filter it no longer includes Đã duyệt rows; "Mọi trạng thái" brings them back. Test pins
both (c1=1, c2=3, all=5 default → all=6 under "Mọi trạng thái", c1/c2 unchanged).

Files: `src/lib/kbFaqFilters.ts` (type + `stateMatches`), `src/lib/kbFaqFilters.test.ts` (+2 tests), `src/components/kb/FaqFilters.tsx`
(option removed, docstring), `src/components/kb/FaqTab.test.tsx` (options list, filter semantics, count test; default fixture row is now
`review_state: "pending"` so it passes the default filter). `FaqTab.tsx` needed no change.

## FIX 2 — R-48 Cấu hình: read-only roles see locked forms + "Chỉ xem" note
| Sub-tab | Before (S9-J) for roles without `kb.config` | After |
|---|---|---|
| Danh mục | note; create form hidden; owner form hidden (text only); archive → "Chỉ xem" text | note; create form, per-row owner form (Đầu mối + Mã phòng ban + "Lưu đầu mối"), "Lưu trữ" button all **rendered + disabled**; shared rows keep "Dùng chung — chỉ đọc." |
| Phạm vi | note; form hidden; archive → "Chỉ đọc" | note; "Thêm phạm vi" form **disabled**; "Lưu trữ / Dùng lại" **disabled** on own rows; shared rows keep "Chỉ đọc" |
| Chuỗi duyệt | note; label inputs disabled; "Lưu nhãn" hidden | note; label inputs disabled; "Lưu nhãn" **rendered + disabled**. "Phòng ban" select stays usable (view selector only, writes nothing) |
| Mã lý do huỷ | note; no "Thêm mã lý do", row buttons → "Chỉ xem" | note; "Thêm mã lý do" form shown **locked**; row "Sửa / Lưu trữ / Tạo bản riêng" **disabled** |
| Ngưỡng cảnh báo AI | note; no "Thêm ngưỡng", row buttons → "Chỉ xem" | note; "Thêm ngưỡng" form shown **locked**; row "Sửa / Lưu trữ / Tạo bản riêng" **disabled** |
| SLA & lịch job | note instead of the form | note + the "Lưu thiết lập" form **locked** (select, value, phòng ban, button) |
| Kill switch | — | unchanged (ChatSwitchPanel not edited) |

No submit path: every submit/click handler returns early when locked (`if (locked) return` / `if (!canConfigure) return` /
`open()` no-op), on top of the native `disabled`. Verified red-when-reverted: removing the guards in `CategoryCreateForm` and
`ScopesTab` makes the new tests fail (2 failed) — tests fire `change` + `submit` with valid data and assert no API call.

Files: `LifecycleConfigShared.tsx` (+`ConfigLock`), `CategoriesTab.tsx`, `CategoryCreateForm.tsx` (`locked` prop), `CategoryRowOwner.tsx`
(`locked` on `CategoryOwnerForm` + `CategoryRowActions`), `ScopesTab.tsx`, `ApprovalStagesLabels.tsx`, `CancelReasonForm.tsx` (`locked`
prop), `CancelReasonSection.tsx`, `ThresholdForm.tsx` (`locked` prop; the old internal `locked` for edit-mode key fields renamed
`keyLocked`, behaviour unchanged), `ThresholdSection.tsx`, `LifecycleSettingSection.tsx`. Not changed: `ApprovalStagesTab.tsx`,
`LifecycleConfigTab.tsx` (shell), `LifecycleRecipientsField.tsx` (locked by the surrounding fieldset).

Tests (one per sub-tab, read-only role: inputs present + `:disabled`, note shown, mutation never called):
`CategoriesTab.test.tsx` (rewritten R-26 test), `ScopesTab.test.tsx` (rewritten), `ApprovalStagesTab.test.tsx` (rewritten),
`LifecycleConfigTab.test.tsx` (old combined test → 3 tests: Mã lý do huỷ, Ngưỡng, SLA & lịch job).

## Exit gate (real output, 2026-10-28)
1. `npx tsc --noEmit -p .` → exit 0. `npm run check:fe` → exit 0.
2. `npx vitest run src/components/kb src/lib` → **78 files, 842 tests passed** (incl. ChatSwitchPanel, unchanged and green).
3. `npx eslint --quiet` on the 19 changed files → clean.
4. `scripts/lint-guardrails.sh --staged` (throwaway index, 19 files) → **ALL CLEAN**; `scripts/secret-scan.sh --staged` → BLOCK=0 WARN=0 INFO=0.
   Largest `.tsx` source touched: `ScopesTab.tsx` 177 LOC.

## Notes / open points
- Default FAQ filter now hides Đã duyệt rows; users pick "Mọi trạng thái" or "Đã duyệt" to see them. This is the literal R-50 reading;
  if B wants a different default, it is one constant (`DEFAULT_FAQ_STATE_FILTER`).
- S10/S11 e2e (`kbDom.ts`, Playwright lanes) — owned by the other agent: any selector that relied on the "Mở + Chờ duyệt" option
  (`value="waiting"`) or on the Cấu hình forms being absent for Cấp 1/Cấp 2 must follow (none found in `e2e/` by grep at the time of this
  stage, but that tree is being edited concurrently).
- Spec §Tasks / tracker not updated by this agent (orchestrator owns status sync).
