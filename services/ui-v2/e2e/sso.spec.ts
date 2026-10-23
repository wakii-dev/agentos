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
import {
  AUTH_STATE, HR_USERS, SCOPE, USERS, askAndWait, pickScope,
} from "./helpers/kb";
import { endAllSessions, expectSessionCount, findUser, requireUser, userGrants } from "./helpers/kcAdmin";

const PROVIDERS = [
  { alias: "frt-identity", label: "FPTShop" },
  { alias: "frt-identity-lc", label: "Long Châu" },
] as const;
/** Người dùng của realm `idp-sim` (LOCAL dev credential, `provision-idp-sim.py`). */
const SIM = {
  fptshop: { username: "sim.fptshop", tenant: "fptshop" },
  longchau: { username: "sim.longchau", tenant: "long_chau" },
  nounit: { username: "sim.nounit", tenant: null },
  /** Có tenant, KHÔNG role, không có user seed để auto-link: provisioner xoá bản
   * broker của nó mỗi lần --apply ⇒ mỗi lần chạy là một nhân viên mới tinh. */
  newhire: { username: "sim.newhire", tenant: "fptshop" },
} as const;
const SIM_PASSWORD = "demo";
/** Trang đăng nhập của IdP giả lập — KHÔNG phải trang chọn IdP của realm agentos. */
const SIM_LOGIN = /\/auth\/realms\/idp-sim\/protocol\/openid-connect\/auth/;
const NO_TENANT_TEXT = "Tài khoản chưa được gán đơn vị";
/** BFF cache allow-list 30 s (`authProviders.ts::PROVIDERS_CACHE_TTL_MS`). */
const PROVIDERS_TTL_MS = 30_000;

interface SsoRow { alias: string; label: string; enabled: boolean }
interface AuthMe {
  username: string; name: string; tenant_id: string | null; identity_provider: string | null;
  roles: string[]; capabilities: string[];
}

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

async function passwordLogin(
  page: Page, user: { username: string; password: string } = USERS.lead,
): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Tài khoản", { exact: true }).fill(user.username);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(user.password);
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

// ── Lớp danh tính & quyền (spec v3-identity-access-layer R-6a) ─────────────────
// Chứng minh trên realm THẬT của kind: user SSO mới tinh chỉ có tenant ⇒ quyền nền
// `tenant.member` (kb.read) đủ để hỏi đáp, trang quản trị hiện khung "chưa có quyền",
// API trả 403 có cấu trúc; logout xoá phiên Keycloak (đếm bằng admin API); đổi người
// không bao giờ rơi vào trang lỗi Keycloak.

const NO_PERMISSION_TEXT = "Tài khoản chưa có quyền dùng chức năng này — liên hệ quản trị";
const DIFFERENT_USER_TEXT = /already authenticated as different user/i;
/** Dấu hiệu trang lỗi của Keycloak (theme mặc định). */
const KC_ERROR_TEXT = /We are sorry|kc-error-message|already authenticated as different user/i;
/** Keycloak dùng chung host với Portal, dưới `/auth` (spec cowork-windows R-8;
 * `infra/k8s/local/keycloak-ingress.yaml`) ⇒ nhận diện bằng host Portal + path `/auth`,
 * không bằng host riêng. Cookie Keycloak có path `/auth/realms/<realm>/`; cookie BFF có
 * path `/` hoặc `/bff/auth` ⇒ không lẫn. */
const KC_PATH_PREFIX = "/auth/";

/** Host Portal của lane — cùng nguồn với `playwright.config.ts` (`baseURL`). */
function portalHost(): string {
  const base = test.info().project.use.baseURL;
  if (!base) throw new Error("baseURL not set — run this lane via `make e2e-sso`");
  return new URL(base).hostname;
}

function isKeycloakUrl(url: string): boolean {
  const u = new URL(url);
  return u.hostname === portalHost() && u.pathname.startsWith(KC_PATH_PREFIX);
}

