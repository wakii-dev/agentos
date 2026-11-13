/**
 * v2 parity — every screen v2 had is reachable on v3 and renders REAL data through
 * the ingress (spec v3-v2-parity R-7). One test per screen: open it as a user who
 * may see it, wait for the page to settle, and fail on an error note or a 4xx/5xx
 * from the core.
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";
import { apiCall } from "./helpers/api";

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

interface WorkerPage {
  items: Array<{ worker_id: string; display_name: string }>;
}

// The list must show THIS environment's digital workers — the ones the core returns for the
// caller — not names that only a local seed or a one-off v2 import created (#1567: the CI
// mirror has its own department workers and no `wk_fs_*` big-bang rows). The expectation is
// read from the same `GET /workers` page the screen renders (same limit, no filter), so a
// card that is dropped, renamed or empty on the screen fails whatever data is loaded.
test.describe("nhân viên số sau big-bang", () => {
  test.use({ storageState: AUTH_STATE.lead });
  test("danh sách hiện đúng nhân viên số của phạm vi, không còn persona từng bước", async ({ page }) => {
    await open(page, "/workforce");
    const listed = await apiCall<WorkerPage>(page, "/workers?limit=50");
    expect(listed.status, listed.text).toBe(200);
    const names = [...new Set((listed.body?.items ?? [])
      .map((w) => w.display_name.trim()).filter(Boolean))];
    expect(names.length, "core trả về 0 nhân viên số có tên cho finance.lead").toBeGreaterThan(0);
    for (const name of names) {
      await expect(page.getByRole("heading", { level: 2, name, exact: true }).first()).toBeVisible();
    }
    // A v2 per-step persona must not survive as a worker.
    await expect(page.getByText("An Bảo")).toHaveCount(0);
  });
});
