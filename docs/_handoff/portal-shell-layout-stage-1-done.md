# portal-shell-layout — Stage 1 done (2026-11-20)

Reads: `portal-shell-layout.md`. Details per task: `portal-shell-layout-stage-1-T1.md`, `-T2.md`, `-T3.md`.

## Exit gate (run by the orchestrator, `services/ui-v2`)
- `npx vitest run src/lib/theme.test.ts src/lib/themeInit.test.ts src/styles.contrast.test.ts src/lib/useStoredFlag.test.ts` ⇒ 4 files, 57 tests passed.
- `npm run check:ts` ⇒ exit 0.
- ADR: `docs/roadmap/decisions/0110-v3-browser-storage-namespace-and-theme.md` has `**Status:** Proposed`, `**Decider:** B (Builder)`, sections Context / Decision / Consequences / Alternatives Considered, the three keys, no email.

## Files
- T-1: `src/lib/theme.ts`, `public/theme-init.js`, `index.html`, `src/main.tsx`, `src/lib/theme.test.ts`, `src/lib/themeInit.test.ts`
- T-2: `src/styles.css`, `src/styles.contrast.test.ts`
- T-3: `src/lib/useStoredFlag.ts`, `src/lib/shellLayout.ts`, `src/lib/useStoredFlag.test.ts`
- T-14: ADR file (renumbered 0108 → 0110 earlier the same day)

## Contracts for Stage 2
- `@/lib/theme`: `THEME_KEY`, `ThemeMode`, `ResolvedTheme`, `resolveTheme`, `readThemeMode`, `setThemeMode`, `useThemeMode`, `initTheme`.
- `@/lib/useStoredFlag`: `createStoredFlag(key, default)`, `useStoredFlag(key, default): [boolean, (v) => void]`.
- `@/lib/shellLayout`: `SIDEBAR_COLLAPSED_KEY`, `KB_HISTORY_HIDDEN_KEY`, `SHELL_PAGE_HEIGHT_CLASS = "lg:h-[calc(100dvh-var(--shell-topbar-h)-var(--shell-page-inset))]"`, `SHELL_TOPBAR_HEIGHT_CLASS = "h-[var(--shell-topbar-h)]"`, `SIDEBAR_EXPANDED_CLASS = "lg:w-64"`, `SIDEBAR_COLLAPSED_CLASS = "lg:w-16 lg:px-2"`.
- CSS: one `:root[data-theme="dark"]` block, `:root[data-theme="light"] { color-scheme: light }`, `:root { --shell-topbar-h: 3rem; --shell-page-inset: 4.5rem }`.

## Autonomous decisions
- `styles.contrast.test.ts` normalises CRLF → LF when reading `styles.css` (the test was red on this CRLF checkout before any change; correct on CI too).

## Deferred
- `fmtConversationTime` (T-3 part) waits for #2310 (spec Autonomous Decisions).

## Not verified
- Mutation (red-when-rule-removed) runs per assertion.
- Browser: first paint without flash, `/theme-init.js` served by Vite/nginx.
- One stale comment in `styles.css` ("token đổi theo prefers-color-scheme", scrollbar section) — fix in review.
