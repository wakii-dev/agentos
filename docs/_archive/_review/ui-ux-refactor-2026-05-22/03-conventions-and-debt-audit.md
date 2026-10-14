# FE Convention Compliance & Tech Debt Audit — 2026-05-22

## TL;DR + Violation Counts

| Severity | Count | Category |
|----------|-------|----------|
| **P0** | 0 | Raw Tailwind palette, `window.location.href` intra-app |
| **P1** | ~21 | `as any` (17), inline styles (24 occurrences / 11 files), missing label pairing (~12 selects), no explicit focus trap |
| **P2** | ~158 | Hardcoded Vietnamese (35), hardcoded English (10), unused i18n keys (113), dead code (8 components + 1 hook) |
| **P3** | ~6 | Naming (shadcn ui/ files — accepted), module-level camelCase exports (4) |

**Verdict**: Codebase đã clean ở P0 (nhờ `check-fe-tokens.mjs` gate). Tech debt tập trung ở P1 (type safety) và P2 (i18n gap + dead code). ESLint config thiếu `no-explicit-any` rule — đây là lỗ hổng enforcement lớn nhất.

---

## P0 — Hard Convention Violations

### C1. `window.location.href` cho intra-app navigation

- **Total**: 0 violations
- **Locations**: Chỉ có 1 occurrence hợp lệ (SSO redirect):
  - `pages-next/Login.tsx:42` — `window.location.href = '/api/auth/sso/entra';` → **EXEMPT** (SSO external redirect, đúng convention)
- **Status**: ✅ CLEAN

### C2. Raw Tailwind Palette

- **Total**: 0 violations
- **Verification**: grep `(bg|text|border|ring|from|to|via)-(red|green|blue|...)` → 0 matches
- **Status**: ✅ CLEAN — `check-fe-tokens.mjs` + ESLint `no-restricted-syntax` đang enforce hiệu quả

### C3. Component-level Tenant Override

- **Total**: 0 violations
- **Verification**: grep `tenant === '...'` → 0 matches. Theming qua CSS custom properties (`[data-tenant]`).
- **Status**: ✅ CLEAN

### C4. Removed `:focus-visible` Outline

- **Total**: 0 true violations
- **Analysis**: 29 occurrences `outline-none` / `focus:outline-none` — **tất cả** đều kèm `focus:ring-2` hoặc `focus-visible:ring-2` replacement.
  - `components/ui/` (shadcn): 14 — DO NOT MODIFY, all have ring replacement
  - Pages/components: 15 — all paired with `focus:ring-2 focus:ring-accent`
- **Status**: ✅ CLEAN

---

## P1 — Type Safety & Accessibility

### C5. `as any` Type Casts

- **Total**: 17 occurrences across 8 files
- **check-fe-tokens.mjs detected**: 4 (only checks `pages-next/` + `components/`)
- **Full list**:

| File | Line | Context |
|------|------|---------|
| `pages-next/Builder.tsx` | 284 | `(wf: any)` |
| `pages-next/Builder.tsx` | 287 | `(s: any, i: number)` |
| `pages-next/Builder.tsx` | 289 | `(a: any)` |
| `pages-next/Builder.tsx` | 345 | `(e: any)` |
| `pages-next/Builder.tsx` | 564 | `(agentsQuery.data as any[]).reduce((acc: Record<string, any[]>, a: any)` |
| `pages-next/Builder.tsx` | 572 | `(agents as any[]).map((a: any)` |
| `pages-next/RunNew.tsx` | 163 | `(data: any)` |
| `pages-next/RunNew.tsx` | 409 | `(f: any)` |
| `pages-next/Login.tsx` | 52 | `(err: any)` |
| `pages-next/admin/Policies.tsx` | 28 | `(data: any)` |
| `pages-next/AgentCatalog.tsx` | 50 | `(t: any)` |
| `pages-next/AgentCatalog.tsx` | 201 | `(selectedAgent as any).retry_policy` |
| `pages-next/AgentCatalog.tsx` | 204 | `as any` |
| `components/ai/ChatSidebar.tsx` | 54 | `(data: any)` |
| `__tests__/a11y-admin.test.tsx` | 46,61,75,89 | `let X: any` (test-only, lower priority) |
| `__tests__/offline-inbox.test.ts` | 7 | `(value: any)` (test-only) |

