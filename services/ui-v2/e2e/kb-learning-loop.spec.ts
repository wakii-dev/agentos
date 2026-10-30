/**
 * Smoke E2E THẬT trên kind qua ingress — spec `kb-learning-loop` (T-10, màn của stage 3 UI).
 * Lane `kb-admin` (playwright.config.ts). Chỉ ĐỌC + khẳng định màn dựng được trên API thật:
 *  - Câu chưa trả lời được: bảng nhóm nguyên nhân (R-2), mục con Lỗ hổng nội dung (R-5) và
 *    Ca kiểm hồi quy (R-3) trên `?view=`;
 *  - Nhật ký cổng: thẻ "Xét lại cờ mâu thuẫn theo luật mới" (R-4);
 *  - Dashboard AI: thẻ sức khoẻ thành phần (R-6).
 * KHÔNG bấm Áp dụng / Chạy ngay (đổi dữ liệu / gọi model mỗi ca) — các luồng ghi đã có test
 * đơn vị; luồng ghi thật thuộc phần replay trên CI của T-10.
 *
 *   PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=kb-admin kb-learning-loop
 */
import { expect, test } from "@playwright/test";
import { loginAs, openTab, W4_USERS } from "./helpers/kb";

test.describe("kb-learning-loop — màn quản trị", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, W4_USERS.lead);
  });

  test("Câu chưa trả lời được: nhóm nguyên nhân + 3 mục con", async ({ page }) => {
    await openTab(page, "Câu chưa trả lời được");
    await expect(page.locator("#kb-unanswered-view-list")).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("heading", { name: /Nhóm nguyên nhân · \d+ ngày qua/ })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("combobox", { name: "Nhóm nguyên nhân" })).toBeVisible();

    await page.locator("#kb-unanswered-view-gaps").click();
    await expect(page).toHaveURL(/view=gaps/);
    await expect(page.getByRole("combobox", { name: "Nhóm nguyên nhân" })).toHaveCount(0);

    await page.locator("#kb-unanswered-view-regression").click();
    await expect(page).toHaveURL(/view=regression/);
    await expect(page.getByRole("heading", { name: "Bộ ca kiểm" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Các lần chạy lại" })).toBeVisible();
  });

  test("Nhật ký cổng: thẻ xét lại cờ mâu thuẫn", async ({ page }) => {
    await openTab(page, "Nhật ký cổng");
    await expect(page.getByRole("heading", { name: "Xét lại cờ mâu thuẫn theo luật mới" })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("button", { name: "Lập kế hoạch lại" })).toBeVisible();
  });

  test("Dashboard AI: thẻ sức khoẻ thành phần", async ({ page }) => {
    await openTab(page, "Dashboard AI");
    const card = page.getByRole("region", { name: "Sức khoẻ thành phần tra cứu" });
    await expect(card).toBeVisible({ timeout: 30_000 });
    await expect(card.getByText("Bộ xếp hạng lại")).toBeVisible();
  });
});
