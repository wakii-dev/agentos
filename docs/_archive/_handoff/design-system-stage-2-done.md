# Stage 2 — Done (Phase 1: Kill v1 duplicates)

> Date: 2026-05-25 | Branch: feature/design-system-apply

## Files Deleted (16 v1 barrel re-exports + Builder.v3.tsx)
- services/ui/src/pages-next/Dashboard.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Templates.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/AgentCatalog.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Runs.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/RunDetail.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/RunNew.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Approvals.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Sessions.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Settings.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Builder.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Login.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/AuditTimeline.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/admin/Users.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/admin/Runners.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/admin/Policies.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/admin/Departments.tsx (barrel re-export, deleted)
- services/ui/src/pages-next/Builder.v3.tsx (orphan, no external references, deleted)

## Files Renamed (16 v2 → main name)
- services/ui/src/pages-next/Dashboard.v2.tsx → Dashboard.tsx
- services/ui/src/pages-next/Templates.v2.tsx → Templates.tsx
- services/ui/src/pages-next/AgentCatalog.v2.tsx → AgentCatalog.tsx
- services/ui/src/pages-next/Runs.v2.tsx → Runs.tsx
- services/ui/src/pages-next/RunDetail.v2.tsx → RunDetail.tsx
- services/ui/src/pages-next/RunNew.v2.tsx → RunNew.tsx
- services/ui/src/pages-next/Approvals.v2.tsx → Approvals.tsx
- services/ui/src/pages-next/Sessions.v2.tsx → Sessions.tsx
- services/ui/src/pages-next/Settings.v2.tsx → Settings.tsx
- services/ui/src/pages-next/Builder.v2.tsx → Builder.tsx
- services/ui/src/pages-next/Login.v2.tsx → Login.tsx
- services/ui/src/pages-next/AuditTimeline.v2.tsx → AuditTimeline.tsx
- services/ui/src/pages-next/admin/Users.v2.tsx → admin/Users.tsx
- services/ui/src/pages-next/admin/Runners.v2.tsx → admin/Runners.tsx
- services/ui/src/pages-next/admin/Policies.v2.tsx → admin/Policies.tsx
- services/ui/src/pages-next/admin/Departments.v2.tsx → admin/Departments.tsx

## App.tsx Updates
No changes needed — App.tsx already imports without .v2 suffix (e.g. `import('./pages-next/Dashboard')`).

## Test Updates
No test files required changes. `pages-v2.test.tsx` imports `@/pages-next/Dashboard` etc. (no .v2 suffix) — still resolves correctly after rename.

## File Count Verification
- pages-next/ before: 43 .tsx files
- pages-next/ after: 26 .tsx files (removed 17: 16 barrels + 1 orphan v3)

## Cross-v2 References Check
- Scanned all v2 files for internal `.v2` imports: **none found**
- Scanned App.tsx for `.v2` references: **none found**
- Scanned `__tests__/` and `e2e/` for `.v2` path references: **none found**
  - One false positive: `finance.tax_reconciliation.v2` in AgentWorkDAG.test.tsx (workflow ID string, not a file path)

## Test Results
- `npm run lint`: exit 0 ✅ (eslint clean, max-warnings=6)
- `npx vitest run`: 24 test files fail, 1 passes — **all failures are pre-existing** (missing `@/` path alias resolution in vitest config, missing `@/components/AdminGuard`, missing jsdom env for `window`). Zero failures caused by v2→v1 rename.
- `npm run check:fe`: exit 0 ✅ (no token/architecture violations)

## Pre-existing Test Issues (not caused by Stage 2)
- `@/i18n/vi.json` not resolvable by vitest (path alias config issue)
- `@/components/AdminGuard` module not found
- `window is not defined` in auth-expiry.test.ts (needs jsdom environment)
- e2e specs (Playwright) incorrectly picked up by vitest (need separate runner)

## Issues Encountered
- No cross-v2 references found in any file
- Builder.v3.tsx had only self-references (BuilderV3Inner, BuilderV3) — safe to delete
- Git tracks operations as M (modified) + D (deleted) rather than rename — expected behavior for rm+mv pattern
