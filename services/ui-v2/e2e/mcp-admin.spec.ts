/**
 * "Kết nối hệ thống" (spec mcp-enablement R-12) qua ingress thật, quyền `mcp.admin`.
 *
 * Chạy: `npx playwright test --project=mcp-admin` (project đã có trong `playwright.config.ts`);
 * lane `mcp_admin` của `scripts/e2e-local.sh` (`make e2e-mcp-admin`). Mọi thay đổi ở đây đều ĐẢO ĐƯỢC: nhãn công cụ được
 * trả về nhãn gốc, máy chủ thăm dò chỉ bị tắt (xoá mềm) — không đụng tới danh mục mà
 * Golden 2 dùng ngoài một lượt chỉnh rồi trả lại.
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";

const TENANT = "fptshop";
const PROBE = "e2e-probe";
const PROBE_NAME = "Máy chủ thăm dò E2E";
const REASON = "kiểm thử E2E R-12";

test.use({ storageState: AUTH_STATE.admin });

async function openPage(page: Page): Promise<string[]> {
  const failures: string[] = [];
  page.on("response", (r) => {
    const url = r.url();
    if (url.includes("/bff/api/admin/mcp") && r.status() >= 400) failures.push(`${r.status()} ${new URL(url).pathname}`);
  });
  await page.goto("/admin/mcp-servers");
  await expect(page.getByRole("heading", { name: "Kết nối hệ thống" })).toBeVisible();
  await page.getByLabel("Chuỗi (tenant)", { exact: true }).selectOption(TENANT);
  await expect(page.getByText("Cổng MCP:")).toBeVisible();
  return failures;
}

test("mục Kết nối hệ thống có trong khu vực quản trị và tải danh mục thật", async ({ page }) => {
  await page.goto("/admin/users");
  await page.getByRole("navigation", { name: "Khu vực quản trị hệ thống" })
    .getByRole("link", { name: "Kết nối hệ thống" }).click();
  await expect(page).toHaveURL(/\/admin\/mcp-servers$/);
  const failures = await openPage(page);
  await page.waitForLoadState("networkidle");
  expect(failures, failures.join(", ")).toEqual([]);
});

test("làm mới danh mục từ cổng MCP rồi chỉnh nhãn một công cụ và trả về nhãn gốc", async ({ page }) => {
  await openPage(page);
  await page.getByRole("button", { name: "Làm mới danh mục" }).click();
  await expect(page.getByText(/Cổng trả \d+ công cụ/)).toBeVisible();

  const row = page.getByRole("row").filter({ hasText: "mcp:ssc.ticket_create" });
  await row.getByRole("button", { name: "Chỉnh nhãn ticket_create" }).click();
  const form = page.getByRole("form", { name: "Chỉnh nhãn ticket_create" });
  await form.getByLabel("Mức uỷ quyền").selectOption("L4");
  await form.getByLabel(/Lý do/).fill(REASON);
  await form.getByRole("button", { name: "Lưu nhãn" }).click();
  await expect(page.getByText(/Đã đặt “ticket_create”: .* · L4\./)).toBeVisible();
  await expect(row.getByText("Quản trị viên đã chỉnh")).toBeVisible();

  await row.getByRole("button", { name: "Chỉnh nhãn ticket_create" }).click();
  await form.getByLabel(/Lý do/).fill(REASON);
  await form.getByRole("button", { name: "Trả về nhãn gốc" }).click();
  await expect(row.getByText("Quản trị viên đã chỉnh")).toHaveCount(0);
});

test("thêm máy chủ thăm dò rồi tắt nó (có lý do)", async ({ page }) => {
  await openPage(page);
  const card = page.getByRole("region", { name: PROBE_NAME, exact: true });
  if (await card.count() === 0) {
    await page.getByRole("button", { name: "+ Thêm máy chủ" }).click();
    const form = page.getByRole("form", { name: "Thêm máy chủ" });
    await form.getByLabel("Mã máy chủ").fill(PROBE);
    await form.getByLabel("Tên hiển thị").fill(PROBE_NAME);
    await form.getByLabel(/Địa chỉ máy chủ/).fill("https://probe.example.test/mcp");
    await form.getByLabel(/Lý do/).fill(REASON);
    await form.getByRole("button", { name: "Thêm máy chủ" }).click();
    await expect(page.getByText(`Đã thêm máy chủ “${PROBE_NAME}”.`)).toBeVisible();
  }
  if (await card.getByRole("button", { name: "Bật lại" }).count() > 0) {
    await card.getByRole("button", { name: "Bật lại" }).click();
    await card.getByLabel(/Lý do/).fill(REASON);
    await card.getByRole("button", { name: "Xác nhận bật" }).click();
    await expect(card.getByText("Đang bật")).toBeVisible();
  }
  await card.getByRole("button", { name: "Tắt máy chủ" }).click();
  await card.getByRole("alertdialog").getByLabel(/Lý do/).fill(REASON);
  await card.getByRole("button", { name: "Xác nhận tắt" }).click();
  await expect(card.getByText("Đã tắt")).toBeVisible();
});