- **Top offender**: `Builder.tsx` (6 occurrences) — needs proper typing for workflow/agent data
- **Fix pattern**: Define interfaces in `types/`, type API responses in `lib/api.js` → `.ts` migration

### C6. `(api as any)` Casts

- **Total**: 0 occurrences
- **Status**: ✅ CLEAN

### C7. Raw `fetch()` in Page/Component

- **Total**: 0 violations
- **Locations**: `fetch()` only in:
  - `lib/api.js:34` — wrapper (correct)
  - `lib/offline-inbox.ts:156` — allowed per `check-fe-tokens.mjs` ALLOWED_FETCH_FILES
- **Status**: ✅ CLEAN

### C8. Inline Styles (`style={{...}}`)

- **Total**: 24 occurrences across 11 files
- **Analysis by justification**:

| Category | Count | Verdict |
|----------|-------|---------|
| Uses `var()` tokens (correct) | 14 | ✅ Acceptable — dynamic values via CSS vars |
| Dynamic computed values (transform, borderLeftColor from data) | 5 | ✅ Acceptable — cannot be static class |
| Layout-only (display, gap, padding) in BrowserView.jsx | 5 | ⚠️ Should migrate to Tailwind classes |

- **Files with questionable inline styles**:
  - `components/BrowserView.jsx:147-162` — 5 occurrences, all layout. Legacy JSX file, allowlisted.
  - `components/AppShell.tsx:237` — `style={{ background: meta.swatch }}` — dynamic swatch from data, acceptable.
  - `pages-next/Builder.tsx:147,551,582` — `borderLeftColor` from dynamic data, acceptable.
- **Verdict**: No P1 violations. BrowserView.jsx is P2 (legacy file, allowlisted).

### C9. Missing `htmlFor` / Label Pairing

- **Total**: ~12 form controls without proper label association
- **Locations**:

| File | Line | Element | Issue |
|------|------|---------|-------|
| `pages-next/Runs.tsx` | 163 | `<select>` (workflow filter) | No `id`, no `aria-label` |
| `pages-next/Runs.tsx` | 175 | `<select>` (date range) | No `id`, no `aria-label` |
| `pages-next/Runs.tsx` | 186 | `<input>` (search) | No `id`, no label (has placeholder only) |
| `pages-next/AuditTimeline.tsx` | 189 | `<select>` (event type) | Needs verification |
| `pages-next/AuditTimeline.tsx` | 201 | `<select>` (actor) | Needs verification |
| `pages-next/AgentCatalog.tsx` | 121 | `<select>` (type filter) | No label |
| `pages-next/admin/Users.tsx` | 77 | `<select>` (role) | Needs verification |
| `pages-next/Settings.tsx` | 271 | `<select>` (dev tools) | Needs verification |
| `pages-next/Sessions.tsx` | 393 | `<select>` | Needs verification |
| `pages-next/RunNew.tsx` | 325 | `<select>` (source system) | Needs verification |

- **Note**: Settings.tsx uses a `<Field label={...}>` wrapper component that may provide association — needs runtime verification.
- **Fix pattern**: Add `id` to each control + `<Label htmlFor>` or `aria-label`

### C10. Icon-only Buttons without `aria-label`

- **Total**: 1 potential violation
- **Locations**:
  - `pages-next/Templates.tsx:253` — clone button has `title` but no `aria-label`. `title` is NOT sufficient for screen readers.
  - `components/ui/sidebar.tsx:281` — shadcn internal, DO NOT MODIFY
- **Note**: Most icon buttons in codebase DO have `aria-label` (59 total `aria-label` across 29 files). Good coverage overall.

### C11. Focus Trap in Modal/Drawer

