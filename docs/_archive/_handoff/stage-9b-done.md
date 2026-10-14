# Stage 9B Done — Cleanup + Senior Review (Phase F)

> Generated: 2026-05-22T23:25+07:00

## Files Deleted

### Dead composites (8)
- `services/ui/src/components/composite/ArtifactCard.tsx`
- `services/ui/src/components/composite/Combobox.tsx`
- `services/ui/src/components/composite/LoadingSkeleton.tsx`
- `services/ui/src/components/composite/NotificationCenter.tsx`
- `services/ui/src/components/composite/NotificationPreferences.tsx`
- `services/ui/src/components/composite/ProgressTimeline.tsx`
- `services/ui/src/components/composite/SessionTile.tsx`
- `services/ui/src/components/composite/SwipeableApprovalCard.tsx`

### Dead composite tests (1)
- `services/ui/src/__tests__/ProgressTimeline.test.tsx`

### Offline UX (D3 — 3 files)
- `services/ui/src/hooks/useOfflineApprovals.ts`
- `services/ui/src/lib/offline-inbox.ts`
- `services/ui/src/__tests__/offline-inbox.test.ts`

### Unused shadcn primitive (1)
- `services/ui/src/components/ui/sidebar.tsx` (771 LOC, 23KB)

### V1 test files (2)
- `services/ui/src/__tests__/RunNew.next.test.tsx`
- `services/ui/src/__tests__/AgentCatalog.test.tsx`

### Prototype HTML files (11)
- `docs/prototypes/approvals.html`
- `docs/prototypes/audit.html`
- `docs/prototypes/builder.html`
- `docs/prototypes/index.html`
- `docs/prototypes/login.html`
- `docs/prototypes/run-detail.html`
- `docs/prototypes/run-new.html`
- `docs/prototypes/runs.html`
- `docs/prototypes/sessions.html`
- `docs/prototypes/settings.html`
- `docs/prototypes/templates.html`
- `docs/prototypes/.baseline.json`

### V1 page implementations (16 wrappers → 1-line re-exports)
All 16 wrapper files converted from full V1 implementations to:
```tsx
export { default } from './Page.v2';
```
- Dashboard.tsx, Login.tsx, Templates.tsx, AgentCatalog.tsx
- Runs.tsx, AuditTimeline.tsx, Sessions.tsx, Settings.tsx, RunNew.tsx
- RunDetail.tsx, Approvals.tsx, Builder.tsx
- admin/Users.tsx, admin/Runners.tsx, admin/Policies.tsx, admin/Departments.tsx

## Files Created

- `services/ui/src/lib/telemetry-init.ts` — Heavy OTel SDK (lazy-loaded)

## Files Modified

- `services/ui/src/lib/featureFlags.ts` — `VISUAL_V2 = import.meta.env.VITE_VISUAL_V2 !== 'false'`
- `services/ui/src/lib/telemetry.ts` — Lightweight facade with dynamic import()
- `services/ui/src/lib/telemetry.test.ts` — Updated for async initTelemetry
- `services/ui/src/styles.css` — Removed legacy class library + sidebar vars (531→325 LOC)
- `services/ui/src/i18n/vi.json` — Removed 80 unused keys (742→662)
- `services/ui/src/i18n/en.json` — Removed 80 unused keys (742→662)
- `services/ui/src/components/RunDetail/AgentWorkDAG.tsx` — dagre → @dagrejs/dagre
- `services/ui/src/hooks/useBuilderGraph.ts` — dagre → @dagrejs/dagre
- `services/ui/src/__tests__/Builder.test.ts` — Fixed import path for validateGraph
- `services/ui/.env.example` — VITE_VISUAL_V2=true documented
- `docs/conventions/frontend-architecture.md` — §1 (stack), §7 (state), §13 (visual ref)
- `scripts/check-prototype-coverage.mjs` — Deprecated (always exits 0)
- `services/ui/package.json` — +@dagrejs/dagre@3.0.0, -dagre, -@types/dagre

## Bundle Delta

| Metric | Stage 8 | Stage 9B | Delta |
|--------|---------|----------|-------|
| Main chunk (gzipped) | 199.50 kB | 162.56 kB | **-36.94 kB** |
| OTel chunk (new, lazy) | — | 34.89 kB | (only loaded when telemetry enabled) |

## i18n Keys Removed: 80

Categories: legacy dashboard KPIs, legacy run phases, legacy builder form fields,
audit.relative.* (replaced by common.relative.*), offline PWA, unused nav/common keys.

## Convention Updates Summary

- §1 Stack: Zustand marked "optional", react-hook-form marked "optional"
- §7 State Management: useState + CustomEvent acceptable for simple UI state; Zustand only when >3 components need shared state (revisit 2026-08-22). Form state: useState/useActionState/react-hook-form all acceptable.
- §13: Renamed "Prototype Contract" → "Visual Reference". Code is source of truth. HTML prototypes deprecated.

## Senior Review Verdict

**APPROVED** — `docs/_review/ui-ux-refactor-2026-05-22/senior-signoff.md`
- 0 P0/P1 findings
- 2 P2 (Dashboard chunk size, dagre chunk size) — deferred
- 1 P3 (no-console warnings) — not blocking

## Test Results

- **128/128 PASS** (23 test files)
- Tests removed: 6 (V1-specific tests for deleted code)
- Lint: 0 errors, 4 warnings

## Exit Gate Criteria

- [x] `find services/ui/src/components/composite -name '*.tsx'` → 14 files (was 22)
- [x] `find services/ui/src -name 'offline*' -o -name 'useOfflineApprovals*'` → 0 files
- [x] `find docs/prototypes -name '*.html'` → 0 files
- [x] `npm run test:fe` → 128 pass
- [x] `npm run lint` → 0 errors
- [x] `npm run build` → PASS, bundle reduced
- [x] Senior signoff created
- [x] Convention doc updated
- [x] Feature flag updated (always true unless VITE_VISUAL_V2=false)

## Outstanding Follow-ups

1. **Dashboard chunk optimization** — 86.89 kB gzipped. Consider lazy-loading heavy sub-components.
2. **dagre dynamic import** — 68 kB chunk. Already code-split but could be further optimized.
3. **Prod flag flip** — VITE_VISUAL_V2 defaults true; prod deployment pending UAT 1-week validation.
4. **D3 restore path** — If Q3 needs offline UX, restore from git history pre-this-commit.
5. **tokens.css sync** — `docs/prototypes/shared/tokens.css` kept (referenced by ADR-0003 + CI gate). Ensure it stays in sync with styles.css.

## Pre-deletion State

All deleted code is preserved in git history. For D3 (offline UX) restore:
- `git log --all -- services/ui/src/hooks/useOfflineApprovals.ts`
- Check out the file from the commit before this stage.
