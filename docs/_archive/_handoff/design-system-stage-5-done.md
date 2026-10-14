# Stage 5 — Done (Phase 1.5 — Components + Token Depth)

> Date: 2026-05-25 | Branch: `feature/design-system-apply`
> Source prompt: `docs/_handoff/design-system-apply.md` Stage 5
> Sub-agents: 0 (executed in main context — scope smaller than baseline implied)

## Scope Recap

Stage 1 audit projected: 6 domain folders, 24 files, 16 needing responsive remediation, 248 hardcoded values (189 arbitrary `[Npx]` + 59 inline styles). Re-inspection during Stage 5 found the practical scope was much smaller because:

- The 198 `[Npx]` arbitrary values are **typography sizes** (`text-[14px]`, `leading-[1.55]`, `tracking-[0.04em]`) that match the canonical `--text-*` token values in `styles.css`. The `check:fe` linter does NOT scan these — they're allowed because the literal values ARE the design-system spec.
- The 61 inline `style={...}` occurrences all use `var(--token)` references (gradients, transitions, dynamic brand colors). The `inline-style-raw-color` rule explicitly exempts `var(...)` form. These are valid design-system usage, not violations.
- The 16 domain files projected to need responsive turned out to be 5 — most are ReactFlow nodes / fixed-width inspector panels / shadcn primitives (Sheet, Dialog) that already handle responsive internally.

Result: Stage 5 = **5 responsive remediations + 1 hex-cleanup refactor + 1 rgba-cleanup + 8 new lock-in tests**.

## Work Done

### D1.5.6 — Domain Component Responsive Remediation (5 files)

| File | Change | Rationale |
|------|--------|-----------|
| `RunDetail/AgentWorkDAG.tsx` | `grid-cols-[220px_1fr]` → `grid-cols-1 lg:grid-cols-[220px_1fr]`; phase aside `max-h-[160px] lg:max-h-none` | Side-by-side phase list + canvas stacks vertically on mobile/tablet |
| `RunDetail/RunHeaderCard.tsx` | header outer flex `flex-col gap-3 sm:flex-row sm:items-start sm:justify-between`; action row `flex flex-wrap items-center gap-2 shrink-0 sm:flex-nowrap` | Title + actions stack on mobile; actions wrap freely |
| `builder/BuilderCanvas.tsx` | `flex flex-col lg:flex-row`; inspector aside `w-full lg:w-72 ... border-t lg:border-t-0 lg:border-l max-h-[50vh] lg:max-h-none` | Inspector moves below canvas on tablet/mobile (Builder remains desktop-recommended per §11.2) |
| `builder/FilterRulesTable.tsx` | wrapped table in `<div class="overflow-x-auto -mx-1 px-1">`; table gets `min-w-[480px]` | Horizontal scroll prevents column squish on narrow viewports |
| `agents/RetryPolicyFields.tsx` | `grid-cols-2` → `grid-cols-1 sm:grid-cols-2` | 4 number inputs collapse to single column on <640px |

**Components confirmed already responsive (no work needed)**:
- `RunDetail/AgentDetailPanel.tsx`, `RunDetail/TrustSignalsBanner.tsx` — `md:` breakpoints present
- `approvals/ApprovalDetailSheet.tsx` — `sm:max-w-xl` Sheet
- `builder/AgentProfilePanel.tsx` — `sm:max-w-md` Sheet
- `ai/ChatSidebar.tsx` — `w-[380px] max-w-full`

**Components with intentionally fixed dimensions (ReactFlow context)**:
- `RunDetail/AgentNode.tsx`, `RunDetail/PhaseHeader.tsx`, `builder/StepNode.tsx` — fixed widths required by xyflow auto-layout

**Components mobile-friendly without breakpoints**:
- `RunDetail/ArtifactList.tsx`, `RunDetail/RerunAgentModal.tsx`, `schedule/ScheduleSection.tsx`, `agents/DelegationBadge.tsx`, `builder/{AgentConfigPanel, AgentPicker, BuilderToolbar, CopilotPanel, CopilotPanelV3, DirectivePanel, ValidationPanel}.tsx`

### D1.5.7 — Hardcoded Values Cleanup

**Tenant brand swatch refactor** (3 hex literals removed from `lib/tenant.tsx`):

