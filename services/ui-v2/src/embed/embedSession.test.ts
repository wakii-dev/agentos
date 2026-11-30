import { describe, expect, it, vi } from "vitest";
import { createEmbedSession, parseErrorCode } from "@/embed/embedSession";
import { createHostBridge, type HostMessage } from "@/embed/hostBridge";

const SSO = "eyJhbGciOiJSUzI1NiJ9.sso-one.sig-one";
const SSO_2 = "eyJhbGciOiJSUzI1NiJ9.sso-two.sig-two";
const KC = "kc-access-token-1";
const KC_2 = "kc-access-token-2";
const BASE = "/api";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/**
 * Bridge thật (đồng hồ giả) + host giả: `onExpired` quyết định host trả token SSO nào khi trang gửi
 * `token_expired` (`null` ⇒ host không trả lời, bridge hết giờ chờ).
 */
function setup(opts: { sso?: string | null; onExpired?: () => string | null; online?: boolean } = {}) {
  const sent: HostMessage[] = [];
  const clock = { now: 1_700_000_000_000 };
  const bridge = createHostBridge({
    post: (message) => {
      if (opts.online === false) return false;
      sent.push(message);
      if (message.type === "token_expired") {
        const next = opts.onExpired?.() ?? null;
        if (next) queueMicrotask(() => bridge.receiveToken(next));
      }
      return true;
    },
    now: () => clock.now,
    waitMs: 50,
  });
  if (opts.sso !== null) bridge.receiveToken(opts.sso ?? SSO);
  const fetchMock = vi.fn<typeof fetch>();
  const session = createEmbedSession({ base: BASE, bridge, fetch: fetchMock, now: () => clock.now });
  const subjects = () =>
    fetchMock.mock.calls.map(([, init]) => (JSON.parse(String(init?.body)) as { subject_token: string }).subject_token);
  return { bridge, sent, clock, fetchMock, session, subjects };
}

