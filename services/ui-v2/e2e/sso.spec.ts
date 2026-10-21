/**
 * SSO công ty qua BFF — spec v3-sso-login T-7 (phần kind), R-2 · R-3 · R-4 · R-5 · R-8.
 *
 * Chạy trên cụm kind THẬT qua ingress. "SSO công ty" là IdP giả lập: realm
 * `idp-sim` trên chính Keycloak local, broker vào realm `agentos` dưới đúng alias
 * của CI (`frt-identity`, `frt-identity-lc`) — dựng bằng
 * `infra/keycloak/provision-idp-sim.py --apply`. Mỗi test dùng một browser
 * context MỚI (không storageState) ⇒ phiên Keycloak/BFF của test này không rò
 * sang test khác.
 *
 * Allow-list (R-8) được đặt qua API admin THẬT ở `beforeAll` (alias phải có trên
 * realm mới lưu được ⇒ đồng thời kiểm biên realm ↔ core).
 */
import { expect, test, type Browser, type Page } from "@playwright/test";
import { apiCall } from "./helpers/api";
import { AUTH_STATE, USERS } from "./helpers/kb";

const PROVIDERS = [
  { alias: "frt-identity", label: "FPTShop" },
  { alias: "frt-identity-lc", label: "Long Châu" },
] as const;
/** Người dùng của realm `idp-sim` (LOCAL dev credential, `provision-idp-sim.py`). */
const SIM = {
  fptshop: { username: "sim.fptshop", tenant: "fptshop" },
  longchau: { username: "sim.longchau", tenant: "long_chau" },
  nounit: { username: "sim.nounit", tenant: null },
} as const;
const SIM_PASSWORD = "demo";
/** Trang đăng nhập của IdP giả lập — KHÔNG phải trang chọn IdP của realm agentos. */
const SIM_LOGIN = /\/auth\/realms\/idp-sim\/protocol\/openid-connect\/auth/;
const NO_TENANT_TEXT = "Tài khoản chưa được gán đơn vị";
/** BFF cache allow-list 30 s (`authProviders.ts::PROVIDERS_CACHE_TTL_MS`). */
const PROVIDERS_TTL_MS = 30_000;

interface SsoRow { alias: string; label: string; enabled: boolean }
interface AuthMe { username: string; tenant_id: string | null; identity_provider: string | null }

async function asAdmin<T>(browser: Browser, fn: (page: Page) => Promise<T>): Promise<T> {
  const context = await browser.newContext({ storageState: AUTH_STATE.admin });
  const page = await context.newPage();
  try {
    await page.goto("/admin/settings");
    return await fn(page);
  } finally {
    await context.close();
  }
}

/** Mọi IdP của lane có mặt và đang BẬT (idempotent; lỗi ⇒ fail loud). */
async function ensureAllowList(page: Page): Promise<void> {
  const list = await apiCall<{ providers: SsoRow[] }>(page, "/admin/sso-providers");
  expect(list.status, list.text).toBe(200);
  for (const [order, p] of PROVIDERS.entries()) {
    const row = list.body?.providers.find((r) => r.alias === p.alias);
    const res = row === undefined
      ? await apiCall(page, "/admin/sso-providers", { method: "POST", body: { ...p, enabled: true, order } })
      : row.enabled && row.label === p.label
        ? null
        : await apiCall(page, `/admin/sso-providers/${p.alias}`, {
          method: "PATCH", body: { enabled: true, label: p.label },
        });
    if (res !== null) expect([200, 201], res.text).toContain(res.status);
  }
}

function ssoButton(page: Page, label: string) {
  return page.getByRole("button", { name: `Đăng nhập ${label}`, exact: true });
}

/** `/login` → nút SSO → trang IdP giả lập → đăng nhập. Trả về khi đã rời IdP. */
async function ssoLogin(page: Page, label: string, username: string): Promise<void> {
  await page.goto("/login");
  await ssoButton(page, label).click();
  await expect(page).toHaveURL(SIM_LOGIN, { timeout: 30_000 });
  await page.locator("#username").fill(username);
  await page.locator("#password").fill(SIM_PASSWORD);
  await page.locator("#kc-login").click();
}

async function expectPortal(page: Page): Promise<void> {
  await expect(page).toHaveURL(/^https:\/\/agentos\.test:8443\/(?!login)/, { timeout: 30_000 });
  await expect(page.getByRole("navigation", { name: "Điều hướng chính" })).toBeVisible();
}

/** BFF không giữ phiên nào. `/bff/auth/session` là public: không có phiên ⇒ 200
 * `{authenticated:false}` (`services/bff/src/authRoutes.ts`) — kiểm body, không phải status. */
