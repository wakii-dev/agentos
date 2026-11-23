/**
 * Đăng nhập Portal qua BFF trên realm CI của dev EKS — lane `sso` (GitLab #1594).
 *
 * Port từ lane kind đã xoá ở #1588 (`git show f1b96217^:services/ui-v2/e2e/sso.spec.ts`,
 * spec v3-sso-login T-7 + v3-identity-access-layer R-6a). Bản kind dựng IdP giả lập
 * `idp-sim` trên Keycloak local; dev EKS dùng realm CI (`ain-dev`), không có IdP giả lập, nên:
 *
 *  • chạy THẬT, không cần tài khoản SSO: nút SSO theo allow-list của BFF; IdP lạ ⇒ 400;
 *    nút SSO ⇒ BFF dò phiên (prompt=none, KHÔNG kc_idp_hint) rồi chuyển realm với
 *    `kc_idp_hint=<alias>` + `prompt=login` (rời trang ở đó, không gửi gì cho IdP công ty); đăng nhập
 *    mật khẩu qua BFF; mã lỗi → câu tiếng Việt; phiên sống qua TTL access token (BFF refresh);
 *    đăng xuất xoá phiên BFF.
 *  • cần tài khoản đăng nhập qua SSO công ty (persona `sso.fptshop` / `sso.longchau` có `idp` +
 *    `tenant` trong E2E_PASSWORD_FILE): SKIP KÈM LÝ DO khi file không có (#1596) — báo cáo
 *    hiện "N skipped", không bao giờ tính là xanh. Phần điền form ở trang IdP công ty CHƯA
 *    được chạy lần nào (chưa có tài khoản) — xác nhận khi #1596 có tài khoản.
 *  • KHÔNG port: admin tắt/bật IdP ở /admin/settings (ghi cấu hình dùng chung của env — người
 *    khác đang đăng nhập sẽ mất nút); đếm phiên Keycloak bằng admin API (không có quyền admin
 *    realm CI).
 *
 * Mỗi test dùng context MỚI (không storageState) ⇒ phiên không rò giữa các test.
 */
import { expect, test, type Page, type Request } from "@playwright/test";
import { apiCall } from "./helpers/api";
import { USERS } from "./helpers/kb";
import { openAccountMenu } from "./helpers/shell";
import { ssoAccount, type Account } from "./helpers/target";

interface Provider { alias: string; label: string }
interface AuthMe { username: string; tenant_id: string | null; identity_provider: string | null }

const AUTHORIZE = /\/protocol\/openid-connect\/auth\?/;
const MISCONFIGURED_TEXT = "Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống.";
const NO_TENANT_TEXT = "Tài khoản chưa được gán pháp nhân";
const MISMATCH_TEXT = "Trình duyệt đang giữ phiên đăng nhập của một tài khoản khác.";
/** Longest a lane waits for a token to really expire (the kind realm's TTL was 90 s). */
const MAX_REFRESH_WAIT_S = 600;
const SSO_PERSONAS = ["sso.fptshop", "sso.longchau"] as const;
const NO_SSO_ACCOUNT = (name: string) =>
  `cần tài khoản E2E đăng nhập qua SSO công ty (persona "${name}" có idp + tenant trong ` +
  "E2E_PASSWORD_FILE) — chưa có, GitLab #1596";

test.describe.configure({ mode: "serial" });

function portalOrigin(): string {
  return new URL(test.info().project.use.baseURL ?? "").origin;
}

function ssoButton(page: Page, label: string) {
  return page.getByRole("button", { name: `Đăng nhập ${label}`, exact: true });
}

async function providers(page: Page): Promise<Provider[]> {
  const res = await page.evaluate(async () => {
    const r = await fetch("/bff/auth/providers", { credentials: "same-origin" });
    return { status: r.status, body: (await r.json()) as { providers: Provider[] } };
  });
  expect(res.status).toBe(200);
  return res.body.providers;
}

async function sessionOf(page: Page): Promise<{ status: number; authenticated: boolean }> {
  return page.evaluate(async () => {
    const r = await fetch("/bff/auth/session");
    return { status: r.status, authenticated: ((await r.json()) as { authenticated: boolean }).authenticated };
  });
}

async function authMe(page: Page): Promise<AuthMe> {
  const me = await apiCall<AuthMe>(page, "/auth/me");
  expect(me.status, me.text).toBe(200);
  return me.body as AuthMe;
}

async function expectPortal(page: Page): Promise<void> {
  await expect(page).not.toHaveURL(/\/login/, { timeout: 30_000 });
  await expect(page.getByRole("navigation", { name: "Điều hướng chính" })).toBeVisible();
}

