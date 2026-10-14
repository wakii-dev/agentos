# Design System Apply — Baseline Audit Part B (Deep)

> Stage 1 / Agent 2 output — D0.5 to D0.8
> Date: 2026-05-25

## D0.5 — Compliance Matrix (20 pages)

Audit of pages that will survive (v2 pages to rename + non-paired pages).

**Legend**: ✅ N = present (N occurrences), ❌ = absent/zero

| # | Page | Foundation | Responsive | Loading | Empty | Error | i18n | Motion | Pass % |
|---|------|-----------|-----------|---------|-------|-------|------|--------|--------|
| 1 | Dashboard.v2.tsx | ✅ 2 | ✅ 2 | ✅ 2 | ✅ 3 | ❌ 0 | ✅ 24 | ✅ 12 | 86% |
| 2 | Templates.v2.tsx | ✅ 1 | ✅ 4 | ✅ 3 | ✅ 3 | ✅ 1 | ✅ 18 | ✅ 8 | 100% |
| 3 | AgentCatalog.v2.tsx | ✅ 1 | ✅ 4 | ✅ 2 | ✅ 3 | ✅ 2 | ✅ 28 | ✅ 8 | 100% |
| 4 | Runs.v2.tsx | ✅ 2 | ❌ 0 | ✅ 3 | ✅ 4 | ✅ 1 | ✅ 24 | ✅ 13 | 86% |
| 5 | RunDetail.v2.tsx | ✅ 1 | ❌ 0 | ✅ 4 | ✅ 1 | ✅ 2 | ✅ 26 | ✅ 14 | 86% |
| 6 | RunNew.v2.tsx | ✅ 1 | ❌ 0 | ✅ 1 | ❌ 0 | ❌ 0 | ✅ 54 | ❌ 0 | 43% |
| 7 | Approvals.v2.tsx | ✅ 2 | ❌ 0 | ✅ 3 | ✅ 2 | ❌ 0 | ✅ 16 | ✅ 7 | 71% |
| 8 | Sessions.v2.tsx | ✅ 1 | ✅ 2 | ✅ 4 | ✅ 2 | ❌ 0 | ✅ 41 | ✅ 7 | 86% |
| 9 | Settings.v2.tsx | ❌ 0 | ✅ 2 | ❌ 0 | ❌ 0 | ❌ 0 | ✅ 49 | ❌ 0 | 29% |
| 10 | Builder.v2.tsx | ❌ 0 | ❌ 0 | ❌ 0 | ❌ 0 | ❌ 0 | ✅ 5 | ❌ 0 | 14% |
| 11 | Login.v2.tsx | ✅ 1 | ❌ 0 | ❌ 0 | ❌ 0 | ❌ 0 | ✅ 11 | ✅ 4 | 43% |
| 12 | AuditTimeline.v2.tsx | ✅ 1 | ❌ 0 | ✅ 4 | ✅ 1 | ✅ 1 | ✅ 32 | ✅ 17 | 86% |
| 13 | admin/Users.v2.tsx | ✅ 2 | ❌ 0 | ✅ 3 | ✅ 2 | ✅ 1 | ✅ 24 | ✅ 10 | 86% |
| 14 | admin/Runners.v2.tsx | ✅ 2 | ❌ 0 | ✅ 3 | ✅ 2 | ✅ 1 | ✅ 15 | ✅ 10 | 86% |
| 15 | admin/Policies.v2.tsx | ❌ 0 | ❌ 0 | ✅ 3 | ❌ 0 | ✅ 1 | ✅ 18 | ✅ 8 | 43% |
| 16 | admin/Departments.v2.tsx | ✅ 2 | ❌ 0 | ✅ 3 | ✅ 2 | ✅ 1 | ✅ 21 | ✅ 10 | 86% |
| 17 | TeamCreation.tsx | ❌ 0 | ✅ 2 | ❌ 0 | ❌ 0 | ❌ 0 | ✅ 44 | ❌ 0 | 29% |
| 18 | BuilderEntry.tsx | ✅ 3 | ❌ 0 | ✅ 2 | ✅ 4 | ❌ 0 | ✅ 15 | ❌ 0 | 57% |
| 19 | diagnostic/Diagnostic.tsx | ❌ 0 | ✅ 1 | ❌ 0 | ❌ 0 | ❌ 0 | ✅ 13 | ✅ 3 | 43% |
| 20 | Builder.v3.tsx | ❌ 0 | ❌ 0 | ❌ 0 | ❌ 0 | ❌ 0 | ✅ 5 | ❌ 0 | 14% |

### Phase 1.5 Scope Estimate

