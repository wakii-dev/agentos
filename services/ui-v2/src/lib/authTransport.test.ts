import { afterEach, describe, expect, it, vi } from "vitest";
import {
  installTransport, isBearerTransport, resetTransport, transportFetch, usesCsrf, type BearerTransport,
} from "@/lib/authTransport";

function bearer(over: Partial<BearerTransport> = {}): BearerTransport {
  return {
    kind: "bearer",
    base: "https://relay.example/kb-chat-api",
    getToken: () => "tok-current-1",
    refreshToken: async () => null,
    onAuthFailed: () => undefined,
    ...over,
  };
}

/** Header `Authorization` của lần gọi thứ `n` của `fetch` giả. */
function sentAuth(fetchMock: ReturnType<typeof vi.fn<typeof fetch>>, n: number): string | null {
  const init = fetchMock.mock.calls[n][1] as RequestInit;
  return new Headers(init.headers).get("Authorization");
}

afterEach(() => {
  resetTransport();
  vi.unstubAllGlobals();
});

describe("transportFetch — chế độ cookie (mặc định)", () => {
  it("giữ nguyên hành vi portal: credentials include, không Authorization", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await transportFetch("/bff/api/kb/chat", { method: "POST", headers: { Accept: "text/event-stream" } });

    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.credentials).toBe("include");
    expect(new Headers(init.headers).get("Authorization")).toBeNull();
    expect(usesCsrf()).toBe(true);
    expect(isBearerTransport()).toBe(false);
  });
});

describe("transportFetch — chế độ bearer", () => {
  it("gắn Authorization, không gửi cookie và không dùng CSRF", async () => {
    installTransport(bearer());
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await transportFetch("https://relay.example/kb-chat-api/kb/conversations", { method: "GET" });

    expect(sentAuth(fetchMock, 0)).toBe("Bearer tok-current-1");
    expect((fetchMock.mock.calls[0][1] as RequestInit).credentials).toBe("omit");
    expect(usesCsrf()).toBe(false);
    expect(isBearerTransport()).toBe(true);
  });

  it("giữ các header khác của call-site khi thêm Authorization", async () => {
    installTransport(bearer());
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await transportFetch("https://relay.example/x", { headers: { Accept: "text/event-stream", "Accept-Language": "vi" } });

    const headers = new Headers((fetchMock.mock.calls[0][1] as RequestInit).headers);
    expect(headers.get("Accept")).toBe("text/event-stream");
    expect(headers.get("Accept-Language")).toBe("vi");
  });

  it("chưa có token ⇒ xin host, có thì gửi bằng token đó", async () => {
    const refreshToken = vi.fn(async () => "tok-from-host");
    installTransport(bearer({ getToken: () => null, refreshToken }));
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await transportFetch("https://relay.example/x", {});

    expect(refreshToken).toHaveBeenCalledTimes(1);
    expect(sentAuth(fetchMock, 0)).toBe("Bearer tok-from-host");
  });

  it("không có token nào ⇒ KHÔNG gọi mạng, trả 401 và báo onAuthFailed", async () => {
    const onAuthFailed = vi.fn();
    installTransport(bearer({ getToken: () => null, refreshToken: async () => null, onAuthFailed }));
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    const res = await transportFetch("https://relay.example/x", {});

    expect(res.status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onAuthFailed).toHaveBeenCalledTimes(1);
  });

  it("401 ⇒ xin token mới đúng một lần rồi gửi lại bằng token mới", async () => {
    const refreshToken = vi.fn(async () => "tok-fresh-2");
    const onAuthFailed = vi.fn();
    installTransport(bearer({ refreshToken, onAuthFailed }));
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response("expired", { status: 401 }))
      .mockResolvedValueOnce(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const res = await transportFetch("https://relay.example/x", { method: "POST", body: '{"a":1}' });

    expect(res.status).toBe(200);
    expect(refreshToken).toHaveBeenCalledTimes(1);
    expect(sentAuth(fetchMock, 0)).toBe("Bearer tok-current-1");
    expect(sentAuth(fetchMock, 1)).toBe("Bearer tok-fresh-2");
    // Body gửi lại y nguyên.
    expect((fetchMock.mock.calls[1][1] as RequestInit).body).toBe('{"a":1}');
    expect(onAuthFailed).not.toHaveBeenCalled();
  });

  it("401 và host trả đúng token cũ ⇒ không gửi lại (tránh vòng lặp), báo onAuthFailed", async () => {
    const onAuthFailed = vi.fn();
    installTransport(bearer({ refreshToken: async () => "tok-current-1", onAuthFailed }));
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("expired", { status: 401 }));
    vi.stubGlobal("fetch", fetchMock);

    const res = await transportFetch("https://relay.example/x", {});

    expect(res.status).toBe(401);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(onAuthFailed).toHaveBeenCalledTimes(1);
  });

  it("401 và host không có token mới ⇒ trả 401 gốc (còn đọc được body), báo onAuthFailed", async () => {
    const onAuthFailed = vi.fn();
    installTransport(bearer({ refreshToken: async () => null, onAuthFailed }));
    vi.stubGlobal("fetch", vi.fn(async () => new Response("token_expired", { status: 401 })));

    const res = await transportFetch("https://relay.example/x", {});

    expect(res.status).toBe(401);
    expect(await res.text()).toBe("token_expired");
    expect(onAuthFailed).toHaveBeenCalledTimes(1);
  });

  it("gửi lại vẫn 401 ⇒ trả 401 và báo onAuthFailed, không thử lần ba", async () => {
    const onAuthFailed = vi.fn();
    const refreshToken = vi.fn(async () => "tok-fresh-2");
    installTransport(bearer({ refreshToken, onAuthFailed }));
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("no", { status: 401 }));
    vi.stubGlobal("fetch", fetchMock);

    const res = await transportFetch("https://relay.example/x", {});

    expect(res.status).toBe(401);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(refreshToken).toHaveBeenCalledTimes(1);
    expect(onAuthFailed).toHaveBeenCalledTimes(1);
  });

  it("lỗi khác 401 (403/429/500) đi thẳng, không xin token mới", async () => {
    const refreshToken = vi.fn(async () => "tok-fresh-2");
    installTransport(bearer({ refreshToken }));
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 429 })));

    const res = await transportFetch("https://relay.example/x", {});

    expect(res.status).toBe(429);
    expect(refreshToken).not.toHaveBeenCalled();
  });
});
