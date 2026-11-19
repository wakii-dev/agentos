/**
 * "Tự duyệt" + "Nhật ký tự duyệt" (spec approval-policy-admin R-1, R-9, R-10) qua ingress thật,
 * quyền `auto_approval.admin`.
 *
 * Chạy: `npx playwright test e2e/admin-auto-approval.spec.ts` (sau project `kb-auth` tạo
 * `e2e/.auth/*.json`). Thay đổi ĐẢO ĐƯỢC: W1-04 `s03_approval` ở `long_chau` được đặt
 * "Theo người đã duyệt quy trình cha" + dự phòng "Cần người duyệt" (đúng luật T-6 cần đặt), rồi
 * nhật ký phải hiện đúng lần đổi đó. Người không phải quản trị nền tảng: không thấy thẻ, API 403.
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";

const STEP_TITLE = "AMS xác nhận phản hồi trước khi gửi requester";
const TENANT_LABEL = /Long Châu/;

async function openAutoApproval(page: Page): Promise<string[]> {
  const failures: string[] = [];
  page.on("response", (r) => {
    const url = r.url();
    if (url.includes("/admin/auto-approval") && r.status() >= 400) failures.push(`${r.status()} ${new URL(url).pathname}`);
  });
  await page.goto("/admin/users");
  await page.getByRole("navigation", { name: "Khu vực quản trị hệ thống" })
    .getByRole("link", { name: "Tự duyệt", exact: true }).click();
  await expect(page).toHaveURL(/\/admin\/auto-approval$/);
  await expect(page.getByRole("heading", { name: "Tự duyệt", exact: true })).toBeVisible();
  return failures;
}

test.describe("quản trị nền tảng", () => {
  test.use({ storageState: AUTH_STATE.admin });

  test("đặt W1-04 theo người duyệt quy trình cha cho Long Châu và thấy trong nhật ký", async ({ page }) => {
    const failures = await openAutoApproval(page);
    await page.getByRole("button", { name: /Điều Phối Ticket AMS/i }).click();
    await page.getByRole("button", { name: `Mở bước duyệt ${STEP_TITLE}` }).click();
    const editor = page.getByRole("region", { name: `Bước duyệt ${STEP_TITLE}` });
    await expect(editor.getByText(/Ghi bằng tài khoản/)).toBeVisible();
    await editor.getByLabel("Theo người đã duyệt quy trình cha").check();
    await editor.getByLabel("Khi quy trình cha không có người duyệt").selectOption("require");
    await editor.getByLabel(TENANT_LABEL).check();
    await editor.getByRole("button", { name: "Lưu cho các chuỗi đã chọn" }).click();
    await expect(editor.getByText(/Đã lưu chế độ cho:/)).toBeVisible();

    await page.getByRole("navigation", { name: "Khu vực quản trị hệ thống" })
      .getByRole("link", { name: "Nhật ký tự duyệt" }).click();
    await expect(page).toHaveURL(/\/admin\/auto-approval-log$/);
    const row = page.getByRole("row").filter({ hasText: "s03_approval" }).first();
    await expect(row.getByText(/Theo người đã duyệt quy trình cha/)).toBeVisible();
    await page.getByRole("tab", { name: "Đã tự duyệt" }).click();
    await page.waitForLoadState("networkidle");
    expect(failures, failures.join(", ")).toEqual([]);
  });
});

test.describe("người không phải quản trị nền tảng", () => {
  test.use({ storageState: AUTH_STATE.lead });

  test("không thấy hai thẻ và API trả 403", async ({ page }) => {
    await page.goto("/admin/auto-approval");
    await expect(page.getByRole("link", { name: "Tự duyệt", exact: true })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Nhật ký tự duyệt" })).toHaveCount(0);
    await expect(page.getByText(/Bạn chưa được cấp quyền auto_approval\.admin/)).toBeVisible();
    const status = await page.evaluate(async () => (await fetch("/bff/api/admin/auto-approval/steps")).status);
    expect(status).toBe(403);
  });
});