async function passwordLogin(page: Page, user: Account = USERS.lead): Promise<void> {
  await page.goto("/login?method=password");
  await page.getByLabel("Tài khoản", { exact: true }).fill(user.username);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(user.password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
}

// ── không cần tài khoản SSO ──────────────────────────────────────────────────

test("/login hiện một nút SSO cho mỗi IdP trong allow-list của BFF; form mật khẩu ẩn sau liên kết phụ (#2005)", async ({ page }) => {
  await page.goto("/login");
  const list = await providers(page);
  expect(list.length, "realm CI phải có ít nhất một IdP công ty được bật").toBeGreaterThan(0);
  for (const p of list) await expect(ssoButton(page, p.label)).toBeVisible();
  // SSO-first (spec login-sso-first): không có ô mật khẩu cho tới khi người dùng bấm liên kết phụ.
  await expect(page.getByLabel("Tài khoản", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Đăng nhập bằng tài khoản nội bộ", exact: true }).click();
  await expect(page.getByLabel("Tài khoản", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/[?&]method=password/);
  await expect(page.getByRole("button", { name: "Đăng nhập", exact: true })).toBeVisible();
});

test("IdP không có trong allow-list ⇒ BFF trả 400 unknown_idp, không chuyển đi đâu", async ({ page }) => {
  await page.goto("/login");
  const res = await page.evaluate(async () => {
    const r = await fetch("/bff/auth/oidc/start?idp=e2e-no-such-idp", { redirect: "manual" });
    return { status: r.status, body: await r.text() };
  });
  expect(res.status).toBe(400);
  expect(JSON.parse(res.body)).toMatchObject({ error: "invalid_request", reason: "unknown_idp" });
});

test("nút SSO: BFF dò phiên (prompt=none, không hint) rồi chuyển realm với kc_idp_hint + prompt=login", async ({ page }) => {
  await page.goto("/login");
  const [target] = await providers(page);
  // Every hop is recorded from the request events: `page.route` never sees a 302 HOP (the
  // BFF answers /bff/auth/oidc/start with a redirect), so it can neither record nor stop it.
  const seen: URL[] = [];
  page.on("request", (r: Request) => { if (AUTHORIZE.test(r.url())) seen.push(new URL(r.url())); });
  const hinted = page.waitForRequest((r: Request) => AUTHORIZE.test(r.url()) && new URL(r.url()).searchParams.has("kc_idp_hint"));
  await ssoButton(page, target.label).click();
  const sso = new URL((await hinted).url());
  const probe = seen.find((u) => !u.searchParams.has("kc_idp_hint"));
  expect(probe, `lượt dò trước SSO (thấy: ${seen.map((u) => u.search).join(" | ")})`).toBeDefined();
  expect(probe?.searchParams.get("prompt")).toBe("none");
  expect(sso.searchParams.get("kc_idp_hint")).toBe(target.alias);
  expect(sso.searchParams.get("prompt") ?? "").toContain("login");
  expect(sso.searchParams.get("client_id")).toBe(probe?.searchParams.get("client_id"));
  const back = new URL(sso.searchParams.get("redirect_uri") ?? "about:blank");
  // the Portal's own origin (page.url() has already moved on to the company IdP by now)
  expect(back.origin).toBe(portalOrigin());
  expect(back.pathname).toBe("/bff/auth/callback");
  expect(sso.searchParams.get("code_challenge_method")).toBe("S256");
  // The realm now hands over to the company IdP's sign-in page — no account to go further
  // here (that half is the #1596 tests below); leave without submitting anything.
  await page.goto("about:blank");
});

test("đăng nhập mật khẩu qua BFF ⇒ vào Portal, /auth/me đúng người, không có IdP", async ({ page }) => {
  const login = page.waitForResponse((r) => r.url().endsWith("/bff/auth/login"));
  await passwordLogin(page);
  expect((await login).status()).toBe(200);
  await expectPortal(page);
  const me = await authMe(page);
  expect(me.username).toBe(USERS.lead.username);
  expect(me.identity_provider ?? null).toBeNull();
});

test("BFF báo login_misconfigured ⇒ 'Cấu hình đăng nhập chưa đúng', không phải 'sai mật khẩu'", async ({ page }) => {
  // Biên BFF ↔ UI trên bản build đã deploy (đường thật của BFF: test/passwordLogin.test.ts).
  await page.route("**/bff/auth/login", (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: '{"error":"login_misconfigured"}' }));
  await passwordLogin(page);
  await expect(page.getByText(MISCONFIGURED_TEXT)).toBeVisible();
  await expect(page.getByText("Sai tài khoản hoặc mật khẩu")).toHaveCount(0);
  await expect(page).toHaveURL(/\/login/);
});

test("mã lỗi BFF đặt sau callback SSO ⇒ câu chỉ dẫn tiếng Việt, không có phiên", async ({ page }) => {
  for (const [code, text] of [["no_tenant", NO_TENANT_TEXT], ["sso_identity_mismatch", MISMATCH_TEXT]] as const) {
    await page.goto(`/login?error=${code}`);
    await expect(page.getByText(text)).toBeVisible();
    expect((await sessionOf(page)).authenticated).toBe(false);
  }
});

test("phiên vẫn dùng được sau TTL access token (BFF refresh qua client của env)", async ({ page }) => {
  const ttl = Number(process.env.E2E_ACCESS_TTL_S ?? "");
  test.skip(!Number.isFinite(ttl) || ttl <= 0,
    "E2E_ACCESS_TTL_S chưa đặt — chạy qua scripts/e2e-local.sh --only sso (đọc TTL từ token của realm)");
  // The kind realm issued 90 s tokens; the CI realm issues whatever IT is configured for
  // (36 000 s on 2026-10-30). Waiting past a multi-hour TTL is not a lane: report it.
  test.skip(ttl > MAX_REFRESH_WAIT_S,
    `access token của realm sống ${ttl}s (> ${MAX_REFRESH_WAIT_S}s) — không chờ quá hạn được trong ` +
    "một lane; refresh của BFF chỉ còn được kiểm ở unit test services/bff");
  test.setTimeout((ttl + 180) * 1000);
  await passwordLogin(page);
  await expectPortal(page);
  // Quá hạn THẬT (không chỉ vào vùng skew): không refresh ⇒ core trả 401 hết hạn.
  await page.waitForTimeout((ttl + 5) * 1000);
  expect((await authMe(page)).username).toBe(USERS.lead.username);
  expect((await sessionOf(page)).authenticated).toBe(true);
});

test("đăng xuất ⇒ BFF xoá phiên, /auth/me 401, về /login", async ({ page }) => {
  await passwordLogin(page);
  await expectPortal(page);
  const bffLogout = page.waitForResponse((r) => r.url().endsWith("/bff/auth/logout"));
  await openAccountMenu(page);
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  // logoutRoute.ts: 200 + end_session_url when the realm session must be ended by the
  // browser, 204 when the BFF already ended it server-side — both are a done logout.
  expect([200, 204]).toContain((await bffLogout).status());
  const probe = await page.context().newPage();
  await probe.goto("/login");
  expect((await sessionOf(probe)).authenticated).toBe(false);
  expect((await apiCall(probe, "/auth/me")).status).toBe(401);
  await probe.close();
});

// ── cần tài khoản SSO công ty (#1596) ────────────────────────────────────────

/** `/login` → nút của IdP → trang đăng nhập của IdP công ty → điền form. Trang IdP là của
 *  công ty (không phải realm CI): nhận diện bằng ô mật khẩu đầu tiên, điền ô chữ ngay trước. */
async function ssoLogin(page: Page, account: Account): Promise<void> {
  await page.goto("/login");
  const label = (await providers(page)).find((p) => p.alias === account.idp)?.label;
  expect(label, `IdP ${account.idp} có trong allow-list của BFF`).toBeDefined();
  await ssoButton(page, label as string).click();
  const password = page.locator("input[type=password]").first();
  await expect(password).toBeVisible({ timeout: 30_000 });
  expect(new URL(page.url()).origin).not.toBe(portalOrigin());
  await page.locator("input[type=text], input[type=email]").first().fill(account.username);
  await password.fill(account.password);
  await password.press("Enter");
}

for (const persona of SSO_PERSONAS) {
  test(`SSO công ty (${persona}) ⇒ vào Portal, tenant + identity_provider lấy từ token`, async ({ page }) => {
    const account = ssoAccount(persona);
    test.skip(account === undefined, NO_SSO_ACCOUNT(persona));
    await ssoLogin(page, account as Account);
    await expectPortal(page);
    expect(await authMe(page)).toMatchObject({ tenant_id: account?.tenant, identity_provider: account?.idp });
  });
}

test("đăng xuất kết thúc phiên SSO ⇒ bấm lại phải đăng nhập lại ở IdP công ty", async ({ page }) => {
  const account = ssoAccount(SSO_PERSONAS[0]);
  test.skip(account === undefined, NO_SSO_ACCOUNT(SSO_PERSONAS[0]));
  await ssoLogin(page, account as Account);
  await expectPortal(page);
  await openAccountMenu(page);
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await page.waitForURL(/\/login/, { timeout: 30_000 });
  expect((await sessionOf(page)).authenticated).toBe(false);
  const label = (await providers(page)).find((p) => p.alias === account?.idp)?.label as string;
  await ssoButton(page, label).click();
  await expect(page.locator("input[type=password]").first()).toBeVisible({ timeout: 30_000 });
});