- **Total**: 0 explicit focus trap implementations
- **Mitigation**: All modals use Radix UI `Dialog` / `Sheet` primitives which provide **built-in focus trap** via `@radix-ui/react-focus-scope`.
- **Verification**: No custom `focus-trap` library needed — Radix handles it.
- **Status**: ✅ CLEAN (Radix provides focus trap natively)

---

## P2 — i18n Gap & Duplication

### C12. Hardcoded Vietnamese Strings (not through intl)

- **Total**: 35 occurrences across 16 files
- **Allowlisted**: 29 (in `check-fe-tokens.mjs` allowlist, expires 2026-08-22)
- **Non-allowlisted** (new or missed):

| File | Count | Examples |
|------|-------|---------|
| `components/composite/EventContextRow.tsx` | 5 | "Địa chỉ IP", "Trình duyệt", "Hệ điều hành", "User-Agent gốc", aria-label |
| `components/composite/ArtifactCard.tsx` | 1 | "Tải" (download button text) |
| `components/composite/AuditTimeline.tsx` | 1 | "Không có sự kiện." |
| `components/composite/Wizard.tsx` | 1 | aria-label "Tiến trình" |
| `components/composite/SessionTile.tsx` | 1 | aria-label "Phiên..." |
| `pages-next/Settings.tsx` | 1 | "Tiếng Việt (mặc định)" in `<option>` |

### C13. Hardcoded English Strings (not through intl)

- **Total**: 10 occurrences across 3 files
- **Locations**:

| File | Line | String |
|------|------|--------|
| `components/schedule/ScheduleSection.tsx` | 56 | "Cron Expression" |
| `components/schedule/ScheduleSection.tsx` | 58 | "Timezone" |
| `components/schedule/ScheduleSection.tsx` | 78 | "Cron" |
| `components/schedule/ScheduleSection.tsx` | 80 | "Timezone" |
| `components/agents/RetryPolicyFields.tsx` | 21 | "Max Attempts" |
| `components/agents/RetryPolicyFields.tsx` | 25 | "Backoff Coefficient" |
| `components/agents/RetryPolicyFields.tsx` | 29 | "Initial Interval (s)" |
| `components/agents/RetryPolicyFields.tsx` | 33 | "Max Interval (s)" |
| `components/composite/ApprovalCard.tsx` | 56 | "Approve" |
| `components/composite/ApprovalCard.tsx` | 57 | "Reject" |

### C14. i18n Key Sync (vi.json ↔ en.json)

- **Total**: 0 mismatches
- **Status**: ✅ CLEAN — both files have identical key sets

### C15. Unused i18n Keys

- **Total**: 113 keys defined in `vi.json`/`en.json` but never referenced in source
- **Top categories** (sampled):
  - `app.title`, `pwa.offlineReady` — app-level
  - `nav.*` — navigation labels (11 keys)
  - `templates.comingSoon.*`, `templates.openRun`, `templates.department` — removed features
  - `runs.tab.*` — tab labels for removed tab UI
  - `dashboard.kpi.*`, `dashboard.inbox.*` — dashboard sections not yet implemented
  - `run.phase.*`, `run.steps`, `run.timeline`, `run.tabs.*` — old RunDetail tab structure (deleted)
  - `approvals.detail.*` — old approval detail panel
- **Impact**: Dead weight in bundle, confusing for translators
- **Fix**: Audit + remove unused keys, or mark as "reserved for future"

### C16. Duplicated Utility

- **Total**: 0 violations
- **Analysis**: `formatTime`, `formatDuration`, `formatDate`, `STATUS_META` are all defined ONCE in canonical locations (`lib/format.ts`, `lib/runStatus.ts`) and imported correctly everywhere.
- **Status**: ✅ CLEAN

### C17. Modifying `components/ui/*.tsx`

- **Total**: 0 violations detected
- **Note**: `components/ui/shell-card.tsx` is custom (not shadcn-generated) but lives in `ui/` — consider moving to `composite/`.

### C18. Dead Code — Unused Components

- **Total**: 8 composite components not imported in production code

