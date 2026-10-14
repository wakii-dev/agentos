# FE Stack Assessment — 2026-05-17

**Reviewer:** PO + Architecture (via Context7 docs lookup)
**Scope:** Validate the FE stack proposed in Sprint 13 SDD against current ecosystem (May 2026).
**Verdict:** Original proposal (Tailwind 3 + React 18 + shadcn 2) is ~1 year outdated. Bump to current versions + add 4 libraries. Net +5 days of Sprint 13 work but avoids forced migration year-on-year.

---

## 1. Findings per library

### Tailwind CSS — v3 → **v4.3**

Tailwind v4 (stable since early 2025) changed configuration model entirely:

| Aspect | v3 (originally proposed) | v4 (current) |
|---|---|---|
| Config location | `tailwind.config.js` (JavaScript) | `@theme { --color-... }` in CSS |
| Build pipeline | PostCSS-based | Native CSS Lightning engine |
| Vite plugin | None (via PostCSS) | `@tailwindcss/vite` first-class |
| PostCSS dep | Required | Optional |
| Build perf | Baseline | ~5× faster |
| Color syntax | Hex / RGB | OKLCH (wide-gamut friendly) |

**Migration cost on this project:** near zero. The prototype's `docs/prototypes/shared/tokens.css` already uses CSS custom properties (`:root { --brand: ... }`), so the v3 → v4 migration is mostly wrapping existing properties in `@theme inline { ... }`.

### React — 18 → **19.2**

React 19 stable since Dec 2024; 19.2 current as of 2026.

**Should adopt:**

- **`useOptimistic`** — perfect for the approval UI (Sprint 13 Journey B) and the offline approver inbox (Sprint 15 PWA). "Đã duyệt" appears instantly, validated server-side in background, auto-reverts on failure.
- **`useActionState`** — replaces `react-hook-form` for simple forms (Login, Settings); keep `react-hook-form` for the complex 4-step Run wizard.
- **`use()` hook** — read Promise/Context directly, removes `useEffect+useState` boilerplate.
- **React Compiler** (stable) — auto-memoization. Drop manual `useMemo`/`useCallback` in new code. Less bug surface, cleaner components.
- **`ref` is a regular prop** — drop `forwardRef` boilerplate across the 24 component library. ~15% shorter component code.

**Breaking changes to know:**

- Removed: `propTypes`, `defaultProps`, string refs, `ReactDOM.render` — not a problem because new code is TypeScript-only.
- New JSX Transform required — Vite default supports it already.
- TypeScript type updates available via codemod: `npx types-react-codemod@latest preset-19`.

### shadcn/ui — 2.x → **3.5**

shadcn v3 setup changed:

```bash
# OLD (originally proposed in Sprint 13 SDD)
npx shadcn-ui@latest init

# NEW (current, package renamed)
npx shadcn@latest init -t vite
```

v3 highlights useful for this project:

- Default scaffolding ships **Tailwind 4 + React 19** (`apps/v4/package.json`: `"react": "19.2.3"`, `"tailwindcss": "^4"`).
- New **Sidebar** component — replaces our hand-rolled sidebar (saves ~1d of work).
- New **DataTable** with TanStack Table integration — replaces a custom `Table` we were going to write.
- New **Charts** (Recharts wrapper) — usable on the Dashboard KPI cards.
- `--no-css-variables` option if you prefer inline Tailwind classes.
- Monorepo support via `--monorepo` flag.
- Design preset sharing via `--preset <code>`.

### lucide-react — keep, no change

Current 0.x stable. Best icon set for Tailwind ecosystems.

### react-intl — keep, no change

Still maintained. Alternative `lingui` is faster at build time but smaller ecosystem.

### react-hook-form — keep (v7)

Still standard for complex multi-step forms. Use `useActionState` (React 19) for simple forms instead.

### Vite — bump to v6/v7

Vite default supports Tailwind 4 + React 19 + React Compiler plugin.

### TypeScript — keep, v5.7+

Run the React 19 type codemod once.

---

## 2. New libraries to add

| Library | Replaces | Why |
|---|---|---|
| **TanStack Query v5** | Server-state portion of Zustand usage | Cache, retry, optimistic update, mutation, prefetch — purpose-built for server state. Zustand stays for pure UI state (sidebar open, theme, wizard draft). 90% of SSE/polling logic becomes ~1/3 the code. |
| **dnd-kit** | Native HTML5 drag-drop in MappingMatcher | Native DnD has poor a11y, no touch support. dnd-kit ships keyboard nav + screen-reader + mobile gestures — passes WCAG AA requirement of Sprint 13 out of the box. |
| **Vitest** | Jest (previously implied) | Vite-native, no Babel transform, ESM-first, watch mode ~3× faster than Jest. |
| **`@microsoft/fetch-event-source`** | Native `EventSource` | Native EventSource cannot POST and cannot attach `Authorization: Bearer` header. fetch-event-source solves both — needed for Sprint 13 SSE endpoints behind auth. |
| **Playwright Test** | (no E2E framework was specified) | Industry standard. Reuse the Playwright install already used by the browser worker. |
| **Storybook 8** | (no component doc tool was specified) | Visual regression + isolated component docs for the 24-component library. Powers the UAT bug-bash workflow. |

