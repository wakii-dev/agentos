/**
 * Đọc trạng thái THẬT của Keycloak kind trong lane `sso` (spec v3-identity-access-layer
 * R-6a): số phiên của một user sau logout, user mới tinh do first-broker-login tạo, nhóm
 * và role của nó. Không có cách nào khác chứng minh "logout ⇒ 0 phiên Keycloak": BFF chỉ
 * biết phiên của chính nó.
 *
 * Kết nối: `scripts/e2e-local.sh::lane_sso` mở port-forward riêng tới `svc/keycloak`
 * (ns agentos-infra) và truyền `E2E_KC_ADMIN_URL` + `E2E_KC_ADMIN_PASSWORD` (Secret
 * `keycloak`/`admin-password`) qua env — mật khẩu không bao giờ in ra, không nằm trên
 * argv. Gọi từ Node (`fetch`), không qua trình duyệt: đây là API quản trị, không phải
 * đường của người dùng. Thiếu env ⇒ fail loud (không skip): lane này PHẢI đo được.
 *
 * Chỉ nhận URL loopback (port-forward của lane) — không bao giờ chạm Keycloak khác.
 */
import { expect } from "@playwright/test";

export const V3_REALM = "agentos";
/** Client chứa role ứng dụng v3 (`provision_ain_realm.py` desired state). */
const API_CLIENT = "agentos-api";
/** Composite mặc định Keycloak gán cho mọi user — KHÔNG phải role ứng dụng. */
const DEFAULT_REALM_ROLE = `default-roles-${V3_REALM}`;

interface KcUser { id: string; username: string; email?: string; createdTimestamp?: number }
interface KcSession { id: string; start: number; clients?: Record<string, string> }
interface KcRole { name: string }
interface KcGroup { path: string }

function config(): { base: string; password: string } {
  const base = process.env.E2E_KC_ADMIN_URL ?? "";
  const password = process.env.E2E_KC_ADMIN_PASSWORD ?? "";
  if (!base || !password) {
    throw new Error(
      "E2E_KC_ADMIN_URL / E2E_KC_ADMIN_PASSWORD not set — run this lane via `make e2e-sso` "
      + "(scripts/e2e-local.sh opens the Keycloak admin port-forward)",
    );
  }
  const host = new URL(base).hostname;
  if (host !== "127.0.0.1" && host !== "localhost") {
    throw new Error(`refusing Keycloak admin URL on non-loopback host ${host}`);
  }
  return { base: base.replace(/\/$/, ""), password };
}

/** admin-cli password grant trên realm master. Token sống ngắn ⇒ xin mới mỗi lần gọi. */
async function token(): Promise<string> {
  const { base, password } = config();
  const res = await fetch(`${base}/realms/master/protocol/openid-connect/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "password", client_id: "admin-cli", username: "admin", password }),
  });
  // Không in body trên đường credential.
  if (!res.ok) throw new Error(`Keycloak admin token request failed: HTTP ${res.status}`);
  return ((await res.json()) as { access_token: string }).access_token;
}

async function admin<T>(path: string, method = "GET"): Promise<T> {
  const { base } = config();
  const res = await fetch(`${base}/admin/realms/${V3_REALM}${path}`, {
    method,
    headers: { Authorization: `Bearer ${await token()}` },
  });
  if (!res.ok) throw new Error(`${method} ${path} → HTTP ${res.status} ${(await res.text()).slice(0, 200)}`);
  const text = await res.text();
  return (text ? JSON.parse(text) : null) as T;
}

/** User v3 theo username chính xác, hoặc `null`. */
export async function findUser(username: string): Promise<KcUser | null> {
  const rows = await admin<KcUser[]>(`/users?exact=true&username=${encodeURIComponent(username)}`);
  return rows.find((u) => u.username === username) ?? null;
}

export async function requireUser(username: string): Promise<KcUser> {
  const user = await findUser(username);
  expect(user, `user ${username} missing in realm ${V3_REALM}`).not.toBeNull();
  return user as KcUser;
}

/** Phiên Keycloak (online) đang sống của user trên realm v3. */
export async function userSessions(username: string): Promise<KcSession[]> {
  const user = await requireUser(username);
  return admin<KcSession[]>(`/users/${user.id}/sessions`);
}

/** Chờ số phiên về đúng `n` (logout front-channel là chuỗi redirect, kết thúc trễ). */
export async function expectSessionCount(username: string, n: number): Promise<void> {
  await expect(async () => {
    expect((await userSessions(username)).length, `Keycloak sessions of ${username}`).toBe(n);
  }).toPass({ timeout: 20_000, intervals: [500, 1_000, 2_000] });
}

/**
 * Đưa user seed về 0 phiên TRƯỚC khi đo (phiên còn sót của lane trước). Chỉ dùng cho
 * user seed không có `storageState` trong lane này.
 */
export async function endAllSessions(username: string): Promise<void> {
  const user = await requireUser(username);
  await admin(`/users/${user.id}/logout`, "POST");
  await expectSessionCount(username, 0);
}

/** Role/nhóm của user v3: role realm ngoài composite mặc định + role client agentos-api. */
export async function userGrants(username: string): Promise<{
  realmRoles: string[]; apiClientRoles: string[]; groups: string[];
}> {
  const user = await requireUser(username);
  const clients = await admin<{ id: string; clientId: string }[]>(`/clients?clientId=${API_CLIENT}`);
  const api = clients.find((c) => c.clientId === API_CLIENT);
  expect(api, `client ${API_CLIENT} missing in realm ${V3_REALM}`).toBeDefined();
  const [realm, client, groups] = await Promise.all([
    admin<KcRole[]>(`/users/${user.id}/role-mappings/realm/composite`),
    admin<KcRole[]>(`/users/${user.id}/role-mappings/clients/${api?.id}/composite`),
    admin<KcGroup[]>(`/users/${user.id}/groups`),
  ]);
  // `realm/composite` = hiệu lực (gồm role con của default-roles). Chỉ role Keycloak mặc
  // định (offline_access, uma_authorization) là hợp lệ — bất kỳ role nào khác là role app.
  const keycloakBuiltins = new Set([DEFAULT_REALM_ROLE, "offline_access", "uma_authorization"]);
  return {
    realmRoles: realm.map((r) => r.name).filter((n) => !keycloakBuiltins.has(n)).sort(),
    apiClientRoles: client.map((r) => r.name).sort(),
    groups: groups.map((g) => g.path).sort(),
  };
}