- **Pages with 100% pass (7/7)**: 2 (Templates.v2, AgentCatalog.v2)
- **Pages with ≥80% pass (6–7/7)**: 8 (Dashboard.v2, Runs.v2, RunDetail.v2, Sessions.v2, AuditTimeline.v2, Users.v2, Runners.v2, Departments.v2)
- **Pages with <80% pass**: 10
- **Pages with <50% pass (≤3/7)**: 6 (Settings.v2, Builder.v2, Login.v2, Policies.v2, TeamCreation, Diagnostic, Builder.v3)
- **Total cells passing**: 93 / 140 = **66.4%**
- **Total cells failing**: 47

**Key gaps across all pages**:
- Responsive: 13/20 pages have 0 responsive breakpoints (65% fail rate)
- Error state: 9/20 pages missing error handling UI (45% fail rate)
- Empty state: 7/20 pages missing empty state (35% fail rate)
- Foundation: 5/20 pages have 0 foundation imports (25% fail rate)
- Motion: 6/20 pages have 0 motion/animation (30% fail rate)
- Loading: 5/20 pages missing loading state (25% fail rate)
- i18n: 0/20 pages missing (all have i18n — 100% pass)

**Estimated remediation**: ~47 cells × ~30 min avg = ~23.5 hours of work

---

## D0.6 — Domain Components Audit

| Folder | File count | Hex violations | Banned palette | Inline style | Files needing responsive remediation |
|--------|-----------|---------------|---------------|-------------|--------------------------------------|
| RunDetail/ | 8 | 0 | 0 | 0 | AgentNode.tsx, AgentWorkDAG.tsx, PhaseHeader.tsx, RunHeaderCard.tsx |
| schedule/ | 1 | 0 | 0 | 0 | ScheduleSection.tsx |
| agents/ | 2 | 0 | 0 | 0 | RetryPolicyFields.tsx |
| ai/ | 1 | 0 | 0 | 0 | ChatSidebar.tsx |
| approvals/ | 1 | 0 | 0 | 5 | (none) |
| builder/ | 11 | 0 | 0 | 2 | AgentConfigPanel.tsx, AgentPicker.tsx, BuilderToolbar.tsx, CopilotPanel.tsx, CopilotPanelV3.tsx, DirectivePanel.tsx, FilterRulesTable.tsx, StepNode.tsx, ValidationPanel.tsx |

### Summary

- **Total domain component files**: 24
- **Files needing responsive remediation**: 16/24 (67%)
- **Hex violations**: 0 (clean)
- **Banned palette violations**: 0 (clean)
- **Inline style violations**: 7 occurrences across 2 folders (approvals: 5, builder: 2)
- **Dirtiest folder**: `builder/` — 11 files, 9 needing responsive work

---

## D0.7 — Token Depth Audit

### Hardcoded hex colors (excluding styles.css, tokens, __tests__)

| File | Hex count |
|------|-----------|
| lib/tenant.tsx | 3 |

**Total hardcoded hex**: 3 (all in tenant brand swatch config — acceptable)

### Arbitrary value brackets `[Npx]` (hardcoded pixel values in Tailwind)

**Total occurrences**: 189

**Top 10 files by count**:

| File | Count |
|------|-------|
| components/approvals/ApprovalDetailSheet.tsx | 27 |
| components/AppShell.tsx | 15 |
| pages-next/RunDetail.v2.tsx | 14 |
| pages-next/Dashboard.v2.tsx | 14 |
| pages-next/Runs.v2.tsx | 8 |
| pages-next/Login.v2.tsx | 8 |
| pages-next/admin/Departments.v2.tsx | 8 |
| components/composite/EventContextRow.tsx | 8 |
| components/builder/CopilotPanelV3.tsx | 8 |
| pages-next/admin/Policies.v2.tsx | 7 |

### Raw rgba/rgb/hsl

**Total**: 0 (clean — all color values use CSS variables or Tailwind tokens)

### Raw box-shadow values

**Total**: 0 (clean — shadows use token classes)

### Inline `style={}` usage

**Total occurrences**: 59

**Top files**:

| File | Count |
|------|-------|
| components/AppShell.tsx | 14 |
| pages-next/Login.v2.tsx | 8 |
| pages-next/Dashboard.v2.tsx | 5 |
| components/approvals/ApprovalDetailSheet.tsx | 5 |
| pages-next/Templates.v2.tsx | 2 |
| pages-next/Approvals.v2.tsx | 2 |
| components/UpdateBanner.tsx | 2 |
| components/foundation/StatusBadge.tsx | 2 |
| components/builder/AgentPicker.tsx | 2 |

