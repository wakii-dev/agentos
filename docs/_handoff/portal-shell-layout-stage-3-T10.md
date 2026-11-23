# portal-shell-layout — stage 3 · T-10 (e2e) done

## Files changed (all under `services/ui-v2`)
- `e2e/helpers/shell.ts` (new): `openAccountMenu(page)`, `topbar(page)`, `shellPageRoot(page)`, `clearShellStorage(page)`, `SHELL_STORAGE_KEYS`.
- `e2e/shell-layout.spec.ts` (new): 1440×900, `storageState: AUTH_STATE.lead`.
- `e2e/sso.spec.ts`: import + `await openAccountMenu(page);` before the two "Đăng xuất" clicks (3 lines added).
- `playwright.config.ts`: project `parity` `testMatch` → `/(parity|shell-layout)\.spec\.ts/`. No new project.

## Test titles
1. R-1: chọn Tối ở Cài đặt ⇒ data-theme=dark, nền khác sáng, giữ sau tải lại
2. R-3: thanh trên cao 48px
3. R-3: /workflows/new không tràn đáy viewport (đáy ≤ innerHeight − 35)
4. R-3: /workflows/drafts không tràn đáy viewport (đáy ≤ innerHeight − 35)  (TeamCreate route = `/workflows/drafts`)
5. R-2: thu gọn sidebar ⇒ rộng 64px, giữ sau tải lại, mở lại ⇒ 256px
6. R-4: ẩn lịch sử Hỏi đáp ⇒ ô soạn rộng thêm ≥ 200px, giữ ẩn sau tải lại

## Selectors
`#settings-theme` (selectOption light/dark), `html[data-theme]`, `getComputedStyle(body).backgroundColor`; topbar = `main` preceding-sibling div; page root = `main [class*="--shell-topbar-h"]` (first); `#app-sidebar` width; buttons "Thu gọn thanh bên" / "Mở rộng thanh bên", "Menu tài khoản" (button + dialog), "Ẩn lịch sử hội thoại", "Lịch sử", "Câu hỏi mới"; composer = `composer(page)` from `helpers/kb` (form with label "Câu hỏi của anh chị").
Independence: each test goes to the page, removes the 3 `agentos-v3.*` keys, reloads; `afterEach` removes them again.

## Exit gate
- `npm run check:e2e` (`tsc -p tsconfig.e2e.json`): exit 0.
- `npx eslint --quiet e2e/shell-layout.spec.ts e2e/helpers/shell.ts e2e/sso.spec.ts playwright.config.ts`: exit 0.
- `npx playwright test --list --project=parity`: the 6 tests above listed, `Total: 26 tests in 3 files`. Note: listing needs `E2E_PASSWORD_FILE` (target.ts) and on Windows its 0600 mode check fails; I listed with a throwaway dummy file in %TEMP% plus a temp `--require` shim (both deleted, nothing in repo).

## Only verifiable on EKS
Whole spec execution (login state, real layout numbers). Risks to watch: bottom ≤ innerHeight−35 on `/workflows/new` depends on page root being the first `[class*="--shell-topbar-h"]` in `main`; composer +200px depends on `/kb-chat` page-width tier not capping the chat column; `sidebar` width 256 assumes `lg:w-64` at 16px root; `/workflows/new` may redirect for users without capability (uses lead). sso.spec changes run in lane `sso`.