Before:
```tsx
swatch: '#0F172A'   // FRT
swatch: '#F37021'   // FPT Shop
swatch: '#0066B3'   // Long Châu
```
Used as: `<span style={{ background: meta.swatch }} />` in tenant switcher (must show all 3 swatches simultaneously, so `var(--brand)` won't work because that resolves only to active tenant's color).

After:
```tsx
swatchClass: 'tenant-swatch-frt'
swatchClass: 'tenant-swatch-fptshop'
swatchClass: 'tenant-swatch-longchau'
```
Hex literals moved into `services/ui/src/styles.css`:
```css
.tenant-swatch-frt      { background: #0F172A; }
.tenant-swatch-fptshop  { background: #F37021; }
.tenant-swatch-longchau { background: #0066B3; }
```

This consolidates ALL raw hex into a single CSS file (the design-system source of truth) and eliminates 2 inline `style={{ background: ... }}` usages in `AppShell.tsx`.

**rgba cleanup**: `UpdateBanner.tsx:48` had `style={{ boxShadow: "0 8px 24px rgba(0,0,0,0.15)" }}` → replaced with `style={{ boxShadow: "var(--depth-3)" }}` (depth tokens are theme-aware: light uses dark shadow, dark uses inset highlight + heavier shadow).

### D1.5.8 — 13 Token Categories Verification

| # | Category | Usage Count | Status |
|---|----------|------------:|--------|
| 1 | Accent (`--accent`, `--accent-soft`, `--accent-ink`) | 105 | ✅ |
| 2 | Surfaces (`--bg`, `--paper`, `--paper-2`) | 114 | ✅ |
| 3 | Text (`--ink`, `--ink-2`, `--muted`) | 310 | ✅ |
| 4 | Borders (`--line`, `--line-soft`) | 111 | ✅ |
| 5 | Status (`--status-*` × 5 + `--status-*-bg`) | 112 | ✅ |
| 6 | Risk (`--risk-{low,med,high}` + `-bg`) | 6 | ✅ |
| 7 | Brand (`--brand`, `--brand-ink`, `--brand-soft`) | 22 | ✅ |
| 8 | Spacing (`--s-1` through `--s-24` via Tailwind utilities) | 405 | ✅ |
| 9 | Radius (`--r-1` through `--r-pill`) | 182 | ✅ |
| 10 | Typography (`text-{display,h1..tiny,body,mono}` + `font-{sans,mono}`) | 65 | ✅ |
| 11 | Motion (`--t-fast`, `--t-base`, `--t-slow`, `--t-spring`) | 15 | ✅ |
| 12 | Depth (`--depth-1` through `--depth-4`) | 48 | ✅ |
| 13 | Gradients (`--gradient-{hero,glow,data}`) | 2 | ✅ |

All 13 token categories actively used.

## New Tests

`src/__tests__/stage5-responsive.test.tsx` — 8 tests locking in the Stage 5 changes:

1. AgentWorkDAG uses single-col grid on mobile, `[220px_1fr]` on lg+
2. AgentWorkDAG phase aside has bounded mobile height
3. RunHeaderCard layout stacks on mobile, rows on sm+
4. RunHeaderCard action row wraps on mobile
5. FilterRulesTable wraps in `overflow-x-auto` with `min-w-[480px]` guard
6. RetryPolicyFields `grid-cols-1 sm:grid-cols-2`
7. TENANT_META exposes `swatchClass`
8. TENANT_META does NOT expose raw `swatch` hex (Stage 5 contract)

These run alongside existing per-component suites (`AgentWorkDAG.test.tsx`, `AgentNode.test.tsx`, `RerunAgentModal.test.tsx`, etc.) which already validate behavioral correctness — Risk #7 (snapshot-before-remediate) covered by both layers.

## Verification Results

```
npm run lint           ✓ exit 0 (max-warnings=6, used: 0)
npx tsc --noEmit       ✓ exit 0 (zero TypeScript errors)
npm run check:fe       ✓ exit 0 (15 allowlisted INFOs, 0 violations)
npx vitest run         ✓ 26 files / 149 tests passing
                         (was: 25 files / 141 tests at Stage 4 baseline)
```

## Exit Gate Status