function isKeycloakCookie(c: { domain: string; path: string }): boolean {
  return c.domain.replace(/^\./, "") === portalHost() && `${c.path}/`.startsWith(KC_PATH_PREFIX);
}

async function expectNoPermissionFrame(page: Page, path: string, capability: string): Promise<void> {
  await page.goto(path);
  await expect(page.getByTestId("no-permission")).toBeVisible();
  await expect(page.getByTestId("no-permission-message")).toHaveText(NO_PERMISSION_TEXT);
  await expect(page.getByTestId("no-permission-capability")).toContainText(capability);
}

async function expectPermissionDenied(page: Page, path: string, permission: string): Promise<void> {
  const res = await apiCall<{ code?: string; permission?: string; status?: number }>(page, path);
  expect(res.status, res.text).toBe(403);
  expect(res.body).toMatchObject({ code: "PERMISSION_DENIED", permission, status: 403 });
}

/** Bấm "Đăng xuất" rồi chờ hết chuỗi front-channel (BFF → realm agentos → idp-sim → /login). */
async function ssoLogout(page: Page, alias: string): Promise<void> {
  const brokerDone = page.waitForRequest(new RegExp(`/broker/${alias}/endpoint/logout_response`));
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await brokerDone;
  await page.waitForURL(/agentos\.test:8443\/login/, { timeout: 30_000, waitUntil: "load" });
}

/** Thu mọi trang Keycloak trình duyệt nhận (URL + đoạn thân có dấu hiệu lỗi). */
function watchKeycloakPages(page: Page): { url: string; status: number; error: string | null }[] {
  const seen: { url: string; status: number; error: string | null }[] = [];
  page.on("response", async (r) => {
    if (r.request().resourceType() !== "document" || !isKeycloakUrl(r.url())) return;
    let error: string | null = null;
    if (r.status() < 300 || r.status() >= 400) {
      const body = await r.text().catch(() => "");
      error = KC_ERROR_TEXT.exec(body)?.[0] ?? null;
    }
    seen.push({ url: r.url().split("?")[0], status: r.status(), error });
  });
  return seen;
}

test("R-6a · sim.newhire mới tinh: hỏi đáp được, admin bị chặn + 403, logout ⇒ 0 phiên, rồi sim.fptshop", async ({ page }) => {
  test.setTimeout(420_000);
  const t0 = Date.now();

  await test.step("provisioner giữ sim.newhire mới tinh (không có bản v3 trước SSO)", async () => {
    expect(await findUser(SIM.newhire.username)).toBeNull();
  });

  await test.step("SSO ⇒ Portal; first-broker-login tạo user v3 mới, chỉ có nhóm tenant", async () => {
    await ssoLogin(page, "FPTShop", SIM.newhire.username);
    await expectPortal(page);
    const user = await requireUser(SIM.newhire.username);
    expect(user.createdTimestamp ?? 0).toBeGreaterThanOrEqual(t0 - 5_000);
    expect(await userGrants(SIM.newhire.username)).toEqual({
      realmRoles: [], apiClientRoles: [], groups: ["/chains/" + SIM.newhire.tenant],
    });
    const me = await authMe(page);
    expect(me).toMatchObject({ username: SIM.newhire.username, tenant_id: SIM.newhire.tenant });
    expect(me.roles).toContain("tenant.member");
    expect(me.capabilities).toContain("kb.read");
    expect(me.capabilities).not.toContain("kb.admin");
  });

  await test.step("/kb-chat: gửi câu hỏi ⇒ nhận câu trả lời có căn cứ", async () => {
    await page.goto("/kb-chat");
    await pickScope(page, SCOPE.ict);
    const answer = await askAndWait(page, "Nhân viên ICT trực cuối tuần được nghỉ bù mấy ngày?");
    await expect(answer).toContainText("1 ngày");
    await expect(answer.getByText("QĐ-ICT-01")).toBeVisible();
  });

  await test.step("/kb-admin + /admin/rbac ⇒ khung chưa có quyền; API admin ⇒ 403 PERMISSION_DENIED", async () => {
    await expectNoPermissionFrame(page, "/kb-admin", "kb.admin");
    await expectNoPermissionFrame(page, "/admin/rbac", "rbac.admin");
    await expectPermissionDenied(page, "/kb/collections", "kb.admin");
    await expectPermissionDenied(page, "/admin/policies", "rbac.admin");
  });

  await test.step("logout ⇒ Keycloak đếm 0 phiên của sim.newhire", async () => {
    await page.goto("/overview");
    await expectSessionCount(SIM.newhire.username, 1);
    await ssoLogout(page, "frt-identity");
    await expectSessionCount(SIM.newhire.username, 0);
  });

  await test.step("SSO bằng sim.fptshop ⇒ Portal là sim.fptshop", async () => {
    await ssoButton(page, "FPTShop").click();
    await expect(page).toHaveURL(SIM_LOGIN, { timeout: 30_000 });
    await page.locator("#username").fill(SIM.fptshop.username);
    await page.locator("#password").fill(SIM_PASSWORD);
    await page.locator("#kc-login").click();
    await expectPortal(page);
    const me = await authMe(page);
    expect(me.username).toBe(SIM.fptshop.username);
    await expect(page.getByText(me.name || me.username, { exact: true })).toBeVisible();
  });
});

