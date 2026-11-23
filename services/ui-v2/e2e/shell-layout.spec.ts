/**
 * Khung portal (spec portal-shell-layout T-10 · R-1 · R-2 · R-3 · R-4) — desktop 1440×900, qua
 * ingress thật như các spec parity. Mỗi test dọn các khoá localStorage của khung ở đầu và cuối.
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE, composer } from "./helpers/kb";
import { clearShellStorage, shellPageRoot, topbar } from "./helpers/shell";

test.use({ storageState: AUTH_STATE.lead, viewport: { width: 1440, height: 900 } });

/** Đi tới trang (origin của app) rồi dọn khoá khung; trang chưa render theo khoá cũ nên reload. */
async function freshAt(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await clearShellStorage(page);
  await page.reload();
  await page.waitForLoadState("networkidle");
}

test.afterEach(async ({ page }) => {
  if (page.url().startsWith("http")) await clearShellStorage(page);
});

const bodyBackground = (page: Page) =>
  page.evaluate(() => getComputedStyle(document.body).backgroundColor);

test("R-1: chọn Tối ở Cài đặt ⇒ data-theme=dark, nền khác sáng, giữ sau tải lại", async ({ page }) => {
  await freshAt(page, "/settings");
  const select = page.locator("#settings-theme");
  await select.selectOption("light");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  const lightBg = await bodyBackground(page);

  await select.selectOption("dark");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await page.waitForLoadState("networkidle");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(await bodyBackground(page)).not.toBe(lightBg);
  await expect(page.locator("#settings-theme")).toHaveValue("dark");
});

test("R-3: thanh trên cao 48px", async ({ page }) => {
  await freshAt(page, "/settings");
  const box = await topbar(page).boundingBox();
  expect(box?.height).toBe(48);
});

for (const path of ["/workflows/new", "/workflows/drafts"]) {
  test(`R-3: ${path} không tràn đáy viewport (đáy ≤ innerHeight − 35)`, async ({ page }) => {
    await freshAt(page, path);
    const root = shellPageRoot(page);
    await expect(root).toBeVisible();
    const box = await root.boundingBox();
    const inner = await page.evaluate(() => window.innerHeight);
    expect(box).not.toBeNull();
    expect((box?.y ?? 0) + (box?.height ?? 0)).toBeLessThanOrEqual(inner - 35);
  });
}

test("R-2: thu gọn sidebar ⇒ rộng 64px, giữ sau tải lại, mở lại ⇒ 256px", async ({ page }) => {
  await freshAt(page, "/settings");
  const sidebar = page.locator("#app-sidebar");
  await expect(async () => expect((await sidebar.boundingBox())?.width).toBe(256)).toPass();

  await page.getByRole("button", { name: "Thu gọn thanh bên" }).click();
  // Có hoạt ảnh `transition-[width]` ⇒ chờ giá trị cuối.
  await expect(async () => expect((await sidebar.boundingBox())?.width).toBe(64)).toPass();

  await page.reload();
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("button", { name: "Mở rộng thanh bên" })).toBeVisible();
  await expect(async () => expect((await sidebar.boundingBox())?.width).toBe(64)).toPass();

  await page.getByRole("button", { name: "Mở rộng thanh bên" }).click();
  await expect(async () => expect((await sidebar.boundingBox())?.width).toBe(256)).toPass();
});

test("R-4: ẩn lịch sử Hỏi đáp ⇒ ô soạn rộng thêm ≥ 200px, giữ ẩn sau tải lại", async ({ page }) => {
  await freshAt(page, "/kb-chat");
  const input = composer(page);
  await expect(input).toBeVisible();
  const shown = (await input.boundingBox())?.width ?? 0;
  expect(shown).toBeGreaterThan(0);

  await page.getByRole("button", { name: "Ẩn lịch sử hội thoại" }).click();
  await expect(page.getByRole("button", { name: "Lịch sử" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Câu hỏi mới" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Ẩn lịch sử hội thoại" })).toHaveCount(0);
  await expect(async () => expect(((await input.boundingBox())?.width ?? 0) - shown).toBeGreaterThanOrEqual(200)).toPass();

  await page.reload();
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("button", { name: "Lịch sử" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Ẩn lịch sử hội thoại" })).toHaveCount(0);

  await page.getByRole("button", { name: "Lịch sử" }).click();
  await expect(page.getByRole("button", { name: "Ẩn lịch sử hội thoại" })).toBeVisible();
});
