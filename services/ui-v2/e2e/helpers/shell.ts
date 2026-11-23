/**
 * Helper cho khung portal (spec portal-shell-layout): menu tài khoản trên thanh trên cùng và
 * các khoá localStorage của khung. Nút "Đăng xuất" desktop nằm TRONG menu avatar, nên mọi spec
 * cần đăng xuất phải gọi `openAccountMenu` trước.
 */
import { expect, type Locator, type Page } from "@playwright/test";

/** Khoá localStorage của khung — mirror `src/lib/shellLayout.ts` + `src/lib/theme.ts`. */
export const SHELL_STORAGE_KEYS = [
  "agentos-v3.theme",
  "agentos-v3.sidebar-collapsed",
  "agentos-v3.kb-history-hidden",
] as const;

/** Mở menu tài khoản (avatar) và chờ hộp thoại hiện; trả về hộp thoại. */
export async function openAccountMenu(page: Page): Promise<Locator> {
  await page.getByRole("button", { name: "Menu tài khoản" }).click();
  const dialog = page.getByRole("dialog", { name: "Menu tài khoản" });
  await expect(dialog).toBeVisible();
  return dialog;
}

/** Thanh trên cùng desktop (anh em ngay trước `<main>`). */
export function topbar(page: Page): Locator {
  return page.locator("main").locator("xpath=preceding-sibling::div[1]");
}

/** Gốc trang làm việc mang lớp chiều cao `--shell-topbar-h` (TeachWorkflow, TeamCreate). */
export function shellPageRoot(page: Page): Locator {
  return page.locator('main [class*="--shell-topbar-h"]').first();
}

/** Xoá các khoá của khung để test độc lập. Trang phải đang ở origin của app. */
export async function clearShellStorage(page: Page): Promise<void> {
  await page.evaluate((keys) => {
    for (const k of keys) window.localStorage.removeItem(k);
  }, [...SHELL_STORAGE_KEYS]);
}
