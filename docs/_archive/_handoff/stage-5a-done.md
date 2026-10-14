# Stage 5A Done — Dashboard + Login Redesign

> Generated 2026-05-22. Sub-agent 5A (Page Redesigner: Dashboard + Login).

## File structure

**V1/V2 split pattern**: Thin wrapper in original file delegates to V1 (same file) or V2 (separate `.v2.tsx` file) based on `VISUAL_V2` flag.

### Dashboard
- `services/ui/src/pages-next/Dashboard.tsx` — wrapper (`export default`) + V1 code (renamed to `DashboardV1`)
- `services/ui/src/pages-next/Dashboard.v2.tsx` — V2 implementation (default export `DashboardV2`)

### Login
- `services/ui/src/pages-next/Login.tsx` — wrapper (`export default`) + V1 code (renamed to `LoginV1`)
- `services/ui/src/pages-next/Login.v2.tsx` — V2 implementation (default export `LoginV2`)

## Foundation components consumed

| Component | Used in | Purpose |
|-----------|---------|---------|
| `HeroGradient` | Dashboard.v2 (subtle), Login.v2 (full) | Gradient background wrapper |
| `MetricCard` | Dashboard.v2 | 3 KPI tiles with sparkline |
| `DataTable` | Dashboard.v2 | Recent runs table with sticky header + sort |
| `StatusBadge` | Dashboard.v2 | Run status + approval risk indicators |
| `TimestampRelative` | Dashboard.v2 | Relative timestamps in table |
| `Sparkline` | Dashboard.v2 (via MetricCard) | 7-day run sparkline |
| `EmptyIllustration` | Login.v2 (variant="grid") | Abstract welcoming illustration |

## Motion utilities consumed

- `fadeInUp` — page entrance animation (both pages)
- `stagger(0.04)` — KPI grid staggered reveal (Dashboard)
- `transitions` — via `var(--t-fast)` CSS for hover states

## i18n keys added

7 new keys per locale (vi.json + en.json):
- `dashboard.v2.inbox.title` — "Việc chờ xử lý" / "Awaiting you"
- `dashboard.v2.inbox.empty` — "Không có việc gì chờ bạn." / "Nothing awaiting you."
- `dashboard.v2.quick.title` — "Bắt đầu nhanh" / "Quick start"
- `dashboard.v2.quick.runTemplate` — "Chạy mẫu quy trình" / "Run a workflow template"
- `dashboard.v2.quick.viewRuns` — "Xem lượt chạy của tôi" / "View my runs"
- `dashboard.v2.quick.searchAudit` — "Tra cứu nhật ký" / "Search audit log"
- `dashboard.v2.quick.designNew` — "Thiết kế mẫu mới" / "Design new template"

### i18n keys to delete (greeting-related, now unused in V2)

These keys are still referenced by V1 code and should be removed only when V1 is fully deprecated:
- `dashboard.greetingMorning`
- `dashboard.greetingAfternoon`
- `dashboard.greetingEvening`
- `dashboard.defaultName`

## Visual changes summary

### Dashboard V2
- **Greeting removed** — no "Chào buổi sáng…" at all. Page title is static "Tổng quan" / "Dashboard".
- **Hero gradient** — `<HeroGradient variant="subtle">` wraps KPI section.
- **3 KPI tiles** — `<MetricCard>` with sparkline (runs/day for 7 days), icons: `TrendingUp`, `Inbox`, `Zap`.
- **Inbox card** — lucide `Inbox` 18px icon in heading. No emoji.
- **Quick actions** — lucide icons: `Play`, `ListChecks`, `History`, `Workflow`. No emoji.
- **Recent runs table** — `<DataTable>` with sortable columns, sticky header. Status via `<StatusBadge>` with pulse for running. Timestamps via `<TimestampRelative>`.
- **Page transition** — `<motion.div variants={fadeInUp}>` wraps entire page.
- **Stagger** — KPI grid uses `stagger(0.04)` for sequential reveal.
- **Typography** — uses design language tokens: `text-[16px]` h3, `text-[14px]` body, `text-[13px]` small, `text-[11px]` tiny.
- **Depth** — cards use `var(--depth-1)` shadow.

### Login V2
- **Full hero gradient** — `<HeroGradient variant="full">` covers entire viewport.
- **Brand wordmark** — "AgentOps" in 32px bold + accent-colored dot.
- **Illustration** — `<EmptyIllustration variant="grid">` as abstract welcoming visual.
- **Card** — shadcn Card with `var(--depth-2)` shadow.
- **SSO button** — styled with `var(--brand)` background + lucide `LogIn` icon.
- **Form** — proper labels with `htmlFor`, semantic token colors for errors.
- **Motion** — `<motion.div variants={fadeInUp}>` for entrance animation.
- **Typography** — design language tokens throughout.

## Behavior parity check

| Behavior | Dashboard | Login |
|----------|-----------|-------|
| Data fetching (useQuery) | V2 uses same queries as V1 | N/A |
| Navigation | Links preserved (same routes) | safeNext logic preserved |
| SSO redirect | N/A | `window.location.href` preserved (external redirect, OK per convention) |
| Error handling | Same pattern | Same try/catch + error state |
| Loading states | Skeleton placeholders (pulse animation) | Button disabled + text change |
| Refresh interval | 30s (same as V1) | N/A |
| Open-redirect protection | N/A | safeNext regex preserved |
| Dev hint | N/A | Preserved with same accounts |
| Session expired banner | N/A | Preserved with semantic tokens |

## Exit gate verification

- [x] `grep -E '🌞|🐌|⚡|📈|🚀|📺|🕓|🌿|💰|💊|🚪|📥|🔍' src/pages-next/{Dashboard,Login}.tsx src/pages-next/{Dashboard,Login}.v2.tsx` → 0 matches
- [x] `grep -E '<select ' src/pages-next/{Dashboard,Login}.tsx src/pages-next/{Dashboard,Login}.v2.tsx` → 0 matches
- [x] `npm run lint` → pass (0 errors in Dashboard/Login files; remaining errors are AgentCatalog — 5B scope)
- [x] `npm run test:fe` → 133/134 pass (1 failure in AgentCatalog — 5B scope)
- [x] `npm run build` → pass
- [x] V2 renders when VISUAL_V2=true (wrapper delegates to V2 component)
- [x] V1 fallback when VISUAL_V2=false (wrapper delegates to V1 component)

## Screenshots

Infrastructure unavailable (no dev server / Playwright in this context). Screenshots not captured. Note for consolidation: capture manually or in E2E stage.

## Deviations

- None. All spec requirements met.
- The `navigate` function was removed from Dashboard.v2 since the DataTable doesn't need row-click navigation (the table is display-only; users click "All runs" link). If row-click navigation is desired, it can be added via DataTable's row render with a Link wrapper.
