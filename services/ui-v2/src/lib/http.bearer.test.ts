import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, call } from "@/lib/http";
import { installTransport, resetTransport } from "@/lib/authTransport";
import { queryClient } from "@/lib/queryClient";
import { streamSse, type SseEvent } from "@/lib/sse";

const BASE = "https://relay.example/kb-chat-api";
const enc = new TextEncoder();

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function sseResponse(chunks: string[]): Response {
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (const chunk of chunks) c.enqueue(enc.encode(chunk));
      c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "content-type": "text/event-stream" } });
}

function installBearer(over: { token?: string | null; refresh?: () => Promise<string | null>; onAuthFailed?: () => void } = {}) {
  const onAuthFailed = over.onAuthFailed ?? vi.fn();
  installTransport({
    kind: "bearer",
    base: BASE,
    getToken: () => (over.token === undefined ? "tok-a-12345" : over.token),
    refreshToken: over.refresh ?? (async () => null),
    onAuthFailed,
  });
  return { onAuthFailed };
}

beforeEach(() => {
  // Cookie CSRF giả: ở chế độ bearer nó KHÔNG được gửi đi.
  document.cookie = "agentos_csrf=csrf-secret; path=/";
});
afterEach(() => {
  resetTransport();
  vi.unstubAllGlobals();
  document.cookie = "agentos_csrf=; path=/; max-age=0";
});

describe("call — chế độ bearer", () => {
  it("gọi tới gốc relay, gắn Bearer, không cookie, không CSRF", async () => {
    installBearer();
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse({ scopes: [] }));
    vi.stubGlobal("fetch", fetchMock);

    await call("/kb/scopes/mine");
    await call("/kb/messages/m1/feedback", { method: "POST", body: { value: 1 } });

    const [url, init] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(fetchMock.mock.calls[0][0]).toBe(`${BASE}/kb/scopes/mine`);
    expect(url).toBe(`${BASE}/kb/messages/m1/feedback`);
    const headers = new Headers(init.headers);
    expect(headers.get("Authorization")).toBe("Bearer tok-a-12345");
    expect(headers.get("X-CSRF-Token")).toBeNull();
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(init.credentials).toBe("omit");
  });

  it("401 sau khi hết đường ⇒ ApiError 401, KHÔNG chuyển hướng /login", async () => {
    const { onAuthFailed } = installBearer({ refresh: async () => null });
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 401 })));
    // `redirectToLogin` (đường cookie) xoá cache query rồi chuyển trang — đường bearer không được chạm vào nó.
    const cleared = vi.spyOn(queryClient, "clear");

    await expect(call("/kb/scopes/mine")).rejects.toMatchObject({ status: 401 });

    expect(cleared).not.toHaveBeenCalled();
    expect(onAuthFailed).toHaveBeenCalled();
    cleared.mockRestore();
  });

  it("401 rồi host cấp token mới ⇒ gọi lại thành công", async () => {
    installBearer({ refresh: async () => "tok-b-67890" });
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response("expired", { status: 401 }))
      .mockResolvedValueOnce(jsonResponse({ ok: true }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(call("/kb/scopes/mine")).resolves.toEqual({ ok: true });
    const retryHeaders = new Headers((fetchMock.mock.calls[1][1] as RequestInit).headers);
    expect(retryHeaders.get("Authorization")).toBe("Bearer tok-b-67890");
  });

  it("scope session/origin không có ở chế độ bearer (lỗi lập trình, không đoán đích)", async () => {
    installBearer();
    vi.stubGlobal("fetch", vi.fn());
    await expect(call("/auth/session", { scope: "session" })).rejects.toThrow(/bearer/);
  });

  it("lỗi 403 giữ ApiError như portal", async () => {
    installBearer();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 403 })));
    await expect(call("/kb/scopes/mine")).rejects.toBeInstanceOf(ApiError);
  });
});

describe("streamSse — chế độ bearer", () => {
  it("POST tới relay với Bearer, không CSRF, đọc được các frame", async () => {
    installBearer();
    const fetchMock = vi.fn<typeof fetch>(async () => sseResponse([
      'event: delta\ndata: {"text":"Xin chào"}\n\n',
      'event: done\ndata: {"reply":"Xin chào","verdict":"answered"}\n\n',
    ]));
    vi.stubGlobal("fetch", fetchMock);
    const events: SseEvent[] = [];

    await streamSse("/kb/chat", { body: { message: "x" }, onEvent: (e) => events.push(e) });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${BASE}/kb/chat`);
    const headers = new Headers(init.headers);
    expect(headers.get("Authorization")).toBe("Bearer tok-a-12345");
    expect(headers.get("X-CSRF-Token")).toBeNull();
    expect(headers.get("Accept")).toBe("text/event-stream");
    expect(init.credentials).toBe("omit");
    expect(events.map((e) => e.event)).toEqual(["delta", "done"]);
  });

  it("401 ⇒ xin token mới rồi mở lại stream với body y nguyên", async () => {
    installBearer({ refresh: async () => "tok-b-67890" });
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response("expired", { status: 401 }))
      .mockResolvedValueOnce(sseResponse(['event: done\ndata: {"reply":"ok"}\n\n']));
    vi.stubGlobal("fetch", fetchMock);
    const events: SseEvent[] = [];

    await streamSse("/kb/chat", { body: { message: "câu hỏi" }, onEvent: (e) => events.push(e) });

    expect(events).toHaveLength(1);
    expect((fetchMock.mock.calls[1][1] as RequestInit).body).toBe(JSON.stringify({ message: "câu hỏi" }));
    expect(new Headers((fetchMock.mock.calls[1][1] as RequestInit).headers).get("Authorization")).toBe("Bearer tok-b-67890");
  });

  it("không có token và host không cấp ⇒ ném ApiError 401 (không mở mạng)", async () => {
    installBearer({ token: null, refresh: async () => null });
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    await expect(streamSse("/kb/chat", { body: {}, onEvent: () => undefined })).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