describe("createEmbedSession — đổi token", () => {
  it("đổi lần đầu: POST /embed/session với token SSO, credentials omit, rồi giữ token Keycloak", async () => {
    const { fetchMock, session } = setup();
    fetchMock.mockResolvedValueOnce(json(200, { access_token: KC, token_type: "Bearer", expires_in: 300 }));

    expect(session.getToken()).toBeNull();
    expect(await session.refreshToken()).toBe(KC);
    expect(session.getToken()).toBe(KC);
    expect(session.lastFailure()).toBeNull();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/embed/session");
    expect(init?.method).toBe("POST");
    expect(init?.credentials).toBe("omit");
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
    expect(JSON.parse(String(init?.body))).toEqual({ subject_token: SSO });
  });

  it("token Keycloak còn hạn ⇒ dùng lại, không gọi lại endpoint", async () => {
    const { clock, fetchMock, session } = setup();
    fetchMock.mockResolvedValueOnce(json(200, { access_token: KC, expires_in: 300 }));
    await session.refreshToken();

    clock.now += 200_000; // còn 100 s > 30 s
    expect(session.getToken()).toBe(KC);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("gom các lượt làm mới đồng thời về MỘT lần gọi", async () => {
    const { fetchMock, session } = setup();
    fetchMock.mockResolvedValueOnce(json(200, { access_token: KC, expires_in: 300 }));

    const results = await Promise.all([session.refreshToken(), session.refreshToken(), session.refreshToken()]);
    expect(results).toEqual([KC, KC, KC]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("token Keycloak sắp hết hạn (≤ 30 s) ⇒ getToken null, làm mới thì đổi lại", async () => {
    const { clock, fetchMock, session } = setup();
    fetchMock
      .mockResolvedValueOnce(json(200, { access_token: KC, expires_in: 300 }))
      .mockResolvedValueOnce(json(200, { access_token: KC_2, expires_in: 300 }));
    await session.refreshToken();

    clock.now += 271_000; // còn 29 s
    expect(session.getToken()).toBeNull();
    expect(await session.refreshToken()).toBe(KC_2);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("chưa có token SSO ⇒ xin host (token_expired) rồi mới đổi", async () => {
    const { sent, fetchMock, session, subjects } = setup({ sso: null, onExpired: () => SSO_2 });
    fetchMock.mockResolvedValueOnce(json(200, { access_token: KC, expires_in: 300 }));

    expect(await session.refreshToken()).toBe(KC);
    expect(sent).toEqual([{ type: "token_expired" }]);
    expect(subjects()).toEqual([SSO_2]);
  });

  it("host không đưa token SSO ⇒ thất bại, không gọi endpoint, báo auth_failed", async () => {
    const { sent, fetchMock, session } = setup({ sso: null, online: false });
    expect(await session.refreshToken()).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(session.lastFailure()).toBe("no_sso_token");
    expect(sent).toEqual([]); // không có kênh host
  });
});

describe("createEmbedSession — lỗi", () => {
  it("401 invalid_sso_token ⇒ xin host token SSO mới ĐÚNG MỘT lần rồi đổi lại", async () => {
    const onExpired = vi.fn(() => SSO_2);
    const { sent, fetchMock, session, subjects } = setup({ onExpired });
    fetchMock
      .mockResolvedValueOnce(json(401, { error: "invalid_sso_token" }))
      .mockResolvedValueOnce(json(200, { access_token: KC, expires_in: 300 }));

    expect(await session.refreshToken()).toBe(KC);
    expect(onExpired).toHaveBeenCalledTimes(1);
    expect(subjects()).toEqual([SSO, SSO_2]);
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(0);
  });

  it("401 hai lần ⇒ dừng, báo auth_failed, không thử lần ba", async () => {
    const { sent, fetchMock, session } = setup({ onExpired: () => SSO_2 });
    fetchMock.mockResolvedValue(json(401, { error: "invalid_sso_token" }));

    expect(await session.refreshToken()).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(session.lastFailure()).toBe("invalid_sso_token");
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(1);
  });

  it("401 mà host trả lại đúng token cũ ⇒ không gửi lại, báo auth_failed", async () => {
    const { sent, fetchMock, session } = setup({ onExpired: () => SSO });
    fetchMock.mockResolvedValue(json(401, { error: "invalid_sso_token" }));

    expect(await session.refreshToken()).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(1);
  });

  it.each([
    ["client_not_allowed", { error: "client_not_allowed" }],
    ["tenant_not_allowed", { detail: { code: "tenant_not_allowed" } }],
    ["account_conflict", { error: { code: "account_conflict", message: "x" } }],
  ])("403 %s ⇒ auth_failed + lý do, không xin token SSO mới", async (code, body) => {
    const onExpired = vi.fn(() => SSO_2);
    const { sent, fetchMock, session } = setup({ onExpired });
    fetchMock.mockResolvedValue(json(403, body));

    expect(await session.refreshToken()).toBeNull();
    expect(session.lastFailure()).toBe(code);
    expect(onExpired).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(1);
  });

  it.each([
    ["throttled", () => Promise.resolve(new Response(null, { status: 429, headers: { "Retry-After": "5" } }))],
    ["embed_misconfigured", () => Promise.resolve(json(503, { error: "embed_misconfigured" }))],
    ["unavailable", () => Promise.resolve(json(503, { detail: "keycloak unreachable" }))],
    ["network", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("%s ⇒ thất bại ngay, một lần gọi, không báo auth_failed", async (reason, respond) => {
    const { sent, fetchMock, session } = setup();
    fetchMock.mockImplementation(respond);

    expect(await session.refreshToken()).toBeNull();
    expect(session.lastFailure()).toBe(reason);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sent).toEqual([]);
  });

  it("200 thiếu access_token / expires_in ⇒ không nhận", async () => {
    const { fetchMock, session } = setup();
    fetchMock.mockResolvedValueOnce(json(200, { access_token: KC }));
    expect(await session.refreshToken()).toBeNull();
    expect(session.getToken()).toBeNull();
    expect(session.lastFailure()).toBe("unavailable");
  });

  it("làm mới sau khi server từ chối token Keycloak ⇒ bỏ token cũ, đổi lại", async () => {
    const { fetchMock, session } = setup();
    fetchMock
      .mockResolvedValueOnce(json(200, { access_token: KC, expires_in: 300 }))
      .mockResolvedValueOnce(json(503, { error: "embed_misconfigured" }));
    await session.refreshToken();
    expect(await session.refreshToken()).toBeNull();
    expect(session.getToken()).toBeNull();
  });
});

describe("createEmbedSession — thân lỗi đúng như backend trả (routes_embed_session.py)", () => {
  it.each([
    [401, { detail: { error: "invalid_sso_token" } }, "invalid_sso_token"],
    [403, { detail: { error: "client_not_allowed" } }, "client_not_allowed"],
    [403, { detail: { error: "tenant_not_allowed" } }, "tenant_not_allowed"],
    [403, { detail: { error: "account_conflict" } }, "account_conflict"],
    [429, { detail: { error: "RATE_LIMITED", scope: "user", retry_after: 30 } }, "throttled"],
    [503, { detail: { error: "embed_misconfigured" } }, "embed_misconfigured"],
    [503, { detail: { error: "sso_unreachable" } }, "unavailable"],
    [503, { detail: "keycloak unreachable" }, "unavailable"],
  ])("%i %j ⇒ %s", async (status, body, reason) => {
    const { fetchMock, session } = setup({ onExpired: () => null });
    fetchMock.mockResolvedValue(json(status, body));
    expect(await session.refreshToken()).toBeNull();
    expect(session.lastFailure()).toBe(reason);
  });
});

describe("createEmbedSession — onAuthFailed của transport", () => {
  it.each([
    ["throttled", 429, { detail: { error: "RATE_LIMITED", scope: "tenant", retry_after: 5 } }],
    ["embed_misconfigured", 503, { detail: { error: "embed_misconfigured" } }],
    ["unavailable", 503, { detail: { error: "sso_unreachable" } }],
  ])("lượt đổi hỏng vì %s ⇒ KHÔNG báo host auth_failed", async (_reason, status, body) => {
    const { sent, fetchMock, session } = setup();
    fetchMock.mockResolvedValue(json(status, body));
    await session.refreshToken();
    session.onAuthFailed();
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(0);
  });

  it("đổi được mà API vẫn từ chối token Keycloak ⇒ báo host auth_failed", async () => {
    const { sent, fetchMock, session } = setup();
    fetchMock.mockResolvedValue(json(200, { access_token: KC, expires_in: 300 }));
    await session.refreshToken();
    session.onAuthFailed();
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(1);
  });
});

describe("parseErrorCode", () => {
  it("đọc error / code / detail / detail.code / error.code; bỏ mã lạ", () => {
    expect(parseErrorCode({ error: "invalid_sso_token" })).toBe("invalid_sso_token");
    expect(parseErrorCode({ code: "client_not_allowed" })).toBe("client_not_allowed");
    expect(parseErrorCode({ detail: "account_conflict" })).toBe("account_conflict");
    expect(parseErrorCode({ detail: { code: "tenant_not_allowed" } })).toBe("tenant_not_allowed");
    expect(parseErrorCode({ detail: { error: "embed_misconfigured" } })).toBe("embed_misconfigured");
    expect(parseErrorCode({ error: { code: "account_conflict" } })).toBe("account_conflict");
    expect(parseErrorCode({ error: "something_else" })).toBeNull();
    expect(parseErrorCode(null)).toBeNull();
    expect(parseErrorCode("invalid_sso_token")).toBeNull();
  });
});
