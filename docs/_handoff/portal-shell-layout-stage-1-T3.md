# portal-shell-layout — stage 1 / T-3 (shared utilities) done

## Files (all new, `services/ui-v2/src/lib/`)
- `useStoredFlag.ts`
- `shellLayout.ts`
- `useStoredFlag.test.ts`

Not touched: `format.ts`, `styles.css`, `AppShell.tsx`, pages.

## Exported API
`useStoredFlag.ts`
- `interface StoredFlag { get(): boolean; set(v: boolean): void; subscribe(l): () => void }`
- `createStoredFlag(key, defaultValue): StoredFlag` — stores `"1"`/`"0"`; any other/absent value ⇒ default. Reads `globalThis.localStorage` on each `get` (try/catch). If the store throws or is missing on write, an in-session override keeps the new value. Listens to the window `storage` event (key match or `key === null`) only while it has subscribers.
- `useStoredFlag(key, defaultValue): [boolean, (v: boolean) => void]` — `useSyncExternalStore`; one shared flag instance per (key, default) so hook instances in the same tab stay in sync. Server snapshot = default.

`shellLayout.ts`
- `SIDEBAR_COLLAPSED_KEY = "agentos-v3.sidebar-collapsed"`
- `KB_HISTORY_HIDDEN_KEY = "agentos-v3.kb-history-hidden"`
- `SHELL_PAGE_HEIGHT_CLASS = "lg:h-[calc(100dvh-var(--shell-topbar-h)-var(--shell-page-inset))]"`
- `SHELL_TOPBAR_HEIGHT_CLASS = "h-[var(--shell-topbar-h)]"`
- `SIDEBAR_EXPANDED_CLASS = "lg:w-64"`
- `SIDEBAR_COLLAPSED_CLASS = "lg:w-16 lg:px-2"`

## Tests
`npx vitest run src/lib/useStoredFlag.test.ts`: 11 passed (exit 0). `npm run check:ts`: exit 0. `npx eslint --quiet` on the 3 files: exit 0.
Cases: default; set writes "1"/"0"; odd value ⇒ default; restore from store; throwing store (core + hook); missing localStorage; storage event for own key (other key ignored, unsubscribed ignored); two hook instances in sync; hook picks up storage event.

## Deferred / not verified
- `fmtConversationTime`: deferred to issue #2310 (no second copy here).
- Not verified: the spec HTML was not read (the task text was used as the source; a workspace-root grep did not reach the worktree). "Red when rule removed" was not run as mutation checks; the assertions target each rule directly.
- `SHELL_PAGE_HEIGHT_CLASS` resolves only once `--shell-topbar-h` / `--shell-page-inset` exist in styles.css (other agent). Pages are not yet switched to the constants.
- Full `check:fe` (tokens, i18n) not run.
