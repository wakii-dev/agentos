import { afterEach, describe, expect, it, vi } from "vitest";
import { installTransport, resetTransport, transportFetch } from "@/lib/authTransport";
import { setupEmbedTransport } from "@/embed/embedTransport";
import { createHostBridge, type HostMessage } from "@/embed/hostBridge";

const HOST_KC = "eyJhbGciOiJSUzI1NiJ9.host-kc-one.sig-one";
const HOST_KC_2 = "eyJhbGciOiJSUzI1NiJ9.host-kc-two.sig-two";
const BASE = "/api";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Bridge thật + host giả: `onExpired` quyết định host trả token nào khi trang gửi `token_expired`. */
function hostBridge(onExpired: () => string | null = () => null) {
  const sent: HostMessage[] = [];
  const bridge = createHostBridge({
    post: (message) => {
      sent.push(message);
      if (message.type === "token_expired") {
        const next = onExpired();
        if (next) queueMicrotask(() => bridge.receiveToken(next));
      }
      return true;
    },
    waitMs: 50,
  });
  return { bridge, sent };
}

function authHeader(call: Parameters<typeof fetch>): string | null {
  return new Headers(call[1]?.headers).get("Authorization");
}

function urls(spy: { mock: { calls: Parameters<typeof fetch>[] } }): string[] {
  return spy.mock.calls.map(([input]) => String(input));
}

afterEach(() => {
  resetTransport();
  vi.restoreAllMocks();
});

describe("setupEmbedTransport — kênh iframe (R-13, AD-26)", () => {
  it("dùng thẳng token host làm Bearer, không session, không bao giờ gọi /embed/session", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => json(200, { ok: true }));
    const { bridge } = hostBridge();
    bridge.receiveToken(HOST_KC);

    const { transport, session } = setupEmbedTransport({ channel: "iframe", bridge, base: BASE });
    expect(session).toBeUndefined();
    expect(transport?.kind).toBe("bearer");
    expect(transport?.base).toBe(BASE);
    expect(transport?.getToken()).toBe(HOST_KC);

    installTransport(transport!);
    const res = await transportFetch(`${BASE}/kb/chat`, { method: "POST", body: "{}" });
    expect(res.status).toBe(200);
    expect(urls(fetchSpy)).toEqual([`${BASE}/kb/chat`]);
    expect(authHeader(fetchSpy.mock.calls[0])).toBe(`Bearer ${HOST_KC}`);
    expect(urls(fetchSpy).some((u) => u.includes("/embed/session"))).toBe(false);
  });

  it("401 ⇒ xin host token mới qua token_expired rồi gửi lại với token đó", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementationOnce(async () => json(401, {}))
      .mockImplementationOnce(async () => json(200, { ok: true }));
    const { bridge, sent } = hostBridge(() => HOST_KC_2);
    bridge.receiveToken(HOST_KC);

    const { transport } = setupEmbedTransport({ channel: "iframe", bridge, base: BASE });
    installTransport(transport!);
    const res = await transportFetch(`${BASE}/kb/chat`, { method: "POST", body: "{}" });

    expect(res.status).toBe(200);
    expect(sent.map((m) => m.type)).toEqual(["token_expired"]);
    expect(fetchSpy.mock.calls.map(authHeader)).toEqual([`Bearer ${HOST_KC}`, `Bearer ${HOST_KC_2}`]);
    expect(urls(fetchSpy).some((u) => u.includes("/embed/session"))).toBe(false);
  });

  it("host không cấp token mới ⇒ báo auth_failed qua kênh, không gọi /embed/session", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => json(401, {}));
    const { bridge, sent } = hostBridge(() => null);
    const failed = vi.fn();
    bridge.onAuthFailed(failed);
    bridge.receiveToken(HOST_KC);

    const { transport } = setupEmbedTransport({ channel: "iframe", bridge, base: BASE });
    installTransport(transport!);
    const res = await transportFetch(`${BASE}/kb/chat`, { method: "GET" });

    expect(res.status).toBe(401);
    expect(sent.map((m) => m.type)).toEqual(["token_expired", "auth_failed"]);
    expect(failed).toHaveBeenCalledTimes(1);
    expect(urls(fetchSpy)).toEqual([`${BASE}/kb/chat`]);
  });
});

describe("setupEmbedTransport — kênh webview / none (đổi token SSO như cũ)", () => {
  it.each(["webview", "none"] as const)("%s ⇒ có session, transport gắn token Keycloak đổi qua /embed/session", async (channel) => {
    const fetchMock = vi.fn<typeof fetch>(async (input) =>
      String(input).endsWith("/embed/session")
        ? json(200, { access_token: "kc-access-token-1", expires_in: 300 })
        : json(200, { ok: true }),
    );
    const { bridge } = hostBridge();
    bridge.receiveToken(HOST_KC);

    const { transport, session } = setupEmbedTransport({ channel, bridge, base: BASE, fetch: fetchMock });
    expect(session).toBeDefined();
    expect(transport?.getToken()).toBeNull();
    expect(await transport?.refreshToken()).toBe("kc-access-token-1");
    expect(urls(fetchMock)).toEqual([`${BASE}/embed/session`]);
    expect(transport?.getToken()).toBe("kc-access-token-1");
  });
});

describe("setupEmbedTransport — không có gốc API", () => {
  it.each(["webview", "iframe", "none"] as const)("%s ⇒ không transport, không session", (channel) => {
    const { bridge } = hostBridge();
    expect(setupEmbedTransport({ channel, bridge, base: null })).toEqual({ transport: null, session: undefined });
  });
});
