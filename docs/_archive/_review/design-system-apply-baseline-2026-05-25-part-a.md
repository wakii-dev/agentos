# Design System Apply — Baseline Audit Part A (Basic)

> Stage 1 / Agent 1 output — D0.1 to D0.4
> Date: 2026-05-25

## D0.1 — App.tsx Import Direction Map

All 16 base files (`{Name}.tsx`) are **barrel re-exports** pointing to their `.v2` counterpart. App.tsx lazy-imports the base file (e.g. `import('./pages-next/Dashboard')`), which resolves to the `.v2` implementation via `export { default } from './{Name}.v2'`.

| Page | App.tsx imports | v1 path | v2 path | Decision |
|---|---|---|---|---|
| Dashboard | v2 (via barrel) | pages-next/Dashboard.tsx (barrel) | pages-next/Dashboard.v2.tsx | Delete barrel + rename v2 → Dashboard.tsx |
| Templates | v2 (via barrel) | pages-next/Templates.tsx (barrel) | pages-next/Templates.v2.tsx | Delete barrel + rename v2 → Templates.tsx |
| AgentCatalog | v2 (via barrel) | pages-next/AgentCatalog.tsx (barrel) | pages-next/AgentCatalog.v2.tsx | Delete barrel + rename v2 → AgentCatalog.tsx |
| Runs | v2 (via barrel) | pages-next/Runs.tsx (barrel) | pages-next/Runs.v2.tsx | Delete barrel + rename v2 → Runs.tsx |
| RunDetail | v2 (via barrel) | pages-next/RunDetail.tsx (barrel) | pages-next/RunDetail.v2.tsx | Delete barrel + rename v2 → RunDetail.tsx |
| RunNew | v2 (via barrel) | pages-next/RunNew.tsx (barrel) | pages-next/RunNew.v2.tsx | Delete barrel + rename v2 → RunNew.tsx |
| Approvals | v2 (via barrel) | pages-next/Approvals.tsx (barrel) | pages-next/Approvals.v2.tsx | Delete barrel + rename v2 → Approvals.tsx |
| Sessions | v2 (via barrel) | pages-next/Sessions.tsx (barrel) | pages-next/Sessions.v2.tsx | Delete barrel + rename v2 → Sessions.tsx |
| Settings | v2 (via barrel) | pages-next/Settings.tsx (barrel) | pages-next/Settings.v2.tsx | Delete barrel + rename v2 → Settings.tsx |
| Builder | v2 (via barrel) | pages-next/Builder.tsx (barrel) | pages-next/Builder.v2.tsx | Delete barrel + rename v2 → Builder.tsx (note: Builder.v3.tsx also exists, unused) |
| Login | v2 (via barrel) | pages-next/Login.tsx (barrel) | pages-next/Login.v2.tsx | Delete barrel + rename v2 → Login.tsx |
| AuditTimeline | v2 (via barrel) | pages-next/AuditTimeline.tsx (barrel) | pages-next/AuditTimeline.v2.tsx | Delete barrel + rename v2 → AuditTimeline.tsx |
| Users (admin) | v2 (via barrel) | pages-next/admin/Users.tsx (barrel) | pages-next/admin/Users.v2.tsx | Delete barrel + rename v2 → Users.tsx |
| Runners (admin) | v2 (via barrel) | pages-next/admin/Runners.tsx (barrel) | pages-next/admin/Runners.v2.tsx | Delete barrel + rename v2 → Runners.tsx |
| Policies (admin) | v2 (via barrel) | pages-next/admin/Policies.tsx (barrel) | pages-next/admin/Policies.v2.tsx | Delete barrel + rename v2 → Policies.tsx |
| Departments (admin) | v2 (via barrel) | pages-next/admin/Departments.tsx (barrel) | pages-next/admin/Departments.v2.tsx | Delete barrel + rename v2 → Departments.tsx |

**Summary:** All 16 pages already route through v2. The barrel files are trivial re-exports (~40 bytes each). Decision for all: delete barrel, rename `.v2.tsx` → `.tsx`. Also delete orphan `Builder.v3.tsx`.

