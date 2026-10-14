# Stage 2 — Gap Analysis Complete

> Generated: 2026-05-25T18:20+07:00
> Branch: feature/visual-parity-100

## Total Findings by Severity (Combined: Spec + Visual)

| Severity | Spec (A1-A5,A8) | Visual (A6,A7,A9) | Total |
|----------|-----------------|-------------------|-------|
| P0 | 0 | 0 | **0** |
| P1 | 18 | 5 | **23** |
| P2 | 17 | 5 | **22** |
| P3 | 3 | 2 | **5** |
| **Total** | **38** | **12** | **50** |

## Top 10 Cross-Cutting Patterns

1. **Raw `<input>` elements** (F-A2-001,005,006,013,016,019) — 6 findings across 6 routes. Replace with shadcn `<Input>`.
2. **Off-token typography text-[10px]** (F-A4-002,003,005,007,009,010,011,012,013,014,015,016,017,018) — 14 findings. Normalize to text-[11px] (tiny token).
3. **Raw `<button>` elements** (F-A2-002,003,004,007,008,009,010,012,018) — 9 findings. Replace with shadcn `<Button>` variants.
4. **ChatSidebar mobile overlay** (F-A6-001) — affects 25/27 routes at 320px viewport. Single fix, massive impact.
5. **Raw `<table>` elements** (F-A2-015,020) — 2 findings. Replace with `<DataTable>` foundation component.
6. **Missing aria-label on icon buttons** (F-A9-001) — icon-only buttons using `title` instead of `aria-label`.
7. **Missing htmlFor on Label** (F-A9-002,003) — Labels not associated with their inputs.
8. **Raw `<input type="checkbox">`** (F-A2-011,014) — 2 findings. Replace with shadcn `<Checkbox>`.
9. **Off-token text-[12px]** (F-A4-001,006,008) — 3 findings. Normalize to text-[11px] or text-[13px].
10. **Mobile table/tab clipping** (F-A6-003,004) — tables and tabs clip at 320px without overflow handling.

## Files Most Affected (sorted by gap count)

| File | Findings | Axes |
|------|----------|------|
| services/ui/src/pages-next/diagnostic/Diagnostic.tsx | 4 | A2, A4 |
| services/ui/src/pages-next/TeamCreation.tsx | 4 | A2, A4 |
| services/ui/src/components/AppShell.tsx | 2 | A4 |
| services/ui/src/pages-next/AuditTimeline.tsx | 4 | A2, A4, A9 |
| services/ui/src/components/builder/CopilotPanelV3.tsx | 2 | A4 |
| services/ui/src/components/builder/StepNode.tsx | 2 | A4 |
| services/ui/src/pages-next/Sessions.tsx | 3 | A2, A9 |
| services/ui/src/pages-next/Settings.tsx | 3 | A2 |
| services/ui/src/pages-next/Templates.tsx | 2 | A2, A9 |
| services/ui/src/components/ai/ChatSidebar.tsx | 1 | A6 (cross-cutting) |

## Recommended Fix Order for Stage 3

### Priority 1 — High-impact, low-effort (P1 findings)
1. **ChatSidebar mobile fix** (F-A6-001) — single file, fixes 25 routes
2. **Raw `<input>` → `<Input>`** (6 files) — mechanical replacement
3. **Raw `<button>` → `<Button>`** (6 files) — mechanical replacement
4. **aria-label on icon buttons** (F-A9-001) — 1-line fix

### Priority 2 — Medium-effort (P2 findings)
5. **Typography normalization** (14 findings) — bulk text-[10px] → text-[11px]
6. **Raw `<table>` → `<DataTable>`** (2 files) — moderate refactor
7. **Label htmlFor fixes** (F-A9-002,003) — 1-line fixes
8. **Mobile table overflow** (F-A6-003) — add overflow-x-auto wrapper

### Priority 3 — Low priority (P3)
9. **Raw checkbox → `<Checkbox>`** (2 files)
10. **Builder canvas mobile UX** (F-A6-002) — Stage 4 scope

## Path to Consolidated HTML

`docs/_review/visual-gap-matrix-2026-05-25.html`

Features:
- Interactive matrix: 27 routes × 9 axes with ✅/❌ cells
- Click-to-filter: click any ❌ cell to filter findings
- Filters: route, axis, severity dropdowns
- Finding cards with file:line, DS ref, screenshot ref, fix description
- Dark/light theme toggle (auto-detects OS preference)
- Self-contained (no external deps)

## Sampling Notes

### A6 Responsive — Screenshots viewed:
- `thumbnails/mobile/frt-light/login.png`
- `thumbnails/mobile/frt-light/dashboard.png`
- `thumbnails/mobile/frt-light/templates.png`
- `thumbnails/mobile/frt-light/runs.png`
- `thumbnails/mobile/frt-light/runs-detail.png`
- `thumbnails/mobile/frt-light/builder.png`
- `thumbnails/mobile/frt-light/builder-canvas.png`
- `thumbnails/mobile/frt-light/teams-new.png`
- `thumbnails/mobile/frt-light/settings.png`
- `thumbnails/mobile/frt-light/diagnostic.png`
- `thumbnails/mobile/frt-light/marketplace.png`
- `thumbnails/mobile/frt-light/admin-users.png`

### A7 Theming — Screenshots viewed:
- Brand differentiation: `desktop/{frt,fptshop,longchau}-light/dashboard.png`, `desktop/{frt,fptshop,longchau}-light/runs.png`
- Dark mode: `desktop/frt-dark/{dashboard,templates,runs,settings,login,marketplace,diagnostic}.png`

### A9 A11y — Source scan:
- grep for `size="icon"` across all .tsx files
- grep for `<label`/`<Label` in pages-next (24 matches, 12 files)
- grep for SkipToContent, focus-trap patterns
- grep for onClick on div/span (0 findings in pages-next)
- Verified Dialog/Sheet all use Radix primitives (built-in focus-trap)

## Deliverables Created

- [x] `docs/_review/visual-gap-matrix-visual-2026-05-25.json` — 12 visual findings
- [x] `docs/_review/visual-gap-matrix-visual-2026-05-25.md` — visual axis summary
- [x] `docs/_review/visual-gap-matrix-2026-05-25.html` — consolidated interactive HTML (50 findings)
- [x] `docs/_handoff/stage-2-done.md` — this file
- [x] `docs/design/visual-parity-100.html` — Stage 2 section appended