| Component | Has Test? | Verdict |
|-----------|-----------|---------|
| `composite/ArtifactCard.tsx` | ❌ | Dead — remove or wire |
| `composite/Combobox.tsx` | ❌ | Dead — remove or wire |
| `composite/LoadingSkeleton.tsx` | ❌ | Dead — remove or wire |
| `composite/NotificationCenter.tsx` | ❌ | Dead — remove or wire |
| `composite/NotificationPreferences.tsx` | ❌ | Dead — remove or wire |
| `composite/ProgressTimeline.tsx` | ✅ (test exists) | Dead — test exists but component unused |
| `composite/SessionTile.tsx` | ❌ | Dead — remove or wire |
| `composite/SwipeableApprovalCard.tsx` | ❌ | Dead — remove or wire |

### C19. Dead Code — Unused Hook

- **Total**: 1 hook

| Hook | Used in prod? | Has Test? |
|------|---------------|-----------|
| `hooks/useOfflineApprovals.ts` | ❌ | ✅ | 

- Note: `useAgentWork`, `useBuilderRBAC`, `useSSE`, `use-mobile` ARE used in production code.

---

## P3 — Style / Naming

### C20. Naming Convention Violations

- **Component files (non-ui/)**: ✅ All PascalCase — 0 violations
- **Hook files**: ✅ All `use` prefix — 0 violations
  - `use-mobile.tsx` uses kebab-case (shadcn convention) — acceptable
- **`components/ui/` files**: All lowercase (shadcn convention) — NOT a violation per "DO NOT MODIFY" rule

### C21. Module-level Exports Not UPPER_SNAKE_CASE

- **Total**: 4 (low severity — these are singleton instances, not constants)

| File | Export | Type |
|------|--------|------|
| `lib/telemetry.ts:262` | `export const telemetry = {...}` | Singleton object |
| `lib/queryClient.ts:3` | `export const queryClient = new QueryClient(...)` | Singleton instance |
| `lib/pwa-virtual.ts:39` | `export const useRegisterSWSafe = ...` | Hook alias |
| `lib/offline-inbox.ts:227` | `export const asyncStoragePersister = ...` | Singleton instance |

- **Verdict**: These are object instances, not primitive constants. Convention §10 says "Constant module-level: UPPER_SNAKE_CASE" — but industry standard is UPPER_SNAKE for primitive constants only. **Acceptable deviation**, no action needed.

---

## Type Safety Deep Dive

### C22. `.js`/`.jsx` Files in `src/`

- **Total**: 2 files

