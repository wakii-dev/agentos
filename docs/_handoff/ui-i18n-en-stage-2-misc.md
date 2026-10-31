# ui-i18n-en — Stage 2 · misc (T-10)

> Not committed. Exact leftover file list (baseline rows with literals > 0 not owned by shell/kb/admin/teach/work), counts before:

| File (services/ui-v2/src/) | before | after |
|---|---|---|
| components/insights/BottlenecksPanel.tsx | 31 | 0 |
| components/insights/GoalForm.tsx | 23 | 0 |
| components/insights/GoalsPanel.tsx | 22 | 0 |
| components/insights/Sparkline.tsx | 2 | 0 |
| components/insights/ValueAssumptionsForm.tsx | 12 | 0 |
| components/insights/ValuePanel.tsx | 34 | 0 |
| components/insights/format.tsx | 4 | 0 |
| components/templates/TemplateCard.tsx | 7 | 0 |
| components/templates/TemplateFilters.tsx | 9 | 0 |
| components/templates/TemplateInstallPanel.tsx | 14 | 0 |
| components/templates/TemplateReviews.tsx | 12 | 0 |
| components/trust/TrustQuestions.tsx | 21 | 0 |
| components/trust/TrustReconciliation.tsx | 15 | 0 |
| lib/api.ts | 5 | 0 |
| lib/insightsApi.ts | 30 | 0 |
| lib/labels.ts | 33 | 0 |
| lib/templatesApi.ts | 20 | 0 |
| pages/Insights.tsx | 8 | 0 |
| pages/Templates.tsx | 17 | 0 |
| pages/TemplatesRun.tsx | 22 | 0 |

Ambiguous files: none (every leftover row maps to the misc group).

Total 341 → 0 literals in the group, no `i18n-ignore` needed. `lib/{types,useCapability,useSelectOverlay,v2ResourceUrl,runtimeConfig,queryClient}.ts` had 0 literals (untouched).

## Exit gate (2026-10-31)

| Check | Result |
|---|---|
| `check-fe-i18n.mjs --area misc` | **exit 0** (314 ids, 314 EN) — run with `--root` on a snapshot = HEAD + my files, because the live tree's `formatjs extract` currently fails on `lib/coworkDownload.ts` (work group, in progress: `defaultMessage` not a literal / MSG used before declaration). Literal total 5688 → 5347 (−341 = exactly my files). |
| `npx eslint <my files> --max-warnings=0` | clean |
| `npx tsc --noEmit` | 0 errors in my files; 6 errors elsewhere: `lib/coworkDownload.ts` ×4, `pages/DevicesPairDialog.tsx:129`, `pages/Workforce.tsx:151` (work group, in progress) |
| `npx vitest run` (full) | 207 files / 1910 tests green; 3 files fail only on `lib/coworkDownload.ts` (work group): `coworkDownload.test.ts`, `Devices.test.tsx`, `CoworkDownloadCard.test.tsx`. My dirs: insights 13, templates 11, labels 30, apiAuth 31 — green |
| `check-fe-tokens.mjs` | OK (0 violations) |
| `lint-copy-jargon.mjs <my files> en/misc.json` | OK |

## Files changed

Edited: the 20 files above. New: `src/components/insights/ValuePanel.messages.ts` (descriptors moved out so ValuePanel stays < 300 LOC), `src/i18n/en/misc.json`.
Sizes: ValuePanel 242, BottlenecksPanel 214, GoalsPanel 177, GoalForm 173, TrustQuestions 174 (tsx ≤ 300); `lib/api.ts` 473, `lib/insightsApi.ts` 404 (≤ 500, not in baseline).

## Shared exports — signatures kept (no caller in other groups edited)

- `lib/labels.ts`: `runStatusLabel()` still returns `StatusLabel {text: string, cls}`, `workflowStatusLabel`/`inputTypeLabel`/`runProgressNote` still return `string` — tables now hold descriptors, `t()` runs at call time. `runProgressNote` uses two ICU messages (with/without steps); output in `vi` byte-identical.
- `lib/templatesApi.ts`: `VERTICAL_LABELS`/`PRICING_LABELS`/`LISTING_STATUS_LABELS` now `Record<string, MessageDescriptor>` (only caller `TemplateFilters`, misc). `templatesErrorMessage(error, fallback?)` — default now computed via `t()` (was a default-param literal). `pricingLabel` uses `fmtNumber` (was `toLocaleString("vi-VN")`).
- `lib/insightsApi.ts`: `METRIC_LABELS`/`BUCKET_LABELS`/`GROUP_BY_LABELS`/`BOTTLENECK_KIND_LABELS`/`BASELINE_TIER_LABELS` → descriptors, `GOAL_STATUS_LABELS.text` → descriptor; new helpers `baselineTierLabel`, `groupByLabel`, `goalStatusLabel` (callers are all misc). `insightsErrorMessage` uses ICU `{permission}`.
- `lib/api.ts`: 5 fallback error strings → `t(MSG.x)` at throw time.
- `components/insights/format.tsx`: `num()` → `fmtNumber`; `secs/hours` messages `{n} giây|phút|giờ` keep `toFixed(1)` strings (vi output unchanged).

## User content marked `data-i18n="user-content"`

Bottleneck label, goal title, template name/description, review comment, trust question label, breakdown group cell, provenance table body. Not marked: `TemplatesRun` `PageHeader title={listing.name}` (PageHeader is a shell component — no attribute pass-through; left).

## EN terms not in the glossary (for review)

| vi | en |
|---|---|
| Đơn vị (của bạn) — marketplace install target | (your) organisation |
| Điểm nghẽn | Bottleneck |
| Mục tiêu | Goal |
| Mốc (so sánh) / Mốc hiện tại | Baseline / Current baseline |
| Đích cần đạt | Target |
| Xin duyệt / Tỷ lệ phải xin duyệt | Approval request(s) / Approval request rate |
| Cổng duyệt | Approval gate |
| Bàn giao | Handoff |
| Mẫu quy trình / Dùng mẫu | Workflow templates / Use template |
| Đã kiểm duyệt | Verified |
| Lĩnh vực | Industry |
| Nghiệp vụ | Business area |
| Đối soát | Reconciliation |
| Độ phủ | Coverage |
| Giả định quy đổi tiền | Money conversion assumptions |
| Chạy quy trình (tab name) | Run workflow (verb — phrased so the banned "the Run" pattern does not fire) |

Plural: vi messages have no ICU plural, and `--structural-equality` rejects plural-only-in-EN, so EN uses plural-free forms ("Installs: {count}", "reviews: {count}", "{r}-star", "Items: {n}", "rows: {n}"). If the reviewer wants proper EN plurals, the vi message must also become `{n, plural, other {# …}}` (ICU `#` formats the number → `1.000` style, a vi output change) — left as-is.

## Tests changed

None.

## Format helpers missing

None (`fmtNumber` covered both `toLocale*` sites).

## Out of scope / for the orchestrator

- `lib/coworkDownload.ts` (work) breaks `formatjs extract` + tsc + 3 test files at the time of this run — the tree-wide `--area` gate is red until that agent finishes.
- `NO_PERMISSION_MESSAGE`: no use in misc files.
