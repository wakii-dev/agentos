/**
 * "Năng lực & thẻ mô tả" (spec capability-registry-orchestrator T-4b, T-19b, R-3) qua ingress
 * thật, quyền `capabilities.admin` (user admin của realm).
 *
 * Chạy: `npx playwright test --project=capability-review` (INTEGRATION REQUEST: project trong
 * `playwright.config.ts`, lane trong `scripts/e2e-local.sh`). Viết, CHƯA chạy trên kind (stage
 * R1-UI không dùng cluster).
 *
 * Mọi thay đổi ĐẢO ĐƯỢC hoặc vô hại: sinh thẻ là idempotent (cùng mã băm ⇒ không bản mới); thẻ
 * thăm dò bị sửa rồi TỪ CHỐI (gỡ), không duyệt — router không đổi hành vi sau lượt chạy.
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";

const REASON = "kiểm thử E2E thẻ năng lực";

test.use({ storageState: AUTH_STATE.admin });

async function openPage(page: Page): Promise<string[]> {
  const failures: string[] = [];
  page.on("response", (r) => {
    const url = r.url();
    if (url.includes("/bff/api/capabilities") && r.status() >= 500) failures.push(`${r.status()} ${new URL(url).pathname}`);
  });
  await page.goto("/admin/users");
  await page.getByRole("navigation", { name: "Khu vực quản trị hệ thống" })
    .getByRole("link", { name: "Năng lực & thẻ mô tả" }).click();
  await expect(page).toHaveURL(/\/admin\/capabilities$/);
  await expect(page.getByRole("heading", { name: "Năng lực & thẻ mô tả" })).toBeVisible();
  return failures;
}

test("mục nằm trong khu quản trị; sinh thẻ còn thiếu rồi thấy thẻ hệ thống song ngữ", async ({ page }) => {
  const failures = await openPage(page);
  await page.getByRole("button", { name: "Sinh thẻ còn thiếu" }).click();
  await expect(page.getByText(/Đã sinh bản nháp/)).toBeVisible();
  await page.getByRole("tab", { name: "Tất cả" }).click();
  const kb = page.getByRole("article").filter({ hasText: "kb:default" }).first();
  await expect(kb).toBeVisible();
  await expect(kb.getByRole("region", { name: "Tiếng Việt" })).toBeVisible();
  await expect(kb.getByRole("region", { name: "English" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(failures, failures.join(", ")).toEqual([]);
});

test("sửa bản EN của một thẻ nháp thành bản nháp mới rồi từ chối nó (đảo được)", async ({ page }) => {
  await openPage(page);
  await page.getByRole("button", { name: "Sinh thẻ còn thiếu" }).click();
  await page.getByLabel("Loại").selectOption("smalltalk");
  const card = page.getByRole("article").first();
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: /^Sửa thẻ/ }).click();
  const enName = card.locator("input[id$='-en-name']");
  await enName.fill(`Small talk (E2E ${Date.now()})`);
  await card.getByRole("button", { name: "Lưu thành bản nháp" }).click();
  await expect(page.getByText(/bản nháp mới/)).toBeVisible();
  const fresh = page.getByRole("article").filter({ hasText: "Đã duyệt bản EN" }).first();
  await fresh.getByRole("button", { name: /^Từ chối thẻ/ }).click();
  await fresh.getByLabel(/Lý do từ chối/).fill(REASON);
  await fresh.getByRole("button", { name: "Xác nhận từ chối" }).click();
  await expect(page.getByText(/Đã từ chối/)).toBeVisible();
});

test("hàng chờ câu ví dụ và danh mục năng lực tải được", async ({ page }) => {
  const failures = await openPage(page);
  await page.getByRole("tab", { name: "Câu ví dụ đề xuất" }).click();
  await expect(page.getByRole("heading", { name: "Câu ví dụ đề xuất" })).toBeVisible();
  await page.getByRole("tab", { name: "Danh mục năng lực" }).click();
  await expect(page.getByRole("heading", { name: "Danh mục năng lực" })).toBeVisible();
  await page.getByRole("tab", { name: "Quy trình" }).click();
  await page.waitForLoadState("networkidle");
  expect(failures, failures.join(", ")).toEqual([]);
});