## D0.2 — check:fe Baseline

**Command:** `npm run check:fe` (= `lint` + `check:tokens` + `check:proto`)

| Check | Result |
|---|---|
| Exit code | **0** (PASS) |
| ESLint (`--max-warnings=6`) | PASS — 0 errors, ≤6 warnings (no output = clean) |
| check:tokens | PASS — 0 violations (15 allowlisted INFO findings, all `vietnamese-diacritic-in-jsx` with ADR expiry 2026-08-22) |
| check:proto | DEPRECATED — HTML prototypes removed 2026-05-22 |

**Errors:** 0
**Warnings:** ≤6 (within threshold, no details printed)
**Token violations:** 0 (15 allowlisted, not counted)
**Raw Tailwind palette (P0):** 0 occurrences (grep for `bg-green-`, `bg-blue-`, `text-red-`, etc. = empty)

**Top violation types:** None — baseline is clean.

## D0.3 — Legacy CSS Class Grep

| Class | Count | Files |
|---|---|---|
| `page-container` | 5 | marketplace/ListingDetail.tsx, marketplace/Marketplace.tsx, marketplace/MyInstalls.tsx, marketplace/PublisherPortal.tsx, admin/DomainPacks.tsx |
| `text-heading-lg` | 5 | marketplace/ListingDetail.tsx, marketplace/Marketplace.tsx, marketplace/MyInstalls.tsx, marketplace/PublisherPortal.tsx, admin/DomainPacks.tsx |
| `text-heading-md` | 7 | marketplace/ListingDetail.tsx (1), marketplace/Marketplace.tsx (3), marketplace/PublisherPortal.tsx (1), admin/DomainPacks.tsx (2) |
| `input-field` | 2 | marketplace/Marketplace.tsx (2) |
| `gap-md` | 1 | marketplace/Marketplace.tsx |
| `mb-lg` | 1 | marketplace/Marketplace.tsx |
| `wizard-header` | 1 | onboarding/OnboardingWizard.tsx |
| `step-list` | 1 | onboarding/OnboardingWizard.tsx |
| `gap-lg` | 0 | — |
| `mb-md` | 0 | — |
| `p-md` | 0 | — |
| `p-lg` | 0 | — |

**Total legacy class usages: 23**

**Concentration:** All legacy classes are in 3 areas:
1. `marketplace/` (4 files) — 19 usages
2. `onboarding/OnboardingWizard.tsx` — 2 usages
3. `admin/DomainPacks.tsx` — 2 usages (note: DomainPacks is NOT routed in App.tsx)

**Note:** The 16 main v2 pages and 4 admin v2 pages have **zero** legacy class usage. Legacy classes only remain in unrouted/secondary pages (marketplace, onboarding, DomainPacks).

## D0.4 — Tenant Theme Verification

### Light Mode (`:root` / `[data-tenant="..."]`)

| Tenant | `--brand` | `--brand-ink` | `--brand-soft` |
|---|---|---|---|
| FRT (default) | `#0F172A` | `#ffffff` | `#e2e8f0` |
| fptshop | `#F37021` | `#ffffff` | `#fff1e6` |
| longchau | `#0066B3` | `#ffffff` | `#e6f0fa` |

### Dark Mode (`[data-theme="dark"][data-tenant="..."]`)

| Tenant | `--brand` | `--brand-ink` | `--brand-soft` |
|---|---|---|---|
| FRT | `#e2e8f0` | `#0F172A` | `#1e293b` |
| fptshop | `#fb923c` | `#1c1c1e` | `#2a1810` |
| longchau | `#60a5fa` | `#1c1c1e` | `#0d1c2e` |

**Status:** ✅ All 3 tenants have complete light + dark overrides for `--brand`, `--brand-ink`, `--brand-soft`. No missing overrides.

**Additional tokens verified:**
- `--accent`, `--accent-soft`, `--accent-ink` — defined globally (not per-tenant), shared across all tenants
- Dark mode inverts brand correctly (light text on dark bg → dark text on light bg)
- `color-scheme: light dark` set on `:root` for FRT default