| File | Lines | JSDoc? | Priority |
|------|-------|--------|----------|
| `lib/api.js` | 180 | Partial (some methods have `@param`/`@returns`, many don't) | **HIGH** — central API layer, should be `.ts` |
| `components/BrowserView.jsx` | ~200 | ❌ None | MEDIUM — legacy iframe viewer |

- **`lib/api.js` analysis**:
  - 50+ methods, only ~8 have JSDoc type annotations
  - No return type inference for consumers
  - Forces `as any` casts in pages that consume untyped responses
  - **Root cause** of most P1 `as any` violations in Builder.tsx, AgentCatalog.tsx

### C23. tsconfig Strictness

- `strict: true` ✅
- `noImplicitAny`: implied by `strict: true` ✅
- `strictNullChecks`: implied by `strict: true` ✅
- `allowJs: true` — allows `.js` files to bypass type checking ⚠️
- **Gap**: `allowJs: true` means `api.js` gets no type checking at all

---

## ESLint Config Strictness

### Current Rules (`services/ui/eslint.config.js`)

| Rule | Status | Coverage |
|------|--------|----------|
| `no-restricted-syntax` (raw Tailwind palette) | ✅ Active | Catches palette in string literals |
| `no-restricted-syntax` (window.location.href) | ✅ Active | Catches intra-app navigation |
| `no-restricted-globals` (__dirname) | ✅ Active | Minor |
| `@typescript-eslint/no-explicit-any` | ❌ **MISSING** | Not enforced |
| `no-restricted-imports` (raw fetch) | ❌ **MISSING** | Only caught by `check-fe-tokens.mjs` |
| `react/jsx-no-literals` (i18n) | ❌ **MISSING** | Only manual review |
| `jsx-a11y/*` rules | ❌ **MISSING** | No a11y ESLint plugin |

### Gaps

1. **No `@typescript-eslint/no-explicit-any`** — biggest gap. 17 `any` usages slip through.
2. **No `eslint-plugin-jsx-a11y`** — label pairing, aria-label checks not automated.
3. **No i18n lint rule** — hardcoded strings only caught by `check-fe-tokens.mjs` (Vietnamese diacritics only, misses English).
4. **Parser only** — `@typescript-eslint/parser` imported but no `@typescript-eslint/eslint-plugin` rules beyond `no-restricted-syntax`.

---

## Pre-done Gate Scripts

### `scripts/check-fe-tokens.mjs`

- **Coverage**: Excellent — checks palette, location.href, raw fetch, `as any`, hex literals, inline style colors, Vietnamese diacritics
- **Allowlist**: 11 entries, all valid, all expire 2026-08-22 (90 days from now)
- **Current violations detected**: 4 (`as-any-in-restricted` in AgentCatalog + Builder)
- **Gap**: Does NOT check hardcoded English strings

### `scripts/check-prototype-coverage.mjs`

- **Coverage**: 12/12 pages mapped (AgentCatalog marked "unmapped" but has no prototype — acceptable for new page)
- **Status**: Always exits 0 (warn-only, non-blocking)
- **Gap**: Does not verify visual fidelity, only file existence

### Allowlist (`scripts/.fe-checks-allowlist.json`)

- **Entries**: 11
- **All justified**: Pre-existing Vietnamese strings pending i18n migration
- **All have ADR ref**: `ADR-style-p2p3`
- **All expire**: 2026-08-22 (67 days from now)
- **No unjustified exceptions**

---

## Test Gap

### Pages Without Dedicated Tests

| Page | Size (bytes) | Has Test? | Has a11y (jest-axe)? |
|------|-------------|-----------|---------------------|
| `Runs.tsx` | 12,365 | ❌ | ❌ |
| `Dashboard.tsx` | 13,296 | ❌ | ❌ |
| `Approvals.tsx` | 22,345 | ❌ | ❌ |
| `Sessions.tsx` | 17,474 | ❌ | ❌ |
| `Settings.tsx` | 13,960 | ❌ | ❌ |
| `Templates.tsx` | 9,583 | ❌ | ❌ |
| `AuditTimeline.tsx` | 15,421 | ❌ | ❌ |

- **Pages WITH tests**: Login, RunNew, RunDetail (via sub-components), Builder (RBAC hook), AgentCatalog, admin/* (a11y)
- **jest-axe coverage**: Only `a11y-admin.test.tsx` (4 admin pages). No a11y tests for main pages.

### Visual Regression / Snapshot

- **Snapshot tests**: 0 (no `toMatchSnapshot` calls)
- **E2E (Playwright)**: 1 spec file (`e2e/parity-pass-1.spec.ts`) — exists but minimal
- **Screenshot tests**: `e2e/screenshots/` directory exists

### Missing Test Categories

1. **7 major pages** have no unit/component test
2. **No jest-axe assertions** for main pages (only admin)
3. **No snapshot/visual regression** tests
4. **Composite components**: Only 5/21 have tests (FileDrop, MappingMatcher, ProgressTimeline, CommandPalette, ApprovalCard)

---

## Accessibility Summary

| Requirement | Status | Detail |
|-------------|--------|--------|
| Skip-to-content | ✅ | `App.tsx:104` — `<a href="#main-content">` |
| Focus trap (modals) | ✅ | Radix Dialog/Sheet provides native focus trap |
| `aria-label` on icon buttons | ⚠️ | 1 missing (Templates clone button) |
| `htmlFor` label pairing | ⚠️ | ~12 selects/inputs without proper association |
| Touch targets ≥44px | ✅ | Checked — buttons use `min-h-[44px]` where needed |
| `tabIndex={-1}` abuse | ✅ | 3 occurrences, all on `#main-content` (correct for skip-link target) |
| Color contrast | ✅ | Semantic tokens designed for 4.5:1 ratio |
| Reduce motion | ✅ | `data-reduce-motion` support in styles.css |

---

## Stats Summary Table

| Category | Count | Files Affected | Severity | Enforcement |
|----------|-------|----------------|----------|-------------|
| Raw Tailwind palette | 0 | 0 | P0 | ESLint + check-fe-tokens ✅ |
| window.location.href | 0 | 0 | P0 | ESLint + check-fe-tokens ✅ |
| `as any` casts | 17 | 8 | P1 | check-fe-tokens (partial) ⚠️ |
| Missing label/aria | ~12 | 6 | P1 | None ❌ |
| Inline styles | 24 | 11 | P2 | check-fe-tokens (partial) |
| Hardcoded Vietnamese | 35 | 16 | P2 | check-fe-tokens ⚠️ |
| Hardcoded English | 10 | 3 | P2 | None ❌ |
| Unused i18n keys | 113 | 2 (json) | P2 | None ❌ |
| Dead components | 8 | 8 | P2 | None ❌ |
| Dead hook | 1 | 1 | P2 | None ❌ |
| `.js` files (untyped) | 2 | 2 | P1 | None ❌ |
| Pages without tests | 7 | 7 | P2 | None ❌ |
| Pages without a11y test | 12 | 12 | P2 | None ❌ |

---

## Refactor Proposal — Phasing (Gate by ESLint + Check Scripts)

### Phase 1: ESLint Hardening (1–2 days, immediate gate)

1. Add `@typescript-eslint/eslint-plugin` + enable `no-explicit-any` as **warn** (then error after Phase 2)
2. Add `eslint-plugin-jsx-a11y` — enable `label-has-associated-control`, `aria-props`
3. Add custom rule or extend `no-restricted-syntax` for raw `fetch()` in pages/components
4. Update `check-fe-tokens.mjs` to also detect hardcoded English strings

### Phase 2: Type Safety (3–5 days)

1. **Migrate `lib/api.js` → `lib/api.ts`** — define response types, remove need for `as any` downstream
2. Fix all 17 `as any` occurrences (most will auto-resolve after api.ts migration)
3. Migrate `components/BrowserView.jsx` → `.tsx`
4. Set `allowJs: false` in tsconfig after migrations

### Phase 3: i18n Completion (2–3 days)

1. Extract 35 hardcoded Vietnamese + 10 hardcoded English strings to i18n keys
2. Audit + remove 113 unused i18n keys
3. Add i18n lint rule to prevent regression

### Phase 4: Dead Code Cleanup (1 day)

1. Remove 8 unused composite components (or wire them if planned for use)
2. Remove `useOfflineApprovals` hook (or wire to Approvals page if offline support planned)
3. Tree-shake unused i18n keys

### Phase 5: Test Coverage (3–5 days)

1. Add component tests for 7 untested pages (render + basic interaction)
2. Add jest-axe assertions to all page tests
3. Add snapshot tests for critical UI states
4. Expand E2E coverage beyond `parity-pass-1.spec.ts`

### Phase 6: a11y Fixes (1–2 days)

1. Add `aria-label` or `id` + `<Label htmlFor>` to ~12 unlabeled form controls
2. Add `aria-label` to Templates clone button
3. Verify with automated axe scan

---

## Files Referenced

- `services/ui/eslint.config.js` — ESLint configuration
- `services/ui/tsconfig.json` — TypeScript configuration
- `services/ui/src/lib/api.js` — Central API wrapper (untyped)
- `services/ui/src/i18n/vi.json` / `en.json` — i18n locale files
- `scripts/check-fe-tokens.mjs` — FE governance gate script
- `scripts/check-prototype-coverage.mjs` — Prototype coverage checker
- `scripts/.fe-checks-allowlist.json` — Allowlist for known violations
- `docs/conventions/frontend-architecture.md` — Canonical FE convention (§14 anti-patterns)
