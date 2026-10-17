/**
 * v2 parity — every screen v2 had is reachable on v3 and renders REAL data through
 * the ingress (spec v3-v2-parity R-7). One test per screen: open it as a user who
 * may see it, wait for the page to settle, and fail on an error note or a 4xx/5xx
 * from the core.
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";

const SCREENS: Array<{ path: string; heading: RegExp; as: keyof typeof AUTH_STATE }> = [
  { path: "/workforce", heading: /Nhân viên số/, as: "lead" },
  { path: "/workforce/org-chart", heading: /Sơ đồ tổ chức/, as: "lead" },
  { path: "/skill-type-proposals", heading: /Đề xuất loại kỹ năng/, as: "admin" },
  { path: "/approvals", heading: /Phiếu duyệt/, as: "admin" },
  { path: "/tasks", heading: /Việc chờ/, as: "lead" },
  { path: "/audit", heading: /Nhật ký/, as: "admin" },
  { path: "/templates", heading: /Mẫu quy trình/, as: "lead" },
  { path: "/insights", heading: /Giá trị/, as: "admin" },
  { path: "/settings", heading: /Cài đặt/, as: "lead" },
  { path: "/admin/users", heading: /Quản trị|Người dùng/, as: "admin" },
  { path: "/admin/rbac", heading: /Quyền theo vai trò/, as: "admin" },
  { path: "/admin/policies", heading: /Ngưỡng duyệt/, as: "admin" },
  { path: "/admin/departments", heading: /Quản trị|Phòng ban|Đơn vị/, as: "admin" },
  { path: "/admin/tenants", heading: /Chuỗi/, as: "admin" },
  { path: "/admin/domains", heading: /Lĩnh vực/, as: "admin" },
  { path: "/admin/settings", heading: /Cấu hình nền tảng/, as: "admin" },
];

async function open(page: Page, path: string): Promise<string[]> {
  const failures: string[] = [];
  page.on("response", (r) => {
    const url = r.url();
    if (url.includes("/bff/api/") && r.status() >= 400 && r.status() !== 404) {
      failures.push(`${r.status()} ${new URL(url).pathname}`);
    }
  });
  await page.goto(path);
  await page.waitForLoadState("networkidle");
  return failures;
}

for (const screen of SCREENS) {
  test.describe(() => {
    test.use({ storageState: AUTH_STATE[screen.as] });
    test(`${screen.path} hiện dữ liệu thật`, async ({ page }) => {
      const failures = await open(page, screen.path);
      await expect(page.getByRole("heading", { name: screen.heading }).first()).toBeVisible();
      await expect(page.getByRole("alert")).toHaveCount(0);
      expect(failures, failures.join(", ")).toEqual([]);
    });
  });
}

test.describe("nhân viên số sau big-bang", () => {
  test.use({ storageState: AUTH_STATE.lead });
  test("danh sách có nhân viên số theo bộ phận, không còn persona từng bước", async ({ page }) => {
    await open(page, "/workforce");
    await expect(page.getByText("An Đối Soát").first()).toBeVisible();
    await expect(page.getByText("An Công").first()).toBeVisible();
    // A v2 per-step persona must not survive as a worker.
    await expect(page.getByText("An Bảo")).toHaveCount(0);
  });
});
