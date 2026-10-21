/**
 * Hợp đồng FE ↔ BFF sau T-36 (ADR-0068): cookie + CSRF, không bearer.
 *
 * Soi đúng biên: URL nào được gọi (`/bff/api/...` cho dữ liệu, `/bff/...` cho
 * route phiên), header nào được gắn, và `api.login/logout/me` giữ hồ sơ ở đâu.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, endSessionUrlOf } from "@/lib/api";
import { ApiError, BASE, BFF_ROOT, call, needsCsrf } from "@/lib/http";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "ERR",
    headers: { get: () => "application/json" },
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;

function lastCall(): [string, RequestInit] {
  return fetchMock.mock.calls[fetchMock.mock.calls.length - 1] as unknown as [string, RequestInit];
}

function headersOf(): Record<string, string> {
  return (lastCall()[1].headers ?? {}) as Record<string, string>;
}

beforeEach(() => {
  fetchMock = vi.fn(async () => jsonResponse({}));
  vi.stubGlobal("fetch", fetchMock);
  document.cookie = "agentos_csrf=CSRF_1";
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "agentos_csrf=; Max-Age=0";
});

describe("base", () => {
  it("BASE trỏ proxy core của BFF, BFF_ROOT trỏ gốc BFF", () => {
    expect(BFF_ROOT).toBe("/bff");
    expect(BASE).toBe("/bff/api");
  });
});

describe("needsCsrf", () => {
  it("chỉ method đổi trạng thái mới cần CSRF", () => {
    expect(["GET", "head", "OPTIONS"].some(needsCsrf)).toBe(false);
    expect(["POST", "put", "PATCH", "DELETE"].every(needsCsrf)).toBe(true);
  });
});

describe("call", () => {
  it("gửi cookie (credentials: include) và KHÔNG gắn Authorization", async () => {
    await call("/v2/workflows");

    const [url, init] = lastCall();
    expect(url).toBe("/bff/api/v2/workflows");
    expect(init.credentials).toBe("include");
    expect(headersOf().Authorization).toBeUndefined();
  });

  it("GET không gắn header CSRF", async () => {
    await call("/v2/runs");

    expect(headersOf()["X-CSRF-Token"]).toBeUndefined();
  });

  it("POST gắn header CSRF lấy từ cookie", async () => {
    await call("/v2/workflows/w1/run", { method: "POST", body: { inputs: {} } });

    expect(headersOf()["X-CSRF-Token"]).toBe("CSRF_1");
    expect(headersOf()["Content-Type"]).toBe("application/json");
  });

  it("không có cookie CSRF ⇒ không gắn header (BFF sẽ trả 403, không giả vờ)", async () => {
    document.cookie = "agentos_csrf=; Max-Age=0";

    await call("/v2/workflows/w1/run", { method: "POST", body: {} });

    expect(headersOf()["X-CSRF-Token"]).toBeUndefined();
  });

  it('scope "session" gọi gốc BFF, không qua proxy /api', async () => {
    await call("/auth/logout", { method: "POST", scope: "session" });

    expect(lastCall()[0]).toBe("/bff/auth/logout");
  });

  it("401 với noAuthRedirect ⇒ ném ApiError 401 cho caller tự xử", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: "unauthorized" }, 401));

    await expect(call("/v2/runs", { noAuthRedirect: true })).rejects.toBeInstanceOf(ApiError);
  });

  it("lỗi khác ⇒ ném ApiError kèm status", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: "forbidden" }, 403));

    await expect(call("/v2/runs")).rejects.toMatchObject({ status: 403 });
  });
});

describe("api.login", () => {
  it("gọi route phiên của BFF và trả về hồ sơ (response KHÔNG có token)", async () => {
    const user = { username: "finance.lead", name: "Finance Lead", roles: ["finance.operator"] };
    fetchMock.mockResolvedValue(jsonResponse({ user }));

    const result = await api.login("finance.lead", "demo");

    expect(lastCall()[0]).toBe("/bff/auth/login");
    expect(lastCall()[1].method).toBe("POST");
    expect(result).toEqual(user);
    // Hồ sơ nằm trong RAM, KHÔNG trong localStorage.
    expect(api.currentUser()).toEqual(user);
    expect(localStorage.getItem("agentos-v2.user")).toBeNull();
  });

  it("body gửi đúng username/password, không gửi gì thêm", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ user: { username: "u" } }));

    await api.login("u", "p");

    expect(lastCall()[1].body).toBe(JSON.stringify({ username: "u", password: "p" }));
  });
});

describe("api.logout", () => {
  it("gọi POST /bff/auth/logout kèm CSRF và xoá hồ sơ trong RAM", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ user: { username: "finance.lead" } }));
    await api.login("finance.lead", "demo");
    expect(api.currentUser()).not.toBeNull();

    fetchMock.mockResolvedValue(jsonResponse({}, 204));
    await api.logout();

    expect(lastCall()[0]).toBe("/bff/auth/logout");
    expect(headersOf()["X-CSRF-Token"]).toBe("CSRF_1");
    expect(api.currentUser()).toBeNull();
  });

  it("phiên SSO: BFF trả end_session_url ⇒ đi theo URL đó (huỷ cả phiên Keycloak)", async () => {
    const original = window.location;
    const assign = vi.fn();
    Object.defineProperty(window, "location", { configurable: true, value: { ...original, assign } });
    try {
      const url = "https://sso.example.test/realms/ain-dev/protocol/openid-connect/logout?id_token_hint=x";
      fetchMock.mockResolvedValue(jsonResponse({ end_session_url: url }));
      await api.logout();
      expect(assign).toHaveBeenCalledWith(url);
    } finally {
      Object.defineProperty(window, "location", { configurable: true, value: original });
    }
  });

  it("phiên mật khẩu (không có end_session_url) ⇒ không rời app", async () => {
    const original = window.location;
    const assign = vi.fn();
    Object.defineProperty(window, "location", { configurable: true, value: { ...original, assign } });
    try {
      fetchMock.mockResolvedValue(jsonResponse({}));
      await api.logout();
      expect(assign).not.toHaveBeenCalled();
    } finally {
      Object.defineProperty(window, "location", { configurable: true, value: original });
    }
  });

  it("endSessionUrlOf chỉ nhận URL http(s) tuyệt đối", () => {
    expect(endSessionUrlOf({ end_session_url: "https://kc.test/logout" })).toBe("https://kc.test/logout");
    expect(endSessionUrlOf({ end_session_url: "javascript:alert(1)" })).toBeNull();
    expect(endSessionUrlOf({ end_session_url: "/relative" })).toBeNull();
    expect(endSessionUrlOf(null)).toBeNull();
  });

  it("BFF lỗi khi logout ⇒ KHÔNG ném (người dùng vẫn phải về /login)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: "boom" }, 500));

    await expect(api.logout()).resolves.toBeUndefined();
  });
});

describe("api.me", () => {
  it("gọi /bff/api/auth/me (qua proxy) và cache hồ sơ cho currentUser()", async () => {
    const me = { username: "finance.lead", capabilities: ["workflow.read"] };
    fetchMock.mockResolvedValue(jsonResponse(me));

    const result = await api.me();

    expect(lastCall()[0]).toBe("/bff/api/auth/me");
    expect(result).toEqual(me);
    expect(api.currentUser()).toEqual(me);
  });
});

describe("api.isAuthed", () => {
  it("theo dấu hiệu cookie CSRF, không theo token", () => {
    expect(api.isAuthed()).toBe(true);

    document.cookie = "agentos_csrf=; Max-Age=0";
    expect(api.isAuthed()).toBe(false);
  });
});

describe("đăng nhập sai KHÔNG đi đường phiên-hết-hạn", () => {
  it("401 của /auth/login ném ApiError cho form, không bounce về /login", async () => {
    // `redirectToLogin` gọi `window.location.assign` + `queryClient.clear()`.
    // Nếu login 401 đi vào đó, form mất lỗi và cache của một phiên chưa từng
    // tồn tại bị xoá. Test này đỏ khi gỡ `noAuthRedirect` trong `api.login`.
    const assign = vi.fn();
    const original = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...original, pathname: "/", search: "", assign },
    });
    fetchMock.mockResolvedValue(jsonResponse({ error: "invalid_credentials" }, 401));

    await expect(api.login("u", "sai")).rejects.toMatchObject({ status: 401 });
    expect(assign).not.toHaveBeenCalled();

    Object.defineProperty(window, "location", { configurable: true, value: original });
  });
});

describe("dấu hiệu phiên bị hạ đúng lúc", () => {
  it("logout: vẫn gửi được CSRF *và* hạ dấu hiệu ngay (thứ tự bắt-rồi-xoá)", async () => {
    // Đỏ khi đảo thứ tự trong api.logout(): xoá trước ⇒ không còn token để gắn
    // ⇒ BFF trả 403 ⇒ phiên ở server sống tiếp dù trình duyệt tưởng đã thoát.
    fetchMock.mockResolvedValue(jsonResponse({}, 204));

    await api.logout();

    expect(headersOf()["X-CSRF-Token"]).toBe("CSRF_1");
    expect(api.isAuthed()).toBe(false);
  });

  it("401 ở request dữ liệu ⇒ hạ dấu hiệu (không để RequireAuth cho vào lại)", async () => {
    const original = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...original, pathname: "/overview", search: "", assign: vi.fn() },
    });
    fetchMock.mockResolvedValue(jsonResponse({ error: "unauthorized" }, 401));

    await expect(call("/v2/runs")).rejects.toMatchObject({ status: 401 });
    expect(api.isAuthed()).toBe(false);

    Object.defineProperty(window, "location", { configurable: true, value: original });
  });
});
