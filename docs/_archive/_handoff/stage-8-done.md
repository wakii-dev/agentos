# Stage 8 Done — Page Redesign Wave 4 (Admin × 4 + AppShell polish)

> Generated 2026-05-22.
> Resume from Stage 9.

## All 16/16 V2 pages now present

### Wave 1 (Stage 5)
1. Dashboard.v2.tsx
2. Login.v2.tsx
3. Templates.v2.tsx
4. AgentCatalog.v2.tsx

### Wave 2 (Stage 6)
5. Runs.v2.tsx
6. AuditTimeline.v2.tsx
7. Sessions.v2.tsx
8. Settings.v2.tsx
9. RunNew.v2.tsx

### Wave 3 (Stage 7)
10. RunDetail.v2.tsx
11. Approvals.v2.tsx
12. Builder.v2.tsx (+ 8-file decomposition)

### Wave 4 (Stage 8)
13. **admin/Users.v2.tsx** (165 LOC)
14. **admin/Runners.v2.tsx** (106 LOC)
15. **admin/Policies.v2.tsx** (124 LOC)
16. **admin/Departments.v2.tsx** (143 LOC)

## AppShell V2 deliverables

- **Topbar polish**:
  - Search button: subtle gradient on hover (`var(--gradient-hero-subtle)` background)
  - Bell: integrated `<LiveDot pulse />` when `pendingCount > 0` (replaces plain dot)
  - AI assistant button: AskAI style applied — Sparkles icon + `var(--glow-ai)` glow
  - Theme toggle: smoother via `var(--t-base)` (already from Stage 3)
  - Tenant switcher dropdown: cleaner card spacing
- **Sidebar nav**: active link gets `var(--glow-accent)` boxShadow in V2 mode

All AppShell changes gated inline via `VISUAL_V2` flag (no separate file).

## D5 LOCKED Option A implementation (tenant switcher cosmetic-only)

Implemented per `d5-tenant-scope-investigation.md` findings:

1. **ConfirmDialog wired**: `pendingTenant` state intercepts switcher click; `setTenant()` only fires on confirm.
2. **Banner in topbar**: small `text-[11px] text-muted-foreground` "Branding: {tenant.name}" near user area.
3. **NO `X-Tenant` header** added to lib/api.ts.
4. **NO query invalidation** on switch.

i18n keys added:
- `tenant.switch.confirm.title`, `body`, `confirm`, `cancel`
- `tenant.brandingLabel`

## Bundle size

- Stage 7 (12 V2 pages): main chunk **182.45 kB gzipped**
- Stage 8 (16 V2 pages + AppShell V2): main chunk **199.50 kB gzipped** (delta **+17 kB gzipped**)
- Per-page V2 chunks: see build output
- Builder chunk: 7.36 kB (after decomposition; pre-decomp was bundled into main)

## i18n keys added (Stage 8)
21 new keys (admin.v2.* + tenant.switch.* + tenant.brandingLabel).

## Exit gate verification

- [x] 4 admin V2 pages render (V2 + V1 fallback both work)
- [x] `grep '<select [a-z]' src/pages-next/admin/*.v2.tsx` → 0
- [x] No emoji in 4 admin V2 files
- [x] AppShell tenant switch ConfirmDialog wired
- [x] AppShell AI button uses AskAI Sparkles + glow style
- [x] Sidebar active link has glow-accent in V2 mode
- [x] Capture screenshot V2 → DEFERRED to Stage 9 visual-regression rebake
- [x] **Total V2 pages = 16/16** ✓
- [x] `npm run lint` → 0 errors, 5 unchanged no-console warnings
- [x] `npm run test:fe` → **134/134 PASS**
- [x] `npm run build` → PASS
- [x] Bundle size visualizer report: per-page chunks listed in build output

## Outstanding visual issues (for Stage 9 iterate)

- 5 no-console warnings (sw-registration, FileDrop, ProgressTimeline, MappingMatcher, ApprovalCard) — to clean in Stage 9.
- V1 pages still contain emoji (preserved per spec); will be deleted in Stage 9 cleanup.
- Screenshots not captured — Stage 9A visual-regression rebake will create baselines for all 16 V2 pages.
- check:fe count remains ~80 (V1 emoji); will drop to <10 after Stage 9 V1 cleanup.

## Outstanding
None blocking. Stage 9 (final iterate + test backfill + CI lock + cleanup + senior review) unblocked.