async function expectNoSession(page: Page): Promise<void> {
  const session = await page.evaluate(async () => {
    const r = await fetch("/bff/auth/session");
    return { status: r.status, body: (await r.json()) as { authenticated: boolean } };
  });
  expect(session).toEqual({ status: 200, body: { authenticated: false } });
}

async function authMe(page: Page): Promise<AuthMe> {
  const me = await apiCall<AuthMe>(page, "/auth/me");
  expect(me.status, me.text).toBe(200);
  return me.body as AuthMe;
}

test.describe.configure({ mode: "serial" });

/** Chờ BFF phục vụ đúng allow-list vừa đặt: nó cache `PROVIDERS_TTL_MS`, nên một lần
 * đọc trước đó (danh sách cũ/rỗng) còn hiệu lực tới hết TTL. Quá hạn ⇒ fail loud. */
async function waitForBffAllowList(page: Page): Promise<void> {
  await expect(async () => {
    // Gọi TRONG trang (như `helpers/api.ts`): `page.request` chạy ở Node, không có
    // host-resolver-rules của browser ⇒ không phân giải được `agentos.test`.
    const res = await page.evaluate(async () => {
      const r = await fetch("/bff/auth/providers", { credentials: "same-origin" });
      return { status: r.status, body: (await r.json()) as { providers: { alias: string; label: string }[] } };
    });
    expect(res.status).toBe(200);
    expect(res.body.providers).toEqual(expect.arrayContaining(PROVIDERS.map((p) => ({ ...p }))));
  }).toPass({ timeout: PROVIDERS_TTL_MS + 20_000, intervals: [2_000, 5_000] });
}

test.beforeAll(async ({ browser }) => {
  await asAdmin(browser, async (page) => {
    await ensureAllowList(page);
    await waitForBffAllowList(page);
  });
});