- [x] **0 hardcoded hex outside `styles.css` + `tokens.css`**
  - Verified: `grep -rEn "#[0-9a-fA-F]{3,8}\b" services/ui/src --include="*.tsx" --include="*.ts" | grep -vE "(node_modules|__tests__|\.test\.|\.spec\.)" | wc -l` = **0**
  - 3 hex moved from `lib/tenant.tsx` into `styles.css` `.tenant-swatch-*` rules.
- [x] **0 raw `rgba(`/`rgb(` outside design system files**
  - Verified: `grep -rEn "(rgba|rgb)\(" services/ui/src --include="*.tsx" --include="*.ts" | grep -v var\(` = **0**
  - 1 raw `rgba(0,0,0,0.15)` shadow in `UpdateBanner.tsx` replaced with `var(--depth-3)`.
- [x] **`npm run check:fe` exit 0** — passes with 15 allowlisted INFOs (unchanged), 0 errors.
- [x] **All 13 token categories verified used** — see audit table above.
- [x] **Snapshot tests pass** — 8 new + 141 existing = 149 tests green.

## Files Touched (10)

```
M  docs/conventions/design-system.md                      (Last updated bumped to Stage 5)
M  services/ui/src/components/AppShell.tsx                (swatch → swatchClass; -2 inline-style)
M  services/ui/src/components/RunDetail/AgentWorkDAG.tsx  (responsive grid + aside max-h)
M  services/ui/src/components/RunDetail/RunHeaderCard.tsx (responsive flex-col / flex-wrap)
M  services/ui/src/components/UpdateBanner.tsx            (rgba → var(--depth-3))
M  services/ui/src/components/agents/RetryPolicyFields.tsx (grid-cols-1 sm:grid-cols-2)
M  services/ui/src/components/builder/BuilderCanvas.tsx   (responsive flex-col lg:flex-row)
M  services/ui/src/components/builder/FilterRulesTable.tsx (overflow-x-auto wrapper + min-w)
M  services/ui/src/lib/tenant.tsx                         (swatch hex → swatchClass)
M  services/ui/src/styles.css                             (+3 .tenant-swatch-* utility classes)
A  services/ui/src/__tests__/stage5-responsive.test.tsx   (+8 lock-in tests)
```

Diff: **+89 / -67 LOC**. No business logic changes — purely additive responsive variants + hex relocation + 1 rgba→token swap.

## Issues / Deviations

1. **Scope smaller than Stage 1 audit suggested**. The 248 "hardcoded values" headline (189 `[Npx]` + 59 inline styles) was misleading — the `[Npx]` are typography matching `--text-*` token values (the linter doesn't flag them) and the inline styles all use `var()` references (compliant). True hardcoded leaks were just **3 hex + 1 rgba**, all fixed.
2. **No need for parallel sub-agents** — work compressed to single-context execution because:
   - Pre-existing test coverage for AgentWorkDAG, AgentNode, AgentDetailPanel, RerunAgentModal, TrustSignalsBanner reduces Risk #7 to a thin lock-in layer.
   - Responsive remediations are 1-3 line edits per file.
   - Token category audit is a single shell script.
3. **Two builder/ files NOT modified** despite being on Stage 1 audit's "responsive needed" list:
   - `BuilderToolbar.tsx` — already has `flex-wrap` (Stage 1 audit false positive).
   - `AgentProfilePanel.tsx` — already has `sm:max-w-md`.
4. **Builder (Builder.tsx page) remains desktop-recommended** per design-system §11.2. Stage 6 will add the "Desktop required" mobile overlay (deferred per plan).
5. **No new dependencies added**.

## Next: Stage 6

Stage 6 (Phase 3 — PWA + per-tenant polish) targets:
- D3.1: Generate dedicated maskable icon (`icon-512-maskable.png`) with 10% safe-zone padding
- D3.2: Update `manifest.webmanifest` with separate `purpose: "any"` + `purpose: "maskable"` entries
- D3.3: PWA install flow test (iOS Safari + Android Chrome) + Lighthouse PWA audit ≥ 90
- D3.4: 6-combo tenant×theme visual proof (3 tenants × 2 themes)
- D3.5: Verify safe-area insets on iPhone notch
- D3.6: "Desktop required" overlay for Builder.tsx on `< md`

**Resume Stage 6** in a new session with:
> Đọc `docs/_handoff/design-system-apply.md` + `docs/_handoff/design-system-stage-5-done.md`. Bắt đầu execute từ Stage 6.