---

## 3. Recommended `package.json` for Sprint 13

```json
{
  "dependencies": {
    "react": "^19.2.0",
    "react-dom": "^19.2.0",
    "react-intl": "^7.0.0",
    "react-hook-form": "^7.50.0",
    "@tanstack/react-query": "^5.60.0",
    "@tanstack/react-table": "^8.20.0",
    "@dnd-kit/core": "^6.3.0",
    "@dnd-kit/sortable": "^8.0.0",
    "lucide-react": "^0.460.0",
    "zustand": "^5.0.0",
    "@microsoft/fetch-event-source": "^2.0.1",
    "@opentelemetry/api": "^1.9.0",
    "@opentelemetry/sdk-trace-web": "^1.27.0",
    "@opentelemetry/instrumentation-fetch": "^0.55.0",
    "@opentelemetry/instrumentation-document-load": "^0.43.0",
    "tailwindcss": "^4.3.0",
    "@tailwindcss/vite": "^4.3.0"
  },
  "devDependencies": {
    "vite": "^6.0.0",
    "vitest": "^2.1.0",
    "@vitest/coverage-v8": "^2.1.0",
    "@playwright/test": "^1.49.0",
    "@storybook/react-vite": "^8.4.0",
    "@axe-core/react": "^4.10.0",
    "typescript": "^5.7.0",
    "babel-plugin-react-compiler": "^0.0.0-experimental"
  }
}
```

Bootstrap command:

```bash
npx shadcn@latest init -t vite
# Auto-installs Tailwind 4 + React 19 + shadcn v3 components.json.
```

---

## 4. Impact on Sprint 13 backlog

| Epic | Original (42 d total) | Updated |
|---|---|---|
| E1 Tooling + tenant theming | 4 d | **4 d** — same effort, newer tools (T4 + shadcn3 + React 19 + Compiler config) |
| E2 Component library (24 components) | 8 d | **6 d** — shadcn 3 ships Sidebar + DataTable + Charts (saves 4 components); add 2 new (CommandPalette wrap, Charts) |
| E3 i18n | 3 d | 3 d (no change) |
| E4 SSE | 4 d | **3 d** — `@microsoft/fetch-event-source` removes hand-rolled reconnect logic |
| E5 Login / SSO | 3 d | 3 d |
| E6 Migrate 7 pages | 10 d | 10 d |
| E7 Dashboard | 3 d | 3 d |
| E8 Approval reason taxonomy | 2 d | 2 d |
| E9 Telemetry | 3 d | 3 d |
| E10 UAT | 3 d | 3 d |
| **NEW** E11 Server state (TanStack Query) | — | **+3 d** — install, queryClient setup, integrate 7 pages |
| **NEW** E12 Test infra (Vitest + Storybook + Playwright) | — | **+2 d** — config + scaffold |
| **NEW** E13 Form migration to `useActionState` | — | **+2 d** — Login + Settings + Approval reason form |
| **Total** | **42 d** | **47 d** (+5 d, ~12%) |

Trade-off: +1 week now versus forced migration when React 18 reaches EOL and Tailwind 3 enters maintenance mode (expected 2027).

---

## 5. Risks & mitigation

| Risk | Mitigation |
|---|---|
| React Compiler still has `--experimental` flag on some configs | Default Vite 6 + `babel-plugin-react-compiler` is stable; can opt-in per-component with `"use no memo"` directive if any component misbehaves |
| Tailwind v4 doesn't support all v3 plugins | We use only core utilities + CSS variables (no v3 plugins) — zero impact |
| shadcn v3 component API has breaking changes vs v2 | We start fresh in Sprint 13 — no v2 migration baggage |
| dnd-kit learning curve | 1-day spike at sprint kickoff; covered in E2 estimate |
| TanStack Query bundle +13 KB gzip | Acceptable trade vs hand-rolling cache + retry + SSE coordination |
| Babel plugin for React Compiler conflicts with Vite SWC | Use `@vitejs/plugin-react` (Babel) over `@vitejs/plugin-react-swc` for compiler builds |

---

## 6. References (Context7)

- `/tailwindlabs/tailwindcss.com` — Tailwind v4.3 docs, Vite plugin migration guide
- `/shadcn-ui/ui` — shadcn v3 CLI, Tailwind v4 + React 19 default
- `/facebook/react` — React 19 changelog, `useOptimistic`, `useActionState`, Compiler

Original strategy doc: `docs/ux/ux-strategy-and-gap-analysis.md`
Sprint 13 SDD updated per this assessment: `docs/design/sprint-13-ux-foundation-sdd.html`
Sprint 13 Plan updated per this assessment: `docs/plans/_archive/sprints/sprint-13-ux-foundation-plan.html`