### Tailwind arbitrary color values `bg-[#xxx]`, `text-[#xxx]`, `border-[#xxx]`

**Total**: 0 (clean)

### Overall Token Depth Summary

| Category | Count | Severity |
|----------|-------|----------|
| Hardcoded hex | 3 | Low (tenant config only) |
| Arbitrary `[Npx]` values | 189 | Medium (layout magic numbers) |
| Raw rgba/rgb/hsl | 0 | Clean |
| Raw box-shadow | 0 | Clean |
| Inline style={} | 59 | Medium (some unavoidable for dynamic values) |
| Banned palette colors | 0 | Clean |
| Arbitrary color `[#hex]` | 0 | Clean |

**Total hardcoded violations requiring attention**: **248** (189 arbitrary px + 59 inline styles)

---

## D0.8 — Allowlist State

**File**: `scripts/.fe-checks-allowlist.json`
**Total entries**: 12
**Generated**: 2026-05-22
**Default expiry**: 90 days

| # | File | Rule | Reason | Expires | Status |
|---|------|------|--------|---------|--------|
| 1 | pages-next/Approvals.tsx | vietnamese-diacritic-in-jsx | Pre-existing hardcoded Vietnamese string, needs i18n migration | 2026-08-22 | ✅ Active |
| 2 | pages-next/Builder.tsx | vietnamese-diacritic-in-jsx | Pre-existing validation error messages in Vietnamese | 2026-08-22 | ✅ Active |
| 3 | pages-next/RunDetail.tsx | vietnamese-diacritic-in-jsx | Pre-existing fallback error message in Vietnamese | 2026-08-22 | ✅ Active |
| 4 | pages-next/RunNew.tsx | vietnamese-diacritic-in-jsx | Pre-existing hardcoded Vietnamese labels and UI text | 2026-08-22 | ✅ Active |
| 5 | components/BrowserView.jsx | inline-style-raw-color | Legacy JSX canvas component, regex false-positive | 2026-08-22 | ✅ Active |
| 6 | components/composite/Combobox.tsx | vietnamese-diacritic-in-jsx | Pre-existing default prop values in Vietnamese | 2026-08-22 | ✅ Active |
| 7 | components/composite/CommandPalette.tsx | vietnamese-diacritic-in-jsx | Pre-existing hardcoded navigation labels in Vietnamese | 2026-08-22 | ✅ Active |
| 8 | components/composite/ConfirmDialog.tsx | vietnamese-diacritic-in-jsx | Pre-existing default prop values in Vietnamese | 2026-08-22 | ✅ Active |
| 9 | components/composite/DiffView.tsx | vietnamese-diacritic-in-jsx | Pre-existing default prop value in Vietnamese | 2026-08-22 | ✅ Active |
| 10 | components/composite/SwipeableApprovalCard.tsx | vietnamese-diacritic-in-jsx | Pre-existing hardcoded Vietnamese status text | 2026-08-22 | ✅ Active |
| 11 | components/RunDetail/RerunAgentModal.tsx | vietnamese-diacritic-in-jsx | Pre-existing hardcoded Vietnamese description text | 2026-08-22 | ✅ Active |
| 12 | components/foundation/AskAI.tsx | vietnamese-diacritic-in-jsx | Default label prop per design language §10.2 | 2026-08-22 | ✅ Active |

### Allowlist Summary

- **Total entries**: 12
- **Active (expires > 2026-05-25)**: 12
- **Expired (expires ≤ 2026-05-25)**: 0
- **Rules breakdown**: `vietnamese-diacritic-in-jsx` × 11, `inline-style-raw-color` × 1
- **Note**: 4 entries reference v1 pages (Approvals.tsx, Builder.tsx, RunDetail.tsx, RunNew.tsx) that will be deleted in Phase 1.5 — these allowlist entries can be removed after v1 deletion.

---

## Summary

| Metric | Value |
|--------|-------|
| Average compliance pass % (20 pages) | **66.4%** |
| Pages at 100% | 2 |
| Pages at ≥80% | 10 |
| Pages at <50% | 6 |
| Top gap: Responsive | 13/20 pages missing (65%) |
| Top gap: Error state | 9/20 pages missing (45%) |
| Domain folders audited | 6 |
| Domain files needing responsive | 16/24 (67%) |
| Total arbitrary `[Npx]` violations | 189 |
| Total inline style violations | 59 |
| Banned palette violations | 0 |
| Hardcoded hex (non-tenant) | 0 |
| Allowlist entries total | 12 |
| Allowlist entries expired | 0 |