test("R-6a · đăng nhập mật khẩu → đăng xuất ⇒ Keycloak đếm 0 phiên", async ({ page }) => {
  // User seed không có storageState trong lane này ⇒ dọn phiên sót của lane trước,
  // rồi đo đúng phiên do lần đăng nhập này tạo.
  const user = HR_USERS.approver;
  await endAllSessions(user.username);
  await passwordLogin(page, user);
  await expectPortal(page);
  expect((await authMe(page)).username).toBe(user.username);
  await expectSessionCount(user.username, 1);

  const logout = page.waitForResponse((r) => r.url().endsWith("/bff/auth/logout"));
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  expect((await logout).status()).toBe(204);
  await page.waitForURL(/agentos\.test:8443\/login/, { timeout: 30_000 });
  await expectSessionCount(user.username, 0);
});

test("R-6a · giữ phiên Keycloak của A, SSO bằng B ⇒ Portal là B, không có trang lỗi Keycloak", async ({ page }) => {
  const keycloakPages = watchKeycloakPages(page);
  await ssoLogin(page, "FPTShop", SIM.fptshop.username);
  await expectPortal(page);
  expect((await authMe(page)).username).toBe(SIM.fptshop.username);

  // Chỉ bỏ phiên BFF: cookie phiên + CSRF (non-persistent — đúng thứ mất khi phiên BFF hết
  // hạn / đóng trình duyệt). Cookie SSO của Keycloak (path `/auth/…`) còn nguyên — tình
  // huống "đổi người trên cùng máy" mà không logout. Cookie sổ phiên Keycloak của BFF
  // (persistent, T-4b) cũng còn: xoá cả nó là mô phỏng "xoá dữ liệu site", ca khác.
  const context = page.context();
  await context.clearCookies({ domain: portalHost(), name: /^(__Host-)?agentos_(session|csrf)$/ });
  const portalCookies = (await context.cookies())
    .filter((c) => c.domain === portalHost() && !isKeycloakCookie(c));
  expect(portalCookies.map((c) => c.name)).not.toEqual(
    expect.arrayContaining([expect.stringMatching(/agentos_session$/)]),
  );
  expect(portalCookies.map((c) => c.name)).toEqual(expect.arrayContaining(["__Secure-agentos_idp_session"]));
  const kcCookies = (await context.cookies()).filter(isKeycloakCookie);
  expect(kcCookies.map((c) => c.name)).toEqual(expect.arrayContaining(["KEYCLOAK_IDENTITY"]));

  // Cùng nút/IdP với A: chỉ khác NGƯỜI — đúng ca Keycloak từng báo "already
  // authenticated as different user". BFF gửi prompt=login, broker chuyển tiếp nó ⇒ IdP
  // còn phiên của A nên hiện form "Please re-authenticate" khoá sẵn tên A; người dùng
  // đổi tài khoản bằng nút chuẩn "Restart login" của Keycloak (đi thật, không mô phỏng).
  await page.goto("/login");
  await ssoButton(page, "FPTShop").click();
  await expect(page).toHaveURL(SIM_LOGIN, { timeout: 30_000 });
  await expect(page.getByText("Please re-authenticate to continue")).toBeVisible();
  await page.getByRole("button", { name: "Restart login" }).click();
  await page.locator("#username").fill(SIM.longchau.username);
  await page.locator("#password").fill(SIM_PASSWORD);
  await page.locator("#kc-login").click();
  await expectPortal(page);
  const me = await authMe(page);
  expect(me).toMatchObject({ username: SIM.longchau.username, tenant_id: SIM.longchau.tenant });
  await expect(page.getByText(me.name || me.username, { exact: true })).toBeVisible();

  await expect(page).not.toHaveTitle(KC_ERROR_TEXT);
  expect(keycloakPages.length).toBeGreaterThan(0);
  expect(keycloakPages.filter((p) => p.error !== null || p.status >= 400)).toEqual([]);
  expect(keycloakPages.some((p) => DIFFERENT_USER_TEXT.test(p.error ?? ""))).toBe(false);
});