test("/login hiện một nút SSO cho mỗi IdP đang bật, form mật khẩu vẫn còn", async ({ page }) => {
  await page.goto("/login");
  for (const p of PROVIDERS) await expect(ssoButton(page, p.label)).toBeVisible();
  await expect(page.getByLabel("Tài khoản", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Đăng nhập", exact: true })).toBeVisible();
});

test("nút SSO đi thẳng tới trang IdP (kc_idp_hint bỏ qua trang chọn của Keycloak)", async ({ page }) => {
  await page.goto("/login");
  await ssoButton(page, "FPTShop").click();
  await expect(page).toHaveURL(SIM_LOGIN, { timeout: 30_000 });
  // Trang chọn IdP của realm agentos có nút "FRT ID - …"; trang IdP thì không.
  await expect(page.locator("#username")).toBeVisible();
  await expect(page.getByText("FRT ID - Long Châu")).toHaveCount(0);
});

test("đăng nhập SSO ⇒ vào Portal, tenant lấy từ claim tenantid (không theo nút bấm)", async ({ page }) => {
  await ssoLogin(page, "FPTShop", SIM.fptshop.username);
  await expectPortal(page);
  const me = await authMe(page);
  expect(me).toMatchObject({ tenant_id: SIM.fptshop.tenant, identity_provider: "frt-identity" });
});

test("người Long Châu bấm nút FPTShop vẫn vào đúng tenant long_chau", async ({ page }) => {
  await ssoLogin(page, "FPTShop", SIM.longchau.username);
  await expectPortal(page);
  expect((await authMe(page)).tenant_id).toBe(SIM.longchau.tenant);
});

test("người không có tenantid ⇒ 'Tài khoản chưa được gán đơn vị', không có phiên", async ({ page }) => {
  await ssoLogin(page, "Long Châu", SIM.nounit.username);
  await expect(page).toHaveURL(/\/login\?error=no_tenant/, { timeout: 30_000 });
  await expect(page.getByText(NO_TENANT_TEXT)).toBeVisible();
  await expectNoSession(page);
});

test("đăng xuất kết thúc phiên SSO ⇒ bấm lại phải đăng nhập lại ở IdP", async ({ page }) => {
  await ssoLogin(page, "FPTShop", SIM.fptshop.username);
  await expectPortal(page);
  // Đăng xuất là chuỗi nhiều bước: POST /bff/auth/logout (BFF xoá phiên RỒI mới trả
  // end_session_url) → logout realm agentos → logout idp-sim → broker logout_response →
  // /login. Đọc phiên ở một trang probe riêng (trang chính còn đang chuyển hướng), rồi
  // chờ hết chuỗi trước khi bấm lại.
  const bffLogout = page.waitForResponse((r) => r.url().endsWith("/bff/auth/logout"));
  const brokerDone = page.waitForRequest(/\/broker\/frt-identity\/endpoint\/logout_response/);
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  expect((await bffLogout).status()).toBe(200);
  const probe = await page.context().newPage();
  await probe.goto("/login");
  await expectNoSession(probe);
  await probe.close();
  await brokerDone;
  await page.waitForURL(/agentos\.test:8443\/login/, { timeout: 30_000, waitUntil: "load" });

  await ssoButton(page, "FPTShop").click();
  await expect(page).toHaveURL(SIM_LOGIN, { timeout: 30_000 });
  await expect(page.locator("#username")).toBeVisible();
});

test("admin tắt một IdP ở /admin/settings ⇒ nút của nó biến khỏi /login", async ({ browser, page }) => {
  const target = PROVIDERS[1];
  try {
    await asAdmin(browser, async (admin) => {
      const panel = admin.getByRole("region", { name: "Đăng nhập SSO" });
      await expect(panel.getByText(target.alias, { exact: true })).toBeVisible();
      const toggle = admin.locator(`#sso-${target.alias}-enabled`);
      await expect(toggle).toBeChecked();
      // Ô bám giá trị server (`SsoProvidersPanel`: `checked={provider.enabled}`, khoá khi
      // đang lưu) ⇒ chỉ đổi SAU khi PATCH + refetch xong; `uncheck()` đòi đổi ngay nên
      // dùng `click()` rồi chờ trạng thái đã lưu ở hai assertion dưới.
      await toggle.click();
      await expect(admin.getByText(`Đã lưu “${target.label}” (${target.alias}).`)).toBeVisible();
      await expect(toggle).not.toBeChecked();
    });
    // Không redeploy: chờ quá TTL cache của BFF rồi tải lại /login.
    await expect(async () => {
      await page.goto("/login");
      await expect(ssoButton(page, PROVIDERS[0].label)).toBeVisible();
      await expect(ssoButton(page, target.label)).toHaveCount(0);
    }).toPass({ timeout: PROVIDERS_TTL_MS + 20_000, intervals: [2_000, 5_000] });
  } finally {
    await asAdmin(browser, ensureAllowList);
  }
});

// ── Đăng nhập mật khẩu qua MỘT client `agentos-bff` (fix/v3-login-single-client) ──
// Lane `sso` chạy `provision-bff-client.py --apply` trước Playwright: nó fail-loud nếu
// BFF không cấu hình `agentos-bff`, nếu password grant trên client đó không chạy, hoặc
// nếu `expires_in` khác LOCAL_ACCESS_TTL_S. Nên ba test dưới chạy đúng đường của CI.

/** `provision-bff-client.py::LOCAL_ACCESS_TOKEN_LIFESPAN_S` — TTL access token local. */
const LOCAL_ACCESS_TTL_S = 90;
const MISCONFIGURED_TEXT = "Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống.";

async function passwordLogin(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Tài khoản", { exact: true }).fill(USERS.lead.username);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(USERS.lead.password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
}

test("đăng nhập mật khẩu đi qua client agentos-bff ⇒ vào Portal", async ({ page }) => {
  const login = page.waitForResponse((r) => r.url().endsWith("/bff/auth/login"));
  await passwordLogin(page);
  expect((await login).status()).toBe(200);
  await expectPortal(page);
  expect((await authMe(page)).username).toBe(USERS.lead.username);
});

test("BFF báo login_misconfigured ⇒ 'Cấu hình đăng nhập chưa đúng', không phải 'sai mật khẩu'", async ({ page }) => {
  // Mô phỏng đúng response 503 của BFF khi Keycloak từ chối client/grant (đường thật
  // ở BFF: test/passwordLogin.test.ts; ở core: test_auth_keycloak_errors.py). Ở đây
  // kiểm biên BFF ↔ UI trên bản build đã deploy.
  await page.route("**/bff/auth/login", (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: '{"error":"login_misconfigured"}' }));
  await passwordLogin(page);
  await expect(page.getByText(MISCONFIGURED_TEXT)).toBeVisible();
  await expect(page.getByText("Sai tài khoản hoặc mật khẩu")).toHaveCount(0);
  await expect(page).toHaveURL(/\/login/);
});

test("phiên vẫn dùng được sau TTL access token (BFF refresh qua agentos-bff)", async ({ page }) => {
  test.setTimeout((LOCAL_ACCESS_TTL_S + 120) * 1000);
  await passwordLogin(page);
  await expectPortal(page);
  // Quá hạn THẬT (không chỉ vào vùng skew 60 s): không refresh ⇒ core trả 401 hết hạn.
  await page.waitForTimeout((LOCAL_ACCESS_TTL_S + 5) * 1000);
  expect((await authMe(page)).username).toBe(USERS.lead.username);
  const session = await page.evaluate(async () => (await (await fetch("/bff/auth/session")).json()) as { authenticated: boolean });
  expect(session.authenticated).toBe(true);
});
