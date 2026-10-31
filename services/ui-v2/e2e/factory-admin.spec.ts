/**
 * Nhà máy nhân viên số — màn quản trị qua ingress thật (E2E-4): địa chỉ hệ thống theo môi
 * trường (`/admin/mcp-servers`, admin) và "Kết nối" theo pháp nhân của nhân viên số dùng chung
 * HO (X1, chủ sở hữu finance.lead).
 *
 * Cần dữ liệu đã nạp (factory runbook S-1/S-2): registry `ci` → mock và một nhân viên số
 * dùng chung có bản ở cả fptshop lẫn long_chau, chủ là finance.lead:
 *   E2E_FA_WORKER   mã instance ở chuỗi nhà của chủ (mặc định `wk_ams_w2.fptshop`)
 *   E2E_FA_SERVER   một hệ thống có địa chỉ `ci` (mặc định `tool-87333`)
 * Không có mã truy cập nào được nhập ở đây; ghi chú registry được trả về như cũ.
 */
import { expect, test } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";
import { apiCall } from "./helpers/api";

const WORKER = process.env.E2E_FA_WORKER ?? "wk_ams_w2.fptshop";
const SERVER = process.env.E2E_FA_SERVER ?? "tool-87333";

interface EndpointRow { base_url: string; notes: string; status: string }
interface EndpointList {
  active_environment: string | null;
  servers: { server_key: string; environments: Record<string, EndpointRow | null>; active: { base_url: string } | null }[];
}

test.describe.serial("địa chỉ hệ thống theo môi trường (admin)", () => {
  test.use({ storageState: AUTH_STATE.admin });
  let original = "";

  test.afterAll(async ({ browser }) => {
    const page = await browser.newPage({ storageState: AUTH_STATE.admin });
    await page.goto("/admin/mcp-servers");
    await apiCall(page, `/admin/mcp/endpoints/${SERVER}/ci`, {
      method: "PUT", body: { notes: original, reason: "e2e factory-admin: trả ghi chú cũ" },
    });
    await page.close();
  });

  test("bảng đang ở CI và gọi đúng địa chỉ mock", async ({ page }) => {
    await page.goto("/admin/mcp-servers");
    const panel = page.getByRole("region", { name: "Địa chỉ hệ thống theo môi trường" });
    await expect(panel.getByText("CI", { exact: true }).first()).toBeVisible();
    const list = (await apiCall<EndpointList>(page, "/admin/mcp/endpoints")).body!;
    expect(list.active_environment).toBe("ci");
    const srv = list.servers.find((s) => s.server_key === SERVER)!;
    original = srv.environments.ci!.notes;
    const row = panel.getByRole("row").filter({ has: page.getByRole("cell", { name: SERVER, exact: true }) });
    // the URL shows twice: in the CI cell and in "Đang gọi" (the last column) — check the latter
    await expect(row.getByRole("cell").last().getByText(srv.active!.base_url)).toBeVisible();
  });

  test("sửa ghi chú CI qua form ⇒ lưu + API thấy bản mới", async ({ page }) => {
    await page.goto("/admin/mcp-servers");
    await page.getByRole("button", { name: `Sửa ${SERVER} ở CI` }).click();
    const form = page.getByRole("form", { name: `Sửa ${SERVER} ở CI` });
    const note = `E2E-4 ${Date.now().toString(36)}`;
    await form.getByLabel("Ghi chú").fill(note);
    await form.getByLabel("Lý do (ghi vào nhật ký kiểm toán)").fill("e2e factory-admin: sửa ghi chú");
    await form.getByRole("button", { name: "Lưu địa chỉ" }).click();
    await expect(page.getByText(`Đã lưu địa chỉ ${SERVER} ở CI.`)).toBeVisible();
    const list = (await apiCall<EndpointList>(page, "/admin/mcp/endpoints")).body!;
    expect(list.servers.find((s) => s.server_key === SERVER)!.environments.ci!.notes).toBe(note);
  });
});

test.describe("Kết nối theo pháp nhân — nhân viên số dùng chung HO (X1)", () => {
  test.use({ storageState: AUTH_STATE.lead });

  test("Kết nối của tôi: ô Pháp nhân đổi danh sách sang chuỗi khác", async ({ page }) => {
    await page.goto("/my-connections");
    const picker = page.getByLabel("Pháp nhân", { exact: true });
    await expect(picker).toBeVisible();
    const [resp] = await Promise.all([
      page.waitForResponse((r) => r.url().includes("/mcp/credentials?tenant=long_chau") && r.status() === 200),
      picker.selectOption("long_chau"),
    ]);
    const body = await resp.json();
    expect(body.tenant_id).toBe("long_chau");
    expect(body.items.length).toBeGreaterThan(0);
  });

  test("hồ sơ nhân viên số: một khối Kết nối cho mỗi pháp nhân", async ({ page }) => {
    await page.goto(`/workforce/${encodeURIComponent(WORKER)}`);
    await expect(page.getByRole("heading", { name: "Kết nối hệ thống" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Pháp nhân fptshop" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Pháp nhân long_chau" })).toBeVisible();
  });
});