// ── Phiên Keycloak mà BFF KHÔNG tạo / không còn biết (lỗi CI 2026-10-22, D-4 sửa đổi) ──
// Sổ phiên T-4b chỉ biết phiên do chính BFF tạo trong trình duyệt này. Hai ca dưới để
// lại trong trình duyệt một phiên Keycloak của user LOCAL mà BFF không có bản ghi nào,
// rồi SSO bằng sim.fptshop. Trước bản sửa: kẹt ở `different_user_authenticated` (hoặc,
// không có prompt=login, đăng nhập lặng lẽ thành user local). Sau: lượt dò `prompt=none`
// (`services/bff/src/ssoProbe.ts`) tìm thấy phiên đó và kết thúc nó trước khi sang IdP.

/** Realm agentos trên host Portal (`/auth/…`, cùng origin với `baseURL`). */
function kcRealmBase(): string {
  const base = test.info().project.use.baseURL;
  if (!base) throw new Error("baseURL not set — run this lane via `make e2e-sso`");
  return `${new URL(base).origin}/auth/realms/agentos`;
}

/** Đếm lượt dò: request authorize của client BFF mang `prompt=none` (không hint). */
function watchProbes(page: Page): string[] {
  const probes: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (!isKeycloakUrl(r.url()) || !url.pathname.endsWith("/protocol/openid-connect/auth")) return;
    if (url.searchParams.get("client_id") === "agentos-bff" && url.searchParams.get("prompt") === "none") {
      expect(url.searchParams.has("kc_idp_hint")).toBe(false);
      probes.push(url.pathname);
    }
  });
  return probes;
}

/** Form đăng nhập của realm agentos (KHÔNG phải IdP giả lập). */
async function fillKeycloakForm(page: Page, user: { username: string; password: string }): Promise<void> {
  await expect(page).toHaveURL(/\/auth\/realms\/agentos\/protocol\/openid-connect\/auth/, { timeout: 30_000 });
  await page.locator("#username").fill(user.username);
  await page.locator("#password").fill(user.password);
  await page.locator("#kc-login").click();
}

