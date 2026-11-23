# portal-shell-layout — Stage 2 done (2026-11-20)

Reads: `portal-shell-layout-stage-1-done.md`. Details: `portal-shell-layout-stage-2-T4.md` … `-T7.md`.

## Exit gate (run by the orchestrator, `services/ui-v2`)
- `npm run lint` exit 0 · `npm run check:tokens` exit 0 (violations=0) · `npm run check:ts` exit 0.
- `npx vitest run src/components src/pages src/lib --testTimeout=20000`: 300 files, 2996 tests, 7 failed under full-suite load.
  - Re-run in isolation on this branch: 4 failed. Same 7 files on the main checkout (`ci` `85118346`, no change of this spec): 3 failed.
  - Pre-existing on clean `ci` (same test ids): `auditEventCatalog.test.ts` (BE event labels), `kbDocLabels.test.ts` (sha256Hex, Web Crypto on Node 20), `roleLabels.test.ts` (seed roles). Not touched by this spec.
  - `WorkflowRun.sample.test.tsx`, `Devices.test.tsx`, `FaqCancelDialog.test.tsx`, `VendorProfilesPanel.test.tsx`: red only under full-suite load; `WorkflowRun.sample.test.tsx` passed 2/2 alone. Timing flakes, not caused by this change (none imports the files changed here).
  - Verdict: branch adds no net-new failure.
- `src/lib/shellLayout.test.ts` re-run after T-4 created `ShellTopbar.tsx`: 5/5 passed (the ShellTopbar assertion now runs, no skip).

## Files
- T-4: `components/AppShell.tsx` (159 → 134 lines), `components/shell/{SidebarNav,ShellTopbar,UserMenu}.tsx`, `components/shell/useDropdownDismiss.ts`, `AppShell.logout.test.tsx` (edited), `AppShell.sidebar.test.tsx`, `AppShell.topbar.test.tsx` (new). 5 AppShell files, 27 tests.
- T-5: `components/settings/ThemeSetting.tsx` + test (new), `pages/Settings.tsx` (262 lines), `pages/Settings.test.tsx`. 16 tests.
- T-6: `pages/TeachWorkflow.tsx`, `pages/TeamCreate.tsx` use `SHELL_PAGE_HEIGHT_CLASS`; `lib/shellLayout.test.ts` (new, 5 tests).
- T-7: `pages/KbChat.tsx` (267), `components/kb/HistoryToggleBar.tsx` (new), `components/SearchBox.tsx` (`labelAction?`), `components/kb/ConversationList.tsx` (`onHide`, line-clamp-2, scope line), tests (edited + `KbChat.history.test.tsx` new).

## New i18n ids (vi defaultMessage; en strings added in T-8)
- `settings.theme.label` "Giao diện" · `settings.theme.option-light` "Sáng" · `settings.theme.option-dark` "Tối" · `settings.theme.option-system` "Theo hệ thống"
- removed: `settings.locale.theme-note`
- `shell.topbar.collapse-sidebar` "Thu gọn thanh bên" · `shell.topbar.expand-sidebar` "Mở rộng thanh bên" · `shell.user-menu.account` "Menu tài khoản"
- `shell.app-shell.user-fallback`, `shell.app-shell.secure-session`, `shell.app-shell.logout`: same ids and text, now declared in `UserMenu.tsx`
- `kb.conversation-list.hide` "Ẩn lịch sử hội thoại" · `kb.history-toggle.history` "Lịch sử" · `kb.history-toggle.new` "Câu hỏi mới"

## Mutation checks (red when rule removed, then reverted)
- T-4: 7 rules (compact = desktop && collapsed; mobile footer guard; Esc focus return; outside mousedown; tooltip mouseleave; aria-controls).
- T-7: 5 rules (line-clamp-2; scope line conditional; button title; hidden grid; list not rendered when hidden).

## Deferred
- R-4(c) date line `dd/mm/yyyy · hh:mm`: waits for #2310 (`fmtConversationTime`). `ConversationList` still uses `fmtDateTime` on its own line.

## Not verified
- Browser layout (widths, transition, tooltip placement, focus rings), `npm run build`, `check:i18n` (T-8).
