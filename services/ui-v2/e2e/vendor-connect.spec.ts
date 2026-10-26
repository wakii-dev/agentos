/**
 * "Kết nối" tài khoản HÃNG NGOÀI trên Portal (spec mcp-external-gateway T-8 · T-12 · R-5 · R-13)
 * qua ingress thật: Kết nối của tôi → chọn hãng → đồng ý ủy quyền → trang cấp quyền của hãng →
 * hãng đưa trình duyệt về → Portal hoàn tất → dòng "Đang dùng" → "Ngắt kết nối" → "Đã thu hồi".
 *
 * Hãng là `acme-social` — hãng GIẢ (R-13: chỉ hồ sơ + fixture, không code) chạy trên mock vùng
 * ngoài. Trang cấp quyền của hãng nằm NGOÀI hệ thống (trình duyệt không tới được mock trong
 * cụm), nên test đứng vào vai hãng đúng một chỗ: chặn điều hướng tới trang cấp quyền và trả
 * 302 về `redirect_uri` mà chính nền tảng ghi trong URL cấp quyền, kèm `state` của nền tảng và
 * một `code` tổng hợp. Mọi thứ còn lại (callback, đổi code ở worker → cổng ngoài → adapter →
 * mock, vault, thu hồi ở hãng) là đường thật.
 *
 * Dữ liệu do lane `external` dựng trước (`scripts/e2e/external_e2e.py`): hồ sơ hãng đang bật +
 * danh mục vùng ngoài đã làm mới cho tenant của finance.lead.
 *   E2E_EXT_VENDOR  mã hãng (mặc định `acme-social`; thiếu hồ sơ ⇒ test đỏ, không bỏ qua)
 * Chạy: `npx playwright test --project=external`.
 */
import { expect, test } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";
import { apiCall } from "./helpers/api";

const VENDOR = process.env.E2E_EXT_VENDOR ?? "acme-social";
const LABEL = `e2e-ext-${Date.now().toString(36)}`;
const CODE = `SAMPLE-PW-CODE-${Date.now().toString(36)}`;

test.use({ storageState: AUTH_STATE.lead });

interface Conn { id: string; label: string; status: string; server_key: string }

test("Kết nối hãng ngoài → Đang dùng → Ngắt kết nối → Đã thu hồi (không lộ code/token)", async ({ page }) => {
  // the vendor's consent page: answer as the vendor would, to the platform's own redirect_uri
  let authorizeSeen = "";
  await page.route(/^http:\/\/vendor-mock\.agentos-external\.svc\.cluster\.local:8000\//, async (route) => {
    const url = new URL(route.request().url());
    authorizeSeen = url.pathname;
    const back = new URL(url.searchParams.get("redirect_uri") ?? "");
    back.searchParams.set("state", url.searchParams.get("state") ?? "");
    back.searchParams.set("code", CODE);
    await route.fulfill({ status: 302, headers: { location: back.toString() } });
  });

  await page.goto("/my-connections");
  const form = page.getByRole("form", { name: "Kết nối hãng ngoài" });
  await form.getByLabel("Hãng", { exact: true }).selectOption(VENDOR);
  await form.getByLabel("Tên gợi nhớ").fill(LABEL);
  await form.locator("#vendor-consent").check();
  const [complete] = await Promise.all([
    page.waitForResponse((r) => r.url().includes(`/integrations/vendor-oauth/${VENDOR}/complete`), { timeout: 90_000 }),
    form.getByRole("button", { name: /^Kết nối với / }).click(),
  ]);
  expect(authorizeSeen).toContain(`/${VENDOR}/oauth/authorize`);
  expect(complete.status(), await complete.text()).toBe(200);
  const body = await complete.text();
  expect(body).not.toContain(CODE);
  expect(body).not.toMatch(/access_token|refresh_token/);
  await expect(page).toHaveURL(/\/my-connections$/);  // callback params cleared by the router
  await expect(page.getByText(/^Đã kết nối \d+ tài khoản của /)).toBeVisible();

  const row = page.getByRole("row").filter({ hasText: LABEL });
  await expect(row.getByText("Đang dùng")).toBeVisible();
  await expect(row.getByText("Tự làm mới")).toBeVisible();
  expect(await page.content()).not.toContain(CODE);

  const list = await apiCall<{ items: Conn[] }>(page, "/integrations/vendor-oauth");
  const mine = list.body?.items.find((c) => c.label === LABEL && c.server_key === VENDOR);
  expect(mine?.status).toBe("active");
  expect(list.text).not.toMatch(/SAMPLE-[A-Z]+-(ACCESS|REFRESH)/);

  await row.getByRole("button", { name: `Ngắt kết nối ${LABEL}` }).click();
  const [revoke] = await Promise.all([
    page.waitForResponse((r) => r.url().includes(`/integrations/vendor-oauth/connections/${mine?.id}`)
      && r.request().method() === "DELETE", { timeout: 90_000 }),
    row.getByRole("button", { name: `Xác nhận ngắt ${LABEL}` }).click(),
  ]);
  expect(revoke.status(), await revoke.text()).toBe(200);
  expect((await revoke.json()).vendor_revoke).toBe("revoked");
  await expect(row.getByText("Đã thu hồi")).toBeVisible();
});
