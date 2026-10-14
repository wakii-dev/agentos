# ADR-0003 — Theming contract: `data-theme` × `data-tenant` × semantic tokens

**Status:** Accepted (auto-locked)
**Auto-lock rationale:** Single decision-maker (vendor.01@frt.vn) + audit-based: the shadcn token bridge + multi-tenant brand layer ships at SHA `6a8895b` (`feat(fe): architecture alignment`) in `services/ui/src/styles.css` and is mirrored in `docs/prototypes/shared/tokens.css`. Theme toggle (`lib/theme.tsx`) and tenant resolver (`lib/tenant.tsx`) already drive `<html>` attributes at runtime. This ADR codifies the de-facto implementation; no alternative considered because the system works and the prototypes + production CSS are already consistent.
**PM revisit deadline:** 2026-06-19 (30 days from 2026-05-20)
**Date:** 2026-05-20
**Decider:** vendor.01@frt.vn
**Affected pillars / streams:** Pillar 03 (FE/UX — S13 E1, MA-5 UI Polish, FE Architecture) · run-new-ux-fix
**Related plan(s):** `docs/plans/roadmap-reset-master-plan.html` §4 row D-003 · `docs/plans/fe-architecture-alignment-and-conventions-plan.html`

---

## Context

Theming has been described in 3 surfaces (production CSS, prototype CSS, FE architecture convention) and downstream tickets (S13 E1, MA-5, run-new-ux-fix) all needed a stable contract before they could ship without drift. The current implementation (SHA `6a8895b`) is already the contract — this ADR locks it so subsequent work cannot diverge.

**Audit evidence (the source of truth):**

- `services/ui/src/styles.css:91-106` — Brand token block. `:root, [data-tenant="frt"]` sets `--brand: #0F172A / --brand-ink: #ffffff / --brand-soft: #e2e8f0`. `[data-tenant="fptshop"]` → `#F37021`. `[data-tenant="longchau"]` → `#0066B3`.
- `services/ui/src/styles.css:111-141` — Light theme `:root, [data-theme="light"]` declares full semantic surface (`--bg`, `--paper`, `--paper-2`, `--ink`, `--ink-2`, `--muted`, `--line`, `--line-soft`), accent (`--accent: #007a78 / --accent-soft: #eaf6f5 / --accent-ink: #ffffff`), status palette, risk aliases, spacing scale, type scale, motion tokens.
- `services/ui/src/styles.css:146-168` — Dark theme `[data-theme="dark"]` overrides surface + status + accent-soft (accent stays `#007a78` from the light block; only `--accent-soft` darkens to `#0d2421`).
- `services/ui/src/styles.css:169-171` — Dark × tenant cross-overrides for `--brand-soft` (`#1e293b` / `#2a1810` / `#0d1c2e`).
- `services/ui/src/styles.css:6-48` — Shadcn bridge: `--color-primary: var(--brand)`, `--color-accent: var(--accent)`, `--color-ring: var(--accent)` etc., so shadcn primitives consume the semantic layer transparently.
- `services/ui/src/lib/theme.tsx:13-20` — `getInitialTheme()` reads `localStorage.getItem('aops.theme')`; if absent, falls back to `window.matchMedia('(prefers-color-scheme: dark)')`; defaults to `'light'`.
- `services/ui/src/lib/theme.tsx:22-35` — `ThemeProvider` `useEffect` (lines 25-29) sets `document.documentElement.setAttribute('data-theme', theme)`, toggles the `.dark` class for shadcn parity, and writes the resolved theme back to `localStorage['aops.theme']`.
- `services/ui/src/lib/tenant.tsx:34-41` — `getInitialTenant()` resolution order: URL `?tenant=` → `localStorage.getItem('aops.tenant')` → JWT `tenant` claim (parsed via `parseTenantFromJWT()` at lines 22-32) → default `frt`.
- `services/ui/src/lib/tenant.tsx:43-54` — `TenantProvider` `useEffect` sets `data-tenant` on `<html>` and persists to `localStorage['aops.tenant']` whenever the tenant changes.
- `services/ui/src/pages-next/Settings.tsx:28,62-65` — Settings page offers `auto | light | dark` preference (`aops.themePref`). `auto` clears `aops.theme` and re-resolves from `prefers-color-scheme`.
- `docs/prototypes/shared/tokens.css:1-98` — Prototype mirror of the contract; verified consistent with production CSS.

## Decision

The application MUST apply theming via two HTML attributes on the `<html>` element:

- `data-theme="light" | "dark"` — controls surface, ink, status palette, accent-soft.
- `data-tenant="frt" | "fptshop" | "longchau"` — controls brand palette (`--brand`, `--brand-ink`, `--brand-soft`).

All UI components MUST consume **semantic tokens** (`--brand`, `--accent`, `--paper`, `--ink`, `--status-*`, `--risk-*`) and MUST NOT reference raw hex colors. Shadcn primitives inherit via the bridge layer (`--color-primary` → `--brand`, `--color-accent` → `--accent`, etc.) and MUST NOT be re-themed at component level.

Rules:

