# portal-shell-layout — Stage 2 / T-4 (shell) done

Spec: `docs/specs/portal-shell-layout.html` (R-2, R-3, Design §1 a–c, §4, §5, §6.2, §8). Reads `portal-shell-layout-stage-1-done.md`. Nothing committed.

## Files (all under `services/ui-v2/src/components/`)
| File | Change | Lines |
|---|---|---|
| `AppShell.tsx` | edited (159 → 134) | 134 |
| `shell/SidebarNav.tsx` | new | 95 |
| `shell/ShellTopbar.tsx` | new | 44 |
| `shell/UserMenu.tsx` | new | 70 |
| `shell/useDropdownDismiss.ts` | new | 54 |
| `AppShell.logout.test.tsx` | edited (mobile cases via `matchMedia` → false; new desktop case) | 81 |
| `AppShell.sidebar.test.tsx` | new | 138 |
| `AppShell.topbar.test.tsx` | new | 156 |

`AppShell.nav.test.tsx` and `AppShell.notifications.test.tsx` are unchanged and green.

## Contracts
- `AppShell`: keeps `ROUTE_GATES`/`requiredCapability`, `items`/`activeTo`. `compact = desktop && collapsed` (`useStoredFlag(SIDEBAR_COLLAPSED_KEY, false)`). `<aside id="app-sidebar">` takes `SIDEBAR_COLLAPSED_CLASS` / `SIDEBAR_EXPANDED_CLASS` plus `transition-[width] duration-200 motion-reduce:transition-none`. Logo shows the monogram only when compact. Footer renders only when `!desktop`, holds only the logout button, sits after `<nav>` inside `<aside>`, has no `hidden` ancestor. `ShellTopbar` renders only when `desktop`; the single `NotificationCenter` is in the topbar (desktop) or the logo row (mobile).
- `SidebarNav({ items: readonly NavItem[]; activeTo: string | null; compact: boolean; ariaLabel: string })`. Compact: icon-only links, name in `<span className="sr-only">`. ONE `fixed` tooltip (`data-testid="sidebar-tooltip"`, `aria-hidden`, tokens `bg-sidebar text-sidebar-ink border-sidebar-line`) outside `<nav>`, position from `getBoundingClientRect()`; hides on mouseleave / blur / Esc (document keydown) / nav scroll / leaving compact. `fullPage` items stay `<a href>`.
- `ShellTopbar({ collapsed; onToggle; userName: string; hasUserName: boolean; onLogout })`: `sticky top-0 z-30` + `SHELL_TOPBAR_HEIGHT_CLASS`; toggle button (`aria-label`, `aria-expanded={!collapsed}`, `aria-controls="app-sidebar"`), then `NotificationCenter`, then `UserMenu`.
- `UserMenu({ name; hasName; onLogout })` + exported `USER_MENU_MSG`. Avatar button `aria-haspopup="dialog"`, `aria-expanded`; initial = `Array.from(name)[0].toUpperCase()`. Panel `role="dialog"` `aria-label`; name has `data-i18n="user-content"` only when the profile has a name. Logout calls `onLogout` (AppShell's `api.logout()` + `navigate("/login", { replace: true })`, same path as the mobile button).
- `useDropdownDismiss({ open, onClose, wrapRef, panelRef, buttonRef }) → onKeyDown`: focuses the first focusable on open; Esc closes and refocuses the button; outside `mousedown` closes; Tab/Shift+Tab trap.

## i18n ids for T-8 (vi defaultMessage; en to be added by T-8)
| id | vi |
|---|---|
| `shell.topbar.collapse-sidebar` (new) | Thu gọn thanh bên |
| `shell.topbar.expand-sidebar` (new) | Mở rộng thanh bên |
| `shell.user-menu.account` (new) | Menu tài khoản |
| `shell.app-shell.main-nav` (existing, moved nowhere) | Điều hướng chính |
| `shell.app-shell.user-fallback` (existing, now declared in `UserMenu.tsx`) | Người dùng |
| `shell.app-shell.secure-session` (existing, now in `UserMenu.tsx`) | Phiên làm việc an toàn |
| `shell.app-shell.logout` (existing, now in `UserMenu.tsx`) | Đăng xuất |

Existing ids keep their text and en strings; only the declaring file moved (each id is declared once). `en/shell.json` not edited.

## Tests / gate (run from `services/ui-v2`)
- `npx vitest run src/components/AppShell`: 5 files, 27 tests passed (nav 6, notifications 1, logout 3, topbar 10, sidebar 7). The first run after a cold start had one timeout in `AppShell.notifications.test.tsx` (`findAllByRole` default 1000 ms); the immediate re-run passed.
- `npm run check:ts`: exit 0. `npm run check:tokens`: exit 0 (violations=0). `npx eslint --quiet` on AppShell.tsx, `shell/`, all `AppShell.*.test.tsx`: exit 0.
- Mutation checks (rule removed ⇒ the named test file goes red): see the section below.

## Autonomous decisions
- Brand text "AgentOS" is hidden when compact (monogram only), per spec.
- Compact nav drops `lg:-mr-3 lg:pr-2` and the hover translate (they exist for the scrollbar and slide effect of the wide nav).
- Avatar and dialog share the accessible name "Menu tài khoản" (one new id); the user's name is in the dialog body, not in the name.
- `UserMenu` receives `onLogout` from AppShell instead of calling `useNavigate` itself, so mobile and desktop share one logout path.
- Messages `userFallback`/`secureSession`/`logout` moved to `USER_MENU_MSG` to avoid declaring one id in two files.

## Not verified
- Real browser: Tailwind output of `lg:w-16`, `lg:px-2` (vs `lg:p-5` ordering), width transition, tooltip placement and clipping, avatar focus ring (jsdom does not run Tailwind; class-level assertions only). `npm run build` not run.
- `check:i18n` not run (T-8 owns en strings for the three new ids; vi.json regeneration is T-8).
- `e2e/sso.spec.ts` logout clicks (lines 187, 230) still target the old footer button: T-10.
- `docs/guide/*` updates: T-9.