/** SSO sim.fptshop trong cùng trình duyệt ⇒ Portal là sim.fptshop, không trang lỗi Keycloak. */
async function ssoAsFptshopOverForeignSession(
  page: Page, keycloakPages: ReturnType<typeof watchKeycloakPages>, probes: string[],
): Promise<void> {
  await ssoLogin(page, "FPTShop", SIM.fptshop.username);
  await expectPortal(page);
  const me = await authMe(page);
  expect(me).toMatchObject({ username: SIM.fptshop.username, identity_provider: "frt-identity" });
  await expect(page).not.toHaveTitle(KC_ERROR_TEXT);
  expect(probes.length).toBeGreaterThanOrEqual(1);
  expect(keycloakPages.filter((p) => p.error !== null || p.status >= 400)).toEqual([]);
}

test("D-4 · phiên Keycloak từ client KHÁC (account console) rồi SSO sim.fptshop ⇒ Portal là sim.fptshop, phiên cũ bị đóng", async ({ page }) => {
  const local = HR_USERS.lead;
  await endAllSessions(local.username);
  const keycloakPages = watchKeycloakPages(page);
  const probes = watchProbes(page);

  await test.step("đăng nhập account console của realm agentos (client không phải BFF, cùng lớp với rai-cowork)", async () => {
    await page.goto(`${kcRealmBase()}/account/`);
    await fillKeycloakForm(page, local);
    await expect(page).toHaveURL(/\/auth\/realms\/agentos\/account/, { timeout: 30_000 });
    expect(isKeycloakUrl(page.url())).toBe(true);
    await expectSessionCount(local.username, 1);
    const portal = (await page.context().cookies()).filter((c) => c.domain === portalHost() && !isKeycloakCookie(c));
    expect(portal.map((c) => c.name)).not.toContain("__Secure-agentos_idp_session");
  });

  await test.step("SSO sim.fptshop ⇒ Portal là sim.fptshop; phiên hr.lead đã bị kết thúc", async () => {
    await ssoAsFptshopOverForeignSession(page, keycloakPages, probes);
    await expectSessionCount(local.username, 0);
  });
});

test("D-4 · phiên form Keycloak do BFF tạo, mất cookie sổ, rồi SSO sim.fptshop ⇒ Portal là sim.fptshop", async ({ page }) => {
  const local = HR_USERS.operator;
  await endAllSessions(local.username);
  const keycloakPages = watchKeycloakPages(page);
  const probes = watchProbes(page);

  await test.step("/bff/auth/oidc/start không idp ⇒ form Keycloak ⇒ Portal là user local", async () => {
    await page.goto("/bff/auth/oidc/start");
    await fillKeycloakForm(page, local);
    await expectPortal(page);
    expect((await authMe(page)).username).toBe(local.username);
    await expectSessionCount(local.username, 1);
  });

  await test.step("xoá mọi cookie Portal/BFF (phiên + CSRF + sổ), giữ cookie Keycloak — BFF không còn biết phiên Keycloak", async () => {
    const context = page.context();
    // Keycloak dùng chung host với Portal (R-8): xoá mọi cookie của Portal/BFF, giữ cookie
    // Keycloak (path `/auth/…`) — đúng tình huống "BFF không còn biết phiên Keycloak".
    const isPortalCookie = (c: { domain: string; path: string }) =>
      c.domain.replace(/^\./, "") === portalHost() && !isKeycloakCookie(c);
    for (const c of (await context.cookies()).filter(isPortalCookie)) {
      await context.clearCookies({ name: c.name, domain: c.domain, path: c.path });
    }
    expect((await context.cookies()).filter(isPortalCookie)).toEqual([]);
    const kcCookies = (await context.cookies()).filter(isKeycloakCookie);
    expect(kcCookies.map((c) => c.name)).toEqual(expect.arrayContaining(["KEYCLOAK_IDENTITY"]));
  });

  await test.step("SSO sim.fptshop ⇒ Portal là sim.fptshop; phiên user local đã bị kết thúc", async () => {
    await ssoAsFptshopOverForeignSession(page, keycloakPages, probes);
    await expectSessionCount(local.username, 0);
  });
});
