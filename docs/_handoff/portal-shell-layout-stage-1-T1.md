# portal-shell-layout — Stage 1 / T-1 theme core (done)

## Files changed (all under `services/ui-v2`)
- new `src/lib/theme.ts`, `public/theme-init.js` (folder `public/` created)
- new `src/lib/theme.test.ts` (7 tests), `src/lib/themeInit.test.ts` (11 tests)
- `index.html`: `<script src="/theme-init.js">` in `<head>`, before `/config.js`
- `src/main.tsx`: `initTheme()` before `initLocale()` / `createRoot`

## Exported API (`@/lib/theme`)
- `THEME_KEY = "agentos-v3.theme"`
- `type ThemeMode = "system" | "light" | "dark"`, `type ResolvedTheme = "light" | "dark"`
- `resolveTheme(mode: ThemeMode, prefersDark: boolean): ResolvedTheme`
- `readThemeMode(): ThemeMode` (unknown/absent value => "system"; in-session fallback if storage write failed)
- `setThemeMode(mode: ThemeMode): void` (writes/removes key, sets `data-theme`, notifies)
- `useThemeMode(): ThemeMode` (`useSyncExternalStore`)
- `initTheme(): void` (applies attribute; attaches one `matchMedia` change listener, idempotent; listener acts only when mode = system)

## Results
```
✓ src/lib/themeInit.test.ts (11 tests)
✓ src/lib/theme.test.ts (7 tests)
Test Files 2 passed (2) | Tests 18 passed (18)
vitest exit 0 · npm run check:ts exit 0 · eslint --quiet (theme.ts, 2 tests, main.tsx) exit 0
```

## Not verified
- Red-when-rule-removed (G4.3) was not run mutation-by-mutation; tests were written to assert each rule directly.
- `theme-init.js` serving via Vite/nginx and a real browser flash check were not run.
- `styles.css` untouched (other agent): selectors for `data-theme` not checked here.
- Nothing committed.
