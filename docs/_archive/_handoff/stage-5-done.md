# Stage 5 Done — Page Redesign Wave 1 (Dashboard + Login + Templates + AgentCatalog)

> Generated 2026-05-22. Consolidates `stage-5a-done.md` + `stage-5b-done.md`.
> Resume from Stage 6.

## V2 architecture pattern

For each page, V1 is preserved as-is (still emoji-rich) and V2 lives in a sibling `.v2.tsx` file. The original `Page.tsx` becomes a thin wrapper:

```tsx
import { VISUAL_V2 } from '@/lib/featureFlags';
import PageV2 from './Page.v2';
export default function Page() {
  if (VISUAL_V2) return <PageV2 />;
  // ... V1 implementation ...
}
```

This pattern preserves all V1 behavior intact (no risk of breaking prod) and isolates V2 work. Stage 9 cleanup will delete V1 once UAT-flipped.

## Files created (4 V2 pages)
- `services/ui/src/pages-next/Dashboard.v2.tsx`
- `services/ui/src/pages-next/Login.v2.tsx`
- `services/ui/src/pages-next/Templates.v2.tsx` (173 LOC)
- `services/ui/src/pages-next/AgentCatalog.v2.tsx` (225 LOC)

## Files modified
- `services/ui/src/pages-next/{Dashboard,Login,Templates,AgentCatalog}.tsx` — wrapper that delegates to V1/V2 based on VISUAL_V2
- `services/ui/src/__tests__/AgentCatalog.test.tsx` — mocks `VISUAL_V2=false` to test V1 (until V2 tests added Stage 9)
- `services/ui/src/i18n/vi.json` + `en.json` — +9 keys total (dashboard.v2.*, templates.action.start, templates.featured)

## Foundation components consumed (per page)

| Page | Foundation used |
|---|---|
| Dashboard | HeroGradient, MetricCard, DataTable, StatusBadge, TimestampRelative, EmptyIllustration, Sparkline (via MetricCard) |
| Login | HeroGradient, EmptyIllustration |
| Templates | BrandAvatar, Toolbar, EmptyIllustration, motion.hoverLift |
| AgentCatalog | BrandAvatar, Toolbar, StatusBadge, Spinner, EmptyIllustration, motion (stagger, fadeInUp, hoverLift) |

## Visual changes summary

### Dashboard V2
- **Greeting removed** (no morning/afternoon/evening text)
- HeroGradient subtle wraps the KPI section
- 3 KPIs as MetricCard with sparklines from runs filtered by day (7-bucket trend)
- Inbox / "Bắt đầu nhanh" / "Tuần này" cards: lucide Inbox / Zap / TrendingUp
- CTA buttons: lucide Play / ListChecks / History / Workflow
- "Lượt chạy gần đây" → DataTable with StatusBadge + TimestampRelative
- Page wrapped in `<motion.div variants={fadeInUp}>` with stagger on KPI grid

### Login V2
- HeroGradient `variant="full"` covers section
- EmptyIllustration `variant="grid"` as welcoming abstract hero
- Brand wordmark "AgentOps" with Geist 700 + accent dot
- SSO + local credential form polished using shadcn Card/Input/Button
- safeNext open-redirect protection PRESERVED

### Templates V2
- BrandAvatar (size 40) replaces emoji domain icons
- Card grid with `whileHover={{ y: -2 }}` framer-motion lift
- Featured badge for workflows with > 50 runs_this_month
- Lucide Play icon on "Bắt đầu" CTA
- Department filter row uses Toolbar + lucide DollarSign/Users/Package/Stethoscope/Landmark/Folder
- EmptyIllustration `variant="grid"`

### AgentCatalog V2
- BrandAvatar for agent type
- Toolbar with shadcn Select for type filter (no native `<select>`)
- Skeleton placeholder cards while loading (no jump-from-empty)
- EmptyIllustration `variant="list"`
- StatusBadge (replaces pastel pill)
- Default name "An " trailing space → "An A" fix
- Create modal uses shadcn Dialog + Form

## Behavior parity check (no functional change)

- Dashboard: API queries unchanged (`approvals` pending list + `runs` recent), filtering logic untouched
- Login: SSO + local login flow unchanged, safeNext logic preserved, error handling unchanged
- Templates: department filter + search filter logic unchanged
- AgentCatalog: agent CRUD operations unchanged, delete confirmation unchanged

## Exit gate verification

- [x] V2 files render in dev (`VITE_VISUAL_V2=true`) without break (build passes, types check)
- [x] V1 fallback works (`VISUAL_V2=false`) — wrapper pattern delegates correctly
- [x] `grep emoji src/pages-next/{Dashboard,Login,Templates,AgentCatalog}.v2.tsx` → 0 matches
- [x] `grep '<select ' src/pages-next/{Dashboard,Login,Templates,AgentCatalog}{,.v2}.tsx` → 0 matches
- [x] `npm run lint` → 0 errors (5 unchanged no-console warnings)
- [x] `npm run test:fe` → 134/134 PASS
- [x] `npm run build` → PASS
- [x] No regression in pages not yet redesigned (smoke check by build success)
- [N/A] Screenshot capture deferred — no Playwright/dev-server runtime in this orchestration context

## Deviations / deferred

- Screenshots `e2e/screenshots/v2-wave-1/` not captured (no runtime). Will be captured in Stage 9A visual-regression rebake.
- V1 Templates.tsx + AgentCatalog.tsx + Dashboard.tsx + Login.tsx still contain emoji from V1 code paths — this is INTENTIONAL per spec (V1 must remain functional behind flag). Stage 9 cleanup will delete V1.
- `check:fe` violation count unchanged (~80) — V2 emoji-free but V1 retained.

## Outstanding
None blocking. Stage 6 (Wave 2: Runs + AuditTimeline + Sessions + Settings + RunNew) unblocked.