1. **`--accent` is tenant-invariant.** It stays `#007a78` (light) / unchanged hex but darker `--accent-soft #0d2421` (dark) across all 3 tenants. Tenant brand colors NEVER influence `--accent`.
2. **`--brand`, `--brand-soft`, `--brand-ink`** are driven entirely by `data-tenant`. The dark-mode cross-overrides for `--brand-soft` live in the same stylesheet (`styles.css:169-171`) — do NOT recompute at runtime in JS.
3. **Theme resolution order:** explicit user preference (`localStorage['aops.theme']` set to `light|dark`) → `prefers-color-scheme` media query → default `light`. The "auto" preference (`aops.themePref=auto`) removes the explicit override and re-reads the media query.
4. **Tenant resolution order:** URL `?tenant=` (sticky-able) → `localStorage['aops.tenant']` → JWT `tenant` claim → default `frt`. Tenant override via URL is intentional for QA / preview links.
5. **Prototype parity:** `docs/prototypes/shared/tokens.css` MUST be kept in sync with `services/ui/src/styles.css`. CI gate (`scripts/check-fe-tokens.mjs`, already in `.gitlab-ci.yml`) enforces this.
6. **Reduced motion:** `@media (prefers-reduced-motion: reduce)` zeroes the motion tokens (`--t-fast/--t-base/--t-slow`); components that use them get free a11y compliance.
7. **No CSS-in-JS theme provider** — the React `ThemeProvider` in `lib/theme.tsx` only manages the attribute and localStorage; it does NOT emit style objects. All styling stays in CSS via tokens.

## Consequences

### Positive
- Single CSS source of truth across 3 tenants × 2 themes (6 combinations) without component-level branching.
- shadcn/ui primitives work transparently because the bridge layer (`--color-*: var(--*)`) is one-way.
- QA can preview any tenant via `?tenant=fptshop` URL; preference is sticky.
- Reduced-motion accessibility is free for any component that uses the motion tokens.

### Negative
- Adding a new tenant requires editing `styles.css` AND `prototypes/shared/tokens.css` AND `lib/tenant.tsx` `TENANT_META` AND the JWT claim allow-list. CI token check catches the first two; the latter two need a follow-up checklist (`docs/conventions/ux-design-system.md` W2.1).
- Components MUST NOT use raw hex; ESLint plugin to enforce is a W2.x task (currently relies on review).

### Neutral
- `--brand` is a dark navy for FRT (default tenant). It is intentionally NOT teal — accent (teal `#007a78`) is the action color across all tenants and is the visual identity for the AgentOps product itself.
- localStorage keys live under the `aops.*` namespace (`aops.theme`, `aops.themePref`, `aops.tenant`). Do NOT add new keys outside this namespace without ADR follow-up.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | CSS-in-JS (Emotion / styled-components) theme provider | Auto-locked away: shipping CSS already uses native CSS variables. Adding JS theming layer = 0 benefit, +bundle size. |
| A2 | Class-based theming (`<html class="dark frt">`) | shadcn defaults expect `.dark` class; we keep `.dark` toggled additionally (`classList.toggle('dark', ...)` in `theme.tsx:27`) for shadcn parity, but the canonical signal is `data-theme`. Hybrid was kept intentionally; pure class-only would lose tenant attribute selectors. |
| A3 | Make `--accent` tenant-aware | Rejected: muddies brand. Accent = product action color, brand = tenant identity. |

(No "current implementation works" alternative needed — that's literally the locked decision.)

## Implementation Tasks

### Frontend (`services/ui/src/`)
- `services/ui/src/styles.css:91-171` — Treat this block as the canonical theming contract; any new component CSS MUST consume from here.
- `services/ui/src/lib/theme.tsx:1-40` — Already complete. Add JSDoc comment at top quoting this ADR.
- `services/ui/src/lib/tenant.tsx:1-55` — Already complete. Add JSDoc comment quoting this ADR.
- `services/ui/src/pages-next/Settings.tsx:28-71` — Already implements the `auto|light|dark` preference; verify dark-mode label copy in i18n.

### Frontend — TODO (W2.x)
- `services/ui/src/components/*` — Audit for any remaining raw hex literals; convert to tokens. Track in `docs/_review/theming-audit.md` (new).
- `services/ui/eslint.config.js` — Consider `no-raw-color-literal` rule (custom). Defer pending plugin selection.

### Infra (`scripts/`, `.gitlab-ci.yml`)
- `scripts/check-fe-tokens.mjs` — Already gates token parity between `styles.css` and `prototypes/shared/tokens.css`. Keep.
- `.gitlab-ci.yml` (fe-checks) — Job exists. Promote to **mandatory** (not allow_failure) — confirm in W2.1 conventions lockdown.

### Documentation
- `docs/conventions/ux-design-system.md` (W2.1 creates) — Reference this ADR; document the contract + the "how to add a new tenant" checklist.
- `docs/conventions/frontend-architecture.md` (already exists from SHA `6a8895b`) — Add 1-line pointer to this ADR for theming rules.

### Tests
- `services/ui/src/__tests__/theme.test.tsx` (new, W2.x) — Verify: (a) default = light when no localStorage + no media match, (b) localStorage override wins over media, (c) `data-theme` attribute updates on toggle, (d) `aops.theme` key written.
- `services/ui/src/__tests__/tenant.test.tsx` (new, W2.x) — Verify resolution order: URL > localStorage > JWT > `frt`.

## References

- Plan: `docs/plans/roadmap-reset-master-plan.html` §4 row D-003
- SHA: `6a8895b` — `feat(fe): architecture alignment — conventions, tokens, CI gates, shared libs, a11y` (introduced the shadcn bridge + multi-tenant tokens).
- Code evidence: `services/ui/src/styles.css:6-171`, `services/ui/src/lib/theme.tsx:1-40`, `services/ui/src/lib/tenant.tsx:1-55`, `docs/prototypes/shared/tokens.css:1-98`.
- Related ADRs: ADR-0006 (RBAC) — JWT `tenant` claim feeds tenant resolution.
