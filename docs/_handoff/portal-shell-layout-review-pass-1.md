# portal-shell-layout — senior review, pass 1

Reviewer: senior architect (front-end). Scope: working tree vs HEAD (`origin/ci` c20f65ff), spec `docs/specs/portal-shell-layout.html`.
Known deviations not reported: R-4(c) date format (deferred to #2310), ADR-0110 Proposed, pre-existing reds, T-11 not runnable here.

## Scope (T-1 … T-14)

| Task | Status | Evidence |
|---|---|---|
| T-1 theme core | ✅ | `lib/theme.ts` (resolveTheme/setThemeMode/useThemeMode/initTheme), `public/theme-init.js`, `index.html` script before `/config.js`, `main.tsx` calls `initTheme()` before `initLocale()`/`createRoot`; `theme.test.ts` (7 cases), `themeInit.test.ts` loads the real file |
| T-2 CSS | ✅ | one `:root[data-theme="dark"]` block incl. glow tokens, `:root[data-theme="light"]`, `--shell-topbar-h`/`--shell-page-inset` outside `@theme`; no `@media (prefers-color-scheme` left; `styles.contrast.test.ts` pins it; vite build emits both calc/height utilities and the dark block |
| T-3 utilities | ✅ (date part deferred) | `useStoredFlag.ts` (+test), `shellLayout.ts` (+test); `fmtConversationTime` deferred (#2310) |
| T-4 shell | ✅ | `AppShell.tsx` 147 lines, `shell/SidebarNav|ShellTopbar|UserMenu|useDropdownDismiss`, tests `AppShell.sidebar/topbar/logout` |
| T-5 settings | ✅ | `ThemeSetting.tsx` (+test), `Settings.tsx` drops `theme-note`, `Settings.test.tsx` |
| T-6 page height | ✅ | both pages use `SHELL_PAGE_HEIGHT_CLASS`; build output `height:calc(100dvh - var(--shell-topbar-h) - var(--shell-page-inset))` |
| T-7 Hỏi đáp | ✅ | `KbChat.tsx` flag + grid, `HistoryToggleBar`, `SearchBox.labelAction`, `ConversationList` (line-clamp-2, scope row, `title`, `onHide`); 3 test files |
| T-8 i18n | ✅ | en `shell.json`/`kb.json`, `vi.json`; `check:i18n` en=6639 ids, 0 failures |
| T-9 guides | ✅ | VN `#theme #logout #sidebar-collapse #kb-chat-history`, EN `#s2-logout #s2-sidebar-collapse #s10-theme #s6c-chat-history`; text matches code |
| T-10 e2e | ✅ (not run) | `shell-layout.spec.ts`, `helpers/shell.ts`, `sso.spec.ts` x2 `openAccountMenu`, `playwright.config.ts` testMatch; `check:e2e` clean. Selectors checked against real accessible names ("Menu tài khoản", "Thu gọn/Mở rộng thanh bên", "Ẩn lịch sử hội thoại", "Lịch sử", "Câu hỏi mới", `#settings-theme`, `#app-sidebar`) |
| T-11 deploy + e2e EKS | ❌ (out of reach) | cannot run on this machine |
| T-12 review/scan/commit | ◻ in progress | this review; scan + commit not done |
| T-13 conventions | ✅ | `design-system.md`, `frontend-architecture.md` use `agentos-v3.theme`; `aops.theme` gone from both |
| T-14 ADR-0110 | ✅ (Proposed) | file present, three keys match code constants |

## Boundary table

| Contract | Side A | Side B | Match |
|---|---|---|---|
| theme storage key | `theme-init.js`: `"agentos-v3.theme"` | `theme.ts` `THEME_KEY`, ADR-0110, conventions, `e2e/helpers/shell.ts` | yes (`themeInit.test` asserts the key read) |
| theme values + resolution | `theme-init.js`: `dark` wins, `light` wins, else matchMedia | `resolveTheme` + `readStored` (unknown → system) | yes, table-tested both sides |
| `data-theme` values | JS writes `light`/`dark` only | `styles.css` selectors `[data-theme="dark"]`/`"light"`; vite output `:root[data-theme=dark]` | yes |
| `--shell-topbar-h` / `--shell-page-inset` | `styles.css` `:root` 3rem / 4.5rem | `shellLayout.ts` classes, `ShellTopbar` (`h-[var(--shell-topbar-h)]`), TeachWorkflow, TeamCreate; formula 48+36+(100dvh−48−72)=100dvh−36 | yes |
| sidebar key | `SIDEBAR_COLLAPSED_KEY` | ADR-0110, e2e helper | yes |
| KB history key | `KB_HISTORY_HIDDEN_KEY` | ADR-0110, e2e helper, history test | yes |
| `SearchBox.labelAction` | optional ReactNode, old path unchanged | `ConversationList` passes hide button | yes |
| `ConversationList.onHide` (+`focusHide`) | required `onHide`, optional `focusHide` | `KbChat` passes both; only caller | yes |
| `#app-sidebar` / `aria-controls` | `AppShell` aside id | `ShellTopbar` button, e2e | yes |
| i18n ids | `defineMessages` in shell/settings/kb components | `en/*.json`, `vi.json` | yes (`check:i18n`) |
| e2e names ↔ components | see T-10 | `UserMenu`, `ShellTopbar`, `ConversationList`, `HistoryToggleBar` | yes |
| docs ↔ behaviour | guides, ADR, conventions | code | yes |

## Findings

| ID | Sev | File:line | Problem | Fix |
|---|---|---|---|---|
| F-1 | P2 | `pages/KbChat.tsx`, `kb/ConversationList.tsx`, `kb/HistoryToggleBar.tsx` | Pressing "ẩn lịch sử" or "Lịch sử" unmounts the focused button, so focus falls to `<body>` (keyboard/screen-reader users lose position; spec general constraint: focus management). | Fixed. `KbChat` tracks `toggled` (set only on a user toggle) and passes `focusHide` / `focusShow` so the counterpart button takes focus (`autoFocus`). Not set on page load with a stored flag, so no focus steal. New test in `KbChat.history.test.tsx` covers hide, show and the load case, for both matchMedia values. |
| F-2 | P3 | `styles.css` dark block | Block body indented 4 spaces inside a top-level rule; comment above still said "không nest @theme trong @media". | Fixed (dedent, comment names the `data-theme` attribute). |
| F-3 | P3 | `lib/theme.ts` | No `storage` event listener, so a theme change in tab A shows in tab B only after reload (the stored flags do sync). Spec does not require it. | Not changed (beyond spec). |
| F-4 | P3 | `shell/useDropdownDismiss.ts` | Esc is handled on the panel only; if focus returns to the avatar button with the menu open, Esc does not close. Same pattern as `NotificationBell`; the tech-debt issue for merging trap implementations (T-12) covers it. | Not changed. |
| F-5 | P3 | `shell/SidebarNav.tsx` | Tooltip is `pointer-events-none`, so it is not hoverable (WCAG 1.4.13 "hoverable"). Spec fixes the design (aria-hidden, name already on the link). | Not changed. |

Must-answer: symptom patch / special case: no (single resolver, one flag helper, one height constant). Untraceable files: none outside Design §5 (handoffs are the expected extras). Unconfirmed symbols: none (tsc, lint, build). Template/canonical path: yes (NotificationBell pattern, useDesktopLayout, `NAV_ITEMS`, one `NotificationCenter` rendered once per layout). Stale comments about `prefers-color-scheme` in CSS/src: none left. Tests whose rule can be removed while staying green: none found (theme init contract, contrast single-block, Tab trap via `defaultPrevented`, tooltip, mobile branch each assert the rule).

## Gate results

```
npm run lint          -> eslint src --max-warnings=0   (clean)
npm run check:tokens  -> [fe-tokens] ... violations=0 ... OK
npm run check:i18n    -> [fe-i18n] files=639 ids=6639 en=6639 literals=0 ... failures=0 OK
npm run check:e2e     -> tsc -p tsconfig.e2e.json      (clean)
npx tsc --noEmit      -> only src/lib/auditEventCatalogExtra.ts(84,3) TS1360 (pre-existing)
npx vitest run <spec set> --testTimeout=20000
                      -> Test Files 75 passed (75); Tests 690 passed (690)
npx vite build (temp outDir, deleted) -> built; dist has theme-init.js; CSS has
  .h-\[var\(--shell-topbar-h\)\]{height:var(--shell-topbar-h)}
  .lg:h-[calc(...)]{height:calc(100dvh - var(--shell-topbar-h) - var(--shell-page-inset))}
  :root[data-theme=dark]{color-scheme:dark;--color-bg:#101b31;...
```

Note: two earlier full runs each had one test fail under load (`FaqAddDialog` findByRole timeout; one `getByRole("main")` test); both passed on rerun alone and in the final full run. `i18n:extract` not needed (no defaultMessage changed); `scripts/.fe-i18n-baseline.tsv` untouched.

## Remaining

P0: none. P1: none. P2: none open. P3: F-3, F-4, F-5 (accepted). Not verifiable here: T-11 (deploy + in-cluster e2e, pixel numbers 48 / 64 / bottom gap), bash `lint-guardrails.sh`, secret scan and commit (T-12).
