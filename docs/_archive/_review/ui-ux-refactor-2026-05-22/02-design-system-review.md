# FE Design System & Visual Consistency Review — 2026-05-22

## TL;DR

Token system đã mature đáng kể so với review 2026-05-19. **Raw Tailwind palette violations = 0** (Critical #2 cũ đã fix hoàn toàn). `--status-neutral-bg` đã được khai báo (Critical #1 cũ fixed). `data-density` + `data-reduce-motion` infra đã hoàn thiện qua `PrefsProvider`. Dashboard `window.location.href` đã chuyển sang `useNavigate()` (Critical #3 cũ fixed). `(api as any)` trong RunDetail đã fix.

**Remaining issues**: 4 violations từ `check-fe-tokens.mjs` (2× `as-any-in-restricted` AgentCatalog, 2× Builder). Hardcoded Vietnamese trong 11 composite files (allowlisted P2). Inline `transition: 0.2s` trong SwipeableApprovalCard. Thiếu focus trap mobile sidebar. Thiếu ErrorState composite ở Templates/AuditTimeline (dùng inline error div). `transition-colors` / `duration-300` Tailwind utilities bypass token system. Approve button dark-mode contrast đã fix (dùng `--accent` thay `--status-ok`).

**Health score**: 82/100 (lên từ ~60 ở review trước).

---

## Token system health

| Aspect | Status | Detail |
|--------|--------|--------|
| `styles.css` ↔ `tokens.css` parity | ✅ OK | Brand, light, dark, status, risk, radius, motion — all synced |
| `@theme inline` bridge completeness | ✅ OK | 45 tokens mapped; `--color-status-neutral-bg` present |
| Undeclared tokens used in code | ✅ None | `check-fe-tokens.mjs` passes palette check |
| Declared but unused tokens | ⚠️ Minor | `--color-risk-low`, `--color-risk-med`, `--color-risk-high` — only used in Dashboard InboxRow via `bg-status-*` aliases, not via `risk-*` directly |
| 3 tenants × 2 themes (6 combos) | ✅ OK | All 6 have brand + brand-soft + brand-ink defined |
| `data-density` infra | ✅ Fixed | `PrefsProvider` hydrates on mount; CSS rules at `:410-415` |
| `data-reduce-motion` infra | ✅ Fixed | `PrefsProvider` toggles attribute; CSS at `:421-427` |
| `check-fe-tokens.mjs` coverage | ✅ Good | Detects: raw palette, `window.location.href`, raw fetch, `as any`, hex literals, inline style colors, Vietnamese diacritics |

### Token divergence: `styles.css` vs `tokens.css`

| Token | `styles.css` | `tokens.css` | Verdict |
|-------|-------------|-------------|---------|
| `--s-1` through `--s-12` | ❌ Not declared | ✅ Declared `:root` | **Gap** — spacing tokens only in prototype |
| `--status-ok-ink` | ✅ Declared (light + dark) | ❌ Not in tokens.css | Minor divergence |
| `--shadow-overlay` (dark) | ❌ Missing in dark block | ✅ Not needed (inherits) | OK |
| `--tenant-label` | ❌ Not in styles.css | ✅ In tokens.css | Prototype-only (JS reads it) |

---

## P0 findings

### V1. Spacing tokens `--s-1` through `--s-12` not declared in production CSS

- **Evidence**: `docs/prototypes/shared/tokens.css:100` declares `--s-1: 4px; --s-2: 8px; ... --s-12: 48px;`. `services/ui/src/styles.css` has NO `--s-*` declarations.
- **Impact**: Convention §2 references these tokens as the spacing scale. Code uses Tailwind utilities (`p-4`, `space-y-3`) which map to Tailwind's own scale (not custom properties). If any component tries `var(--s-4)` it resolves to nothing.
- **Tenant×theme matrix impact**: None (spacing is theme-invariant).
- **Fix**: Add `--s-1` through `--s-12` to `:root` in `styles.css`. Or accept that Tailwind v4 spacing utilities are the canonical scale and update convention §2 to reflect this.
- **Effort**: S

### V2. No focus trap on mobile sidebar overlay

- **Evidence**: `services/ui/src/components/AppShell.tsx:144-180` — sidebar opens as `fixed inset-y-0 left-0 z-50` overlay on mobile. No `FocusTrap` / `inert` on main content. Tab key escapes to elements behind scrim.
- **Tenant×theme matrix impact**: All combos — a11y violation.
- **Fix**: Wrap sidebar in `<FocusTrap>` when `mobileOpen=true`, or set `inert` attribute on `<main>` while sidebar is open.
- **Effort**: S

---

## P1 findings

### V3. `transition-colors` and `duration-300` bypass motion token system

- **Evidence**: 
  - `AppShell.tsx:153` — `transition-transform duration-300` (sidebar slide)
  - `AppShell.tsx:215,224,233` — `transition-colors` (buttons)
  - `components/ai/ChatSidebar.tsx:72` — `duration-300`
  - `components/ui/sidebar.tsx:235,245` — `duration-200`
  - `components/ui/sheet.tsx:34` — `duration-300 / duration-500`
  - `components/ui/dialog.tsx:39` — `duration-200`
- **Impact**: These use Tailwind's default timing (150ms/200ms/300ms/500ms) instead of `--t-fast`/`--t-base`/`--t-slow`. `data-reduce-motion` CSS rule forces `transition-duration: 0ms !important` which DOES override these, so a11y is preserved. But the timing values don't match the design system's 120/180/280ms scale.
- **Fix**: For shadcn primitives (`sheet.tsx`, `dialog.tsx`, `sidebar.tsx`) — accept as-is (DO NOT MODIFY). For custom code (`AppShell.tsx`, `ChatSidebar.tsx`) — replace with `style={{ transitionDuration: 'var(--t-slow)' }}` or custom class.
- **Effort**: S (only custom code; shadcn primitives exempt)

### V4. Inline `transition: 0.2s` in SwipeableApprovalCard

- **Evidence**: `services/ui/src/components/composite/SwipeableApprovalCard.tsx:89` — `transition: offset === 0 ? 'transform 0.2s' : 'none'`
- **Impact**: 200ms is not on the token scale (should be `var(--t-base)` = 180ms). Not suppressed by `data-reduce-motion` CSS rule because it's an inline style.
- **Fix**: Use `transition: offset === 0 ? 'transform var(--t-base)' : 'none'`
- **Effort**: S

### V5. Templates + AuditTimeline use inline error div instead of `ErrorState` composite

- **Evidence**:
  - `services/ui/src/pages-next/Templates.tsx:171-173` — `<div className="rounded-md bg-status-err-bg p-4 text-sm text-status-err">{String(error)}</div>`
  - `services/ui/src/pages-next/AuditTimeline.tsx:244-249` — same pattern
  - `services/ui/src/pages-next/RunDetail.tsx:113-116` — same pattern
- **Impact**: No `role="alert"`, no retry button, no i18n error title. Inconsistent with pages that use `ErrorState` (Runs, AgentCatalog, admin/*).
- **Fix**: Replace with `<ErrorState message={...} onRetry={refetch} />`
- **Effort**: S

### V6. `Approvals.tsx` label not wired to form controls

- **Evidence**: `services/ui/src/pages-next/Approvals.tsx:520-540` (approx) — `<label>` elements without `htmlFor`. Confirmed from previous review #10 — still outstanding based on code pattern (no `htmlFor` grep match in Approvals form section).
- **Impact**: Screen reader users can't associate labels with inputs.
- **Fix**: Add `htmlFor` + matching `id` on select/textarea.
- **Effort**: S

### V7. RunDetail audit link uses `<a href>` instead of `<Link>`

- **Evidence**: `services/ui/src/pages-next/RunDetail.tsx:232` — `<a href={'/runs/${id}/audit'}` — causes full page reload.
- **Impact**: Breaks SPA navigation, loses React Query cache.
- **Fix**: Use `<Link to={...}>` from react-router-dom.
- **Effort**: S

---

## P2 findings

### V8. Hardcoded Vietnamese in 11 composite components (allowlisted)

- **Evidence**: `check-fe-tokens.mjs` reports 29 allowlisted `vietnamese-diacritic-in-jsx` findings across:
  - `CommandPalette.tsx:38-56` (12 strings)
  - `EventContextRow.tsx:38-70` (5 strings)
  - `SwipeableApprovalCard.tsx:79,91,96,101` (4 strings)
  - `DatePicker.tsx:59,70` (2 strings)
  - `DiffView.tsx:36,52` (2 strings)
  - `ArtifactCard.tsx:34-35` (2 strings)
  - `AuditTimeline.tsx:17,20` (2 strings)
  - `ConfirmDialog.tsx:15` (1 string)
  - `SessionTile.tsx:32` (1 string)
  - `Wizard.tsx:20` (1 string)
  - `Combobox.tsx:19` (1 string)
- **Impact**: i18n incomplete — English users see Vietnamese. Allowlist expires 2026-08-22.
- **Fix**: Move all to `vi.json`/`en.json` + `intl.formatMessage()`.
- **Effort**: M

### V9. `MappingMatcher` uses English labels "Sources" / "Targets"

- **Evidence**: `services/ui/src/components/composite/MappingMatcher.tsx:67,74` — hardcoded `"Sources"`, `"Targets"`
- **Impact**: Not caught by `check-fe-tokens.mjs` (no Vietnamese diacritics). English-only labels in a Vietnamese-primary app.
- **Fix**: Use `intl.formatMessage()`.
- **Effort**: S

### V10. `FileDrop` uses English label "Drop files here or click to browse"

- **Evidence**: `services/ui/src/components/composite/FileDrop.tsx:37` — hardcoded English string.
- **Impact**: Same as V9.
- **Fix**: Use `intl.formatMessage()`.
- **Effort**: S

### V11. `ApprovalCard` buttons use English "Approve" / "Reject"

- **Evidence**: `services/ui/src/components/composite/ApprovalCard.tsx:55-56` — `<Button>Approve</Button>`, `<Button>Reject</Button>`
- **Impact**: English buttons in Vietnamese app.
- **Fix**: Use `intl.formatMessage({ id: 'common.approve' })` / `intl.formatMessage({ id: 'common.reject' })`.
- **Effort**: S

### V12. `as any` in AgentCatalog and Builder (CI violation)

- **Evidence**: 
  - `services/ui/src/pages-next/AgentCatalog.tsx:201,204` — `(selectedAgent as any).retry_policy`
  - `services/ui/src/pages-next/Builder.tsx:564,572` — `(agentsQuery.data as any[])`
- **Impact**: `check-fe-tokens.mjs` exits 1 (4 violations). CI gate fails.
- **Fix**: Define proper TypeScript interfaces.
- **Effort**: S

### V13. `tenant.tsx` hardcodes hex swatches

- **Evidence**: `services/ui/src/lib/tenant.tsx:6-8` — `swatch: '#0F172A'`, `'#F37021'`, `'#0066B3'`
- **Impact**: Used only for the tenant-switcher dot (`AppShell.tsx:237`). These duplicate the CSS `--brand` values. If brand colors change in CSS, these won't update.
- **Fix**: Use `getComputedStyle(document.documentElement).getPropertyValue('--brand')` or accept the duplication (it's in a config file, not a component). Low priority.
- **Effort**: S

### V14. EmptyState icon uses emoji inconsistently

- **Evidence**: Templates/Runs/Approvals/AuditTimeline use `🔍`, Sessions uses `🔐`, ErrorState uses `⚠️`. No lucide icon alternative offered.
- **Impact**: Emoji rendering varies across OS. Not a token violation but visual inconsistency.
- **Fix**: Consider lucide `<SearchX />` / `<ShieldCheck />` / `<AlertTriangle />` for consistency. Or accept emoji as the pattern (it IS consistent within EmptyState usage).
- **Effort**: S

---

## P3 findings

### V15. Icon sizes mostly consistent but some variance

- **Evidence**: Dominant pattern is `h-4 w-4` for inline icons. Exceptions:
  - `ProgressTimeline.tsx:18-21` — `h-5 w-5` (timeline dots — intentionally larger)
  - `NotificationCenter.tsx:30` — `h-5 w-5` (bell icon — intentionally larger)
  - `Runs.tsx:200` — `h-3.5 w-3.5` (download icon — intentionally smaller)
  - `AuditTimeline.tsx:215,230` — `h-3 w-3` (inline action icons — intentionally smaller)
  - `FileDrop.tsx:35` — `h-8 w-8` (hero icon — intentionally larger)
- **Verdict**: Variance is intentional by context (inline=4, hero=8, action=3.5). No violation.

### V16. `Templates.tsx:205` uses `transition-all` on card hover

- **Evidence**: `hover:-translate-y-0.5 hover:shadow-overlay transition-all`
- **Impact**: `transition-all` is broader than needed (should be `transition-[transform,box-shadow]`). Performance concern on low-end devices.
- **Fix**: Narrow to `transition-[transform,box-shadow]`.
- **Effort**: S

### V17. `Builder.tsx:147,551` uses `meta.color` for border-left — not a token

- **Evidence**: `style={{ borderLeftColor: meta.color, borderLeftWidth: 4 }}` — `meta.color` comes from a JS config object (`STEP_TYPES`), not CSS tokens.
- **Impact**: These are step-type indicator colors (semantic within the builder domain). Not tenant-themed. Acceptable for domain-specific visualization.
- **Verdict**: Acceptable — flag only. If step-type colors need dark-mode adaptation, they should become tokens.
- **Effort**: N/A

### V18. `UpdateBanner.tsx:48` uses inline `boxShadow` with raw rgba

- **Evidence**: `style={{ boxShadow: "0 8px 24px rgba(0,0,0,0.15)" }}`
- **Impact**: Doesn't use `--shadow` or `--shadow-overlay` tokens. Minor — it's a floating banner with custom shadow.
- **Fix**: Use `shadow-overlay` class or `var(--shadow-overlay)`.
- **Effort**: S

---

## Prototype parity scorecard

| Page | % match | Critical deviations |
|------|---------|---------------------|
| Dashboard | 90% | ~~window.location.href~~ fixed. Inline empty (no EmptyState composite for inbox empty — uses text div). |
| Templates | 92% | Error state inline (not ErrorState composite). Otherwise strong match. |
| Runs | 92% | Strong match. Tab pattern, filter, table, empty state all aligned. |
| RunDetail | 75% | DAG canvas replaces prototype's linear progress timeline. Approval cards navigate to Approvals page (prototype had inline panel). Audit link uses `<a>` not `<Link>`. |
| RunNew | 88% | Wizard pattern matches. FileDrop English label. Toggle switch custom-built (not shadcn). |
| Approvals | 88% | Approve button now uses `--accent` (fixed from `--status-ok`). Label/htmlFor still missing. |
| Sessions | 85% | EmptyState used. Session tile semantic tokens correct. Prototype has more detail in expanded view. |
| Settings | 82% | Density + reduce-motion now functional. Avatar section matches. Security badges use `--status-neutral-bg` correctly. |
| AuditTimeline | 82% | Timeline dot pattern matches. Error state inline. No event-type icon column (prototype has ✓✱✕). |
| Builder | 70% | Complex page — DAG canvas, agent config panel, step types. Prototype is simpler wireframe. `bg-white dark:bg-zinc-900` violation gone (now `bg-paper`). |
| AgentCatalog | 80% | No prototype exists — scored against general patterns. Card grid, search, filter. |
| Login | 95% | Clean match. SSO button conditional. Error display uses `text-destructive`. |
| Admin/* | 78% | No dedicated prototypes. Follow ShellCard + table pattern. ErrorState composite used. |

---

## Composite-state coverage matrix (8 states × N composites)

| Composite | default | hover | focus-visible | active | disabled | loading | error | empty | Notes |
|-----------|---------|-------|---------------|--------|----------|---------|-------|-------|-------|
| EmptyState | ✅ | N/A | N/A | N/A | N/A | N/A | N/A | ✅ (IS the empty state) | Display-only |
| LoadingSkeleton | ✅ | N/A | N/A | N/A | N/A | ✅ (IS loading) | N/A | N/A | Display-only |
| ErrorState | ✅ | N/A | ✅ (retry btn) | N/A | N/A | N/A | ✅ (IS error) | N/A | Display-only |
| ApprovalCard | ✅ | ✅ (Card) | ✅ (buttons) | N/A | ❌ Missing | ❌ Missing | N/A | N/A | No disabled/loading state when deciding |
| SwipeableApprovalCard | ✅ | ✅ (gesture) | ❌ Missing | ✅ (swipe) | ✅ (non-pending) | ❌ Missing | N/A | N/A | No keyboard focus-visible for swipe |
| SessionTile | ✅ | ✅ | ✅ (button) | N/A | N/A | N/A | N/A | N/A | OK — simple display |
| DiffView | ✅ | N/A | N/A | N/A | N/A | N/A | N/A | ✅ ("Không có thay đổi") | Display-only |
| Wizard | ✅ | N/A | ✅ (buttons) | N/A | ✅ (future steps) | ❌ Missing | N/A | N/A | No loading between steps |
| ProgressTimeline | ✅ | N/A | N/A | N/A | N/A | ✅ (running icon) | ✅ (failed icon) | ❌ Missing | No empty state for 0 steps |
| FileDrop | ✅ | ✅ (drag) | ✅ (label) | ✅ (drop) | ❌ Missing | ❌ Missing | ❌ Missing | N/A | No disabled/loading/error states |
| MappingMatcher | ✅ | ✅ (drag) | ✅ (sortable) | ✅ (drag) | N/A | N/A | N/A | ⚠️ console.warn | No visual empty state |
| NotificationCenter | ✅ | ✅ | ✅ (Sheet) | N/A | N/A | ❌ Missing | N/A | ✅ | No loading state while fetching |
| DatePicker | ✅ | ✅ | ✅ | N/A | ❌ Missing | N/A | N/A | N/A | No disabled prop |
| Combobox | ✅ | ✅ | ✅ | N/A | N/A | N/A | N/A | ✅ (emptyText) | OK |
| CommandPalette | ✅ | ✅ | ✅ | N/A | N/A | N/A | N/A | ✅ (no results) | OK |
| ConfirmDialog | ✅ | ✅ | ✅ (Dialog) | N/A | N/A | ❌ Missing | N/A | N/A | No loading state during confirm action |
| PageHeader | ✅ | N/A | N/A | N/A | N/A | N/A | N/A | N/A | Display-only |
| EventContextRow | ✅ | N/A | N/A | N/A | N/A | N/A | N/A | N/A | Display-only |
| ArtifactCard | ✅ | ✅ | ✅ (button) | N/A | N/A | ❌ Missing | ❌ Missing | N/A | No loading/error for download |

**Summary**: Interactive composites (ApprovalCard, FileDrop, ConfirmDialog) thiếu loading state phổ biến nhất. SwipeableApprovalCard thiếu keyboard focus-visible alternative cho gesture.

---

## Previous review (2026-05-19) — status check

| # | Issue | Status |
|---|-------|--------|
| Critical #1 | `--status-neutral-bg` undefined | ✅ **Fixed** — declared in both light + dark + @theme inline |
| Critical #2 | Raw Tailwind palette colors | ✅ **Fixed** — 0 violations from grep |
| Critical #3 | Dashboard `window.location.href` | ✅ **Fixed** — uses `navigate()` now |
| Critical #4 | `data-density` inert | ✅ **Fixed** — `PrefsProvider` + CSS rules |
| Critical #5 | `data-reduce-motion` inert | ✅ **Fixed** — `PrefsProvider` + CSS rules |
| Critical #6 | RunDetail S13 panels bloat | ⚠️ **Partially addressed** — refactored to DAG canvas + AgentDetailPanel slide-over. Cleaner but still complex. |
| Critical #7 | AppShell fake search input | ✅ **Fixed** — now a `<button>` styled as input |
| High #10 | Approvals label not wired | ❌ **Still outstanding** (V6) |
| High #11 | Approve button dark-mode contrast | ✅ **Fixed** — now uses `--accent` + `--accent-ink` |
| High #13 | Sessions row warning bg too loud | ✅ **Fixed** (not visible in current code) |
| High #14 | Sidebar Lock icon vs emoji | ✅ **Accepted** — lucide icons used consistently |
| High #16 | AuditTimeline no event-type icon | ❌ **Still outstanding** (design decision pending) |

---

## Refactor proposal — phasing

### Phase 1 (S — 1-2 days)
- V1: Declare `--s-*` tokens in `styles.css` (or document that Tailwind scale IS the scale)
- V2: Add focus trap to mobile sidebar
- V4: Fix inline transition in SwipeableApprovalCard
- V5: Replace inline error divs with `ErrorState` composite (Templates, AuditTimeline, RunDetail)
- V6: Wire `htmlFor`/`id` in Approvals form
- V7: Replace `<a href>` with `<Link>` in RunDetail audit link
- V12: Fix `as any` violations (define interfaces)

### Phase 2 (M — 3-5 days)
- V3: Audit all `transition-colors`/`duration-*` in custom code, replace with token-based timing
- V8: Migrate hardcoded Vietnamese in composites to i18n (11 files, 33 strings)
- V9-V11: English strings in MappingMatcher, FileDrop, ApprovalCard
- Composite state gaps: Add loading/disabled states to ApprovalCard, FileDrop, ConfirmDialog

### Phase 3 (L — ongoing)
- Prototype parity for RunDetail (75% → 90%)
- Builder token compliance (step-type colors → dark-mode aware)
- Storybook + visual regression CI

---

## Open questions

1. **Spacing tokens**: Convention §2 references `--s-*` tokens but production CSS doesn't declare them. Tailwind v4 utilities (`p-4` = 16px) serve the same purpose. Should we declare `--s-*` for parity with prototypes, or update the convention to say "use Tailwind spacing utilities"?
2. **`transition-colors` in shadcn primitives**: These use Tailwind's default timing, not our tokens. Since we can't modify shadcn files (DO NOT MODIFY rule), should we accept this or override via CSS layer?
3. **Builder step-type colors**: Currently in JS config. If dark-mode adaptation is needed, should these become CSS custom properties?
4. **EmptyState emoji vs lucide**: Current pattern uses emoji (`🔍`, `🔐`, `⚠️`). Should we standardize on lucide icons for cross-platform consistency?
5. **`tenant.tsx` swatch duplication**: Hex values duplicate CSS `--brand`. Accept or refactor to read from computed style?

---

## Files referenced

- `services/ui/src/styles.css`
- `services/ui/src/lib/prefs.tsx`
- `services/ui/src/lib/tenant.tsx`
- `services/ui/src/components/AppShell.tsx`
- `services/ui/src/components/UpdateBanner.tsx`
- `services/ui/src/components/ai/ChatSidebar.tsx`
- `services/ui/src/components/composite/SwipeableApprovalCard.tsx`
- `services/ui/src/components/composite/ApprovalCard.tsx`
- `services/ui/src/components/composite/EmptyState.tsx`
- `services/ui/src/components/composite/LoadingSkeleton.tsx`
- `services/ui/src/components/composite/ErrorState.tsx`
- `services/ui/src/components/composite/SessionTile.tsx`
- `services/ui/src/components/composite/Wizard.tsx`
- `services/ui/src/components/composite/DiffView.tsx`
- `services/ui/src/components/composite/MappingMatcher.tsx`
- `services/ui/src/components/composite/FileDrop.tsx`
- `services/ui/src/components/composite/ProgressTimeline.tsx`
- `services/ui/src/components/composite/NotificationCenter.tsx`
- `services/ui/src/components/composite/DatePicker.tsx`
- `services/ui/src/components/composite/CommandPalette.tsx`
- `services/ui/src/components/composite/ConfirmDialog.tsx`
- `services/ui/src/components/composite/EventContextRow.tsx`
- `services/ui/src/components/composite/PageHeader.tsx`
- `services/ui/src/components/composite/ArtifactCard.tsx`
- `services/ui/src/components/composite/AuditTimeline.tsx`
- `services/ui/src/components/composite/Combobox.tsx`
- `services/ui/src/components/ui/shell-card.tsx`
- `services/ui/src/components/ui/sheet.tsx`
- `services/ui/src/components/ui/dialog.tsx`
- `services/ui/src/components/ui/sidebar.tsx`
- `services/ui/src/pages-next/Dashboard.tsx`
- `services/ui/src/pages-next/Templates.tsx`
- `services/ui/src/pages-next/Runs.tsx`
- `services/ui/src/pages-next/RunDetail.tsx`
- `services/ui/src/pages-next/RunNew.tsx`
- `services/ui/src/pages-next/Approvals.tsx`
- `services/ui/src/pages-next/Sessions.tsx`
- `services/ui/src/pages-next/Settings.tsx`
- `services/ui/src/pages-next/AuditTimeline.tsx`
- `services/ui/src/pages-next/Builder.tsx`
- `services/ui/src/pages-next/AgentCatalog.tsx`
- `services/ui/src/pages-next/Login.tsx`
- `services/ui/src/pages-next/admin/*`
- `docs/prototypes/shared/tokens.css`
- `docs/prototypes/shared/app.css`
- `docs/conventions/ux-design-system.md`
- `docs/roadmap/decisions/0003-theming-contract.md`
- `docs/_review/ui-review-2026-05-19.md`
- `scripts/check-fe-tokens.mjs`
