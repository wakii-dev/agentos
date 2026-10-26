/**
 * "Kết nối của tôi" → gắn từng bước → phát hành (spec mcp-enabler T-7 · R-11) qua ingress thật.
 *
 * Kịch bản: chủ sở hữu (finance.lead) đăng ký mã truy cập TỔNG HỢP cho hệ thống
 * `skill_owner_secret` → trang cài đặt quy trình báo thiếu kết nối đúng kỹ năng + hệ thống →
 * phát hành bị từ chối với chính câu đó → gắn kết nối cho từng bước (tab "Kết nối") →
 * phát hành xanh. Dọn: thu hồi quy trình (deprecate) + thu hồi kết nối.
 *
 * Cần dữ liệu do lane dựng trước (seed pack trên kind, quy trình chưa phát hành, chủ là
 * finance.lead, có ≥1 bước gọi máy chủ `skill_owner_secret` — mock jira-confluence):
 *   E2E_MC_WORKFLOW_ID   mã quy trình (bắt buộc; thiếu ⇒ bỏ qua cả file)
 *   E2E_MC_SERVER        mã máy chủ (mặc định `jira-confluence`)
 * Mã truy cập là chuỗi tổng hợp sinh tại chỗ, KHÔNG phải mã thật.
 *
 * Chạy: `npx playwright test --project=mcp-credentials` (project do orchestrator thêm vào
 * `playwright.config.ts` — xem handoff stage-0c-portal "Integration requests").
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";
import { apiCall } from "./helpers/api";

const WORKFLOW = process.env.E2E_MC_WORKFLOW_ID ?? "";
const SERVER = process.env.E2E_MC_SERVER ?? "jira-confluence";
const LABEL = `e2e-mc-${Date.now().toString(36)}`;
const SYNTHETIC_PAT = `e2e-synthetic-${Math.random().toString(36).slice(2, 12)}`;

test.use({ storageState: AUTH_STATE.lead });
test.skip(!WORKFLOW, "E2E_MC_WORKFLOW_ID chưa đặt — lane mcp_credentials dựng quy trình trước");

interface Readiness {
  workflow_name: string;
  ready: boolean;
  usages: { usage_id: string; status: string; message: string | null }[];
}

async function readiness(page: Page): Promise<Readiness> {
  const r = await apiCall<Readiness>(page, `/mcp/credentials/workflows/${encodeURIComponent(WORKFLOW)}`);
  expect(r.status, r.text).toBe(200);
  return r.body as Readiness;
}

test.describe.serial("đăng ký → gắn → phát hành", () => {
  let credentialId = "";

  test.afterAll(async ({ browser }) => {
    const page = await browser.newPage({ storageState: AUTH_STATE.lead });
    await page.goto("/my-connections");
    await apiCall(page, `/workflows/${encodeURIComponent(WORKFLOW)}/deprecate`, {
      method: "POST", body: { reason: "e2e mcp-credentials lane artefact" },
    });
    if (credentialId) await apiCall(page, `/mcp/credentials/${credentialId}`, { method: "DELETE" });
    await page.close();
  });

  test("đăng ký kết nối ở Kết nối của tôi (mã không hiện lại)", async ({ page }) => {
    await page.goto("/workflows");
    await page.getByRole("link", { name: "Kết nối của tôi" }).click();
    await expect(page).toHaveURL(/\/my-connections$/);
    const form = page.getByRole("form", { name: "Đăng ký kết nối" });
    await form.getByLabel("Hệ thống", { exact: true }).selectOption(SERVER);
    await form.getByLabel("Tên gợi nhớ").fill(LABEL);
    await form.getByLabel("Mã truy cập cá nhân (PAT)").fill(SYNTHETIC_PAT);
    // X1 added "Đăng ký cùng mã cho cả đơn vị…": the consent box is the one to tick
    await form.locator("#cred-consent").check();
    const [resp] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/mcp/credentials") && r.request().method() === "POST"),
      form.getByRole("button", { name: "Lưu kết nối" }).click(),
    ]);
    expect(resp.status()).toBe(201);
    expect(await resp.text()).not.toContain(SYNTHETIC_PAT);
    credentialId = (await resp.json()).id;
    await expect(page.getByText(/Mã truy cập không hiển thị lại/)).toBeVisible();
    await expect(page.getByRole("cell", { name: new RegExp(`^${LABEL}`) }).first()).toBeVisible();
    expect(await page.content()).not.toContain(SYNTHETIC_PAT);
  });

  test("thiếu kết nối ⇒ phát hành đỏ với câu báo đúng kỹ năng", async ({ page }) => {
    await page.goto(`/workflows/${encodeURIComponent(WORKFLOW)}/detail`);
    await expect(page.getByRole("heading", { name: "Kết nối hệ thống của từng bước" })).toBeVisible();
    await expect(page.getByText("Chưa sẵn sàng")).toBeVisible();
    const before = await readiness(page);
    const message = before.usages.find((u) => u.status !== "ready")?.message ?? "";
    expect(message).toMatch(/^Kỹ năng '.+' của quy trình '.+'/);
    await expect(page.getByText(message).first()).toBeVisible();
    const refused = await apiCall(page, `/workflows/${encodeURIComponent(WORKFLOW)}/publish`, { method: "POST" });
    expect(refused.status, refused.text).toBeGreaterThanOrEqual(400);
    expect(refused.text).toContain(message.split(" chưa ")[0]);
  });

  test("gắn kết nối cho từng bước ⇒ phát hành xanh", async ({ page }) => {
    await page.goto(`/workflows/${encodeURIComponent(WORKFLOW)}/detail`);
    const usages = (await readiness(page)).usages.filter((u) => u.status !== "ready");
    for (const usage of usages) {
      const row = page.getByRole("listitem").filter({ hasText: usage.usage_id });
      await row.getByRole("button", { name: "Kết nối" }).click();
      await row.getByLabel(`Kết nối cho bước ${usage.usage_id}`).selectOption(credentialId);
      await row.getByRole("button", { name: "Gắn kết nối" }).click();
    }
    await expect(page.getByText("Sẵn sàng", { exact: true })).toBeVisible();
    expect((await readiness(page)).ready).toBe(true);
    const published = await apiCall(page, `/workflows/${encodeURIComponent(WORKFLOW)}/publish`, { method: "POST" });
    expect(published.status, published.text).toBe(200);
  });
});
