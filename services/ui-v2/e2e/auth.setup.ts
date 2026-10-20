import { test as setup, expect, type Page } from "@playwright/test";
import { AUTH_STATE, USERS } from "./helpers/kb";

/**
 * Đăng nhập THẬT qua trang `/login` (không seed token bằng tay) rồi lưu
 * `storageState` cho các scenario dùng lại — spec kb-policy-chatbot T-9.
 *
 * Vì sao đi qua UI chứ không gọi API: `/login` là một phần của luồng cần kiểm
 * (T-36: phiên là cookie `HttpOnly` của BFF + cookie CSRF, xem `src/lib/http.ts`),
 * nên đăng nhập bằng form đảm bảo đúng phiên app thật dùng — seed tay sẽ xanh cả
 * khi trang login hỏng. API trong test gọi qua `helpers/api.ts::apiCall`.
 */
async function login(page: Page, username: string, password: string, statePath: string) {
  await page.goto("/login");
  await page.getByLabel("Tài khoản").fill(username);
  await page.getByLabel("Mật khẩu").fill(password);
  await page.getByRole("button", { name: "Đăng nhập" }).click();

  // Điều hướng xong ⇒ phiên cookie đã có (App.RequireAuth cho qua).
  await expect(page).not.toHaveURL(/\/login/, { timeout: 30_000 });
  await expect(page.getByRole("navigation", { name: "Điều hướng chính" })).toBeVisible();

  await page.context().storageState({ path: statePath });
}

setup("đăng nhập finance.lead (kb.admin)", async ({ page }) => {
  await login(page, USERS.lead.username, USERS.lead.password, AUTH_STATE.lead);
});

setup("đăng nhập finance.auditor (chỉ kb.read)", async ({ page }) => {
  await login(page, USERS.auditor.username, USERS.auditor.password, AUTH_STATE.auditor);
});

setup("đăng nhập admin.platform (guard.admin)", async ({ page }) => {
  await login(page, USERS.admin.username, USERS.admin.password, AUTH_STATE.admin);
});
