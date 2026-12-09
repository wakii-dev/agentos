import { afterEach, describe, expect, it, vi } from "vitest";
import { createHostBridge, installWindowBridge, selectHostChannel, type HostBridge } from "@/embed/hostBridge";
import { installExternalOpen, installLinkInterceptor } from "@/embed/hostLinks";
import {
  IFRAME_CHANNEL, acceptableOrigin, createIframeChannel, isFramed, parseLocalhostSources,
} from "@/embed/iframeHost";

const TOKEN = "eyJhbGciOiJSUzI1NiJ9.payload-part.sig-part";
const TOKEN_2 = "eyJhbGciOiJSUzI1NiJ9.payload-two.sig-two";
const HOST = "https://intranet.example.com";
const OTHER = "https://other.example.com";

type Posted = { message: unknown; target: string };
type FakeEvent = { data: unknown; origin?: string; source?: unknown };

/**
 * Cửa sổ giả nằm trong khung: `parent` ghi lại `postMessage`, `send` phát một sự kiện `message` như trình
 * duyệt (mặc định từ đúng `parent`, origin `HOST`).
 */
function framedWindow(extra: Record<string, unknown> = {}) {
  const posted: Posted[] = [];
  const parent = { postMessage: vi.fn((message: unknown, target: string) => { posted.push({ message, target }); }) };
  const listeners = new Set<(event: MessageEvent) => void>();
  const win = {
    parent,
    addEventListener: (_type: string, listener: (event: MessageEvent) => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: (event: MessageEvent) => void) => listeners.delete(listener),
    ...extra,
  };
  const send = (event: FakeEvent) => {
    const full = { origin: HOST, source: parent, ...event } as unknown as MessageEvent;
    for (const listener of [...listeners]) listener(full);
  };
  return { win, parent, posted, listeners, send };
}

const setToken = (token: unknown = TOKEN, extra: Record<string, unknown> = {}) => ({
  channel: IFRAME_CHANNEL, type: "set_token", token, ...extra,
});

/** Kênh iframe + bridge thật (bộ kiểm token thật) + listener ngôn ngữ giả. */
function setup(opts: { isDev?: boolean; frameAncestors?: string } = {}) {
  const frame = framedWindow();
  const channel = createIframeChannel({
    win: frame.win, isDev: opts.isDev ?? false, frameAncestors: opts.frameAncestors,
  });
  const bridge: HostBridge = createHostBridge({ post: channel.post, waitMs: 1_000 });
  const onLocale = vi.fn();
  const detach = channel.attach(bridge, onLocale);
  return { ...frame, channel, bridge, onLocale, detach };
}

describe("chọn kênh (spec §3b)", () => {
  it("không nằm trong khung ⇒ không có kênh, notify trả false", () => {
    const win = { addEventListener: vi.fn(), removeEventListener: vi.fn() } as Record<string, unknown>;
    win.parent = win;
    expect(isFramed(win)).toBe(false);
    expect(selectHostChannel(win as unknown as Window)).toBe("none");
    const bridge = installWindowBridge(win as unknown as Window & typeof globalThis);
    expect(bridge.notify({ type: "close" })).toBe(false);
    expect(win.addEventListener).not.toHaveBeenCalled();
  });

  it("nằm trong khung, không có KbChatHost ⇒ kênh iframe", () => {
    const { win } = framedWindow();
    expect(selectHostChannel(win as unknown as Window)).toBe("iframe");
  });

  it("có KbChatHost dù nằm trong khung ⇒ luôn kênh WebView (R-12), không nghe postMessage", () => {
    const webview: string[] = [];
    const { win, parent, listeners, send } = framedWindow({
      KbChatHost: { postMessage: (m: string) => webview.push(m) },
    });
    expect(selectHostChannel(win as unknown as Window)).toBe("webview");
    const bridge = installWindowBridge(win as unknown as Window & typeof globalThis);
    void bridge.requestInitialToken();
    expect(webview).toEqual([JSON.stringify({ type: "ready" })]);
    expect(parent.postMessage).not.toHaveBeenCalled();
    expect(listeners.size).toBe(0);
    send({ data: setToken() });
    expect(bridge.getToken()).toBeNull();
  });

  it("webkit.messageHandlers.KbChatHost cũng là WebView", () => {
    const { win } = framedWindow({ webkit: { messageHandlers: { KbChatHost: { postMessage: () => undefined } } } });
    expect(selectHostChannel(win as unknown as Window)).toBe("webview");
  });
});

describe("kênh iframe — gửi", () => {
  it("ready gửi với \"*\", kèm channel, không mang dữ liệu", () => {
    const { bridge, posted } = setup();
    void bridge.requestInitialToken();
    expect(posted).toEqual([{ message: { channel: IFRAME_CHANNEL, type: "ready" }, target: "*" }]);
  });

  it("chưa buộc origin ⇒ thông điệp có dữ liệu không gửi, post trả false", async () => {
    const { channel, bridge, posted } = setup();
    expect(channel.post({ type: "close" })).toBe(false);
    expect(channel.post({ type: "open_url", url: "https://files.example.com/a.pdf" })).toBe(false);
    expect(bridge.notify({ type: "auth_failed" })).toBe(false);
    // Như WebView thiếu KbChatHost: refreshToken thất bại ngay, không chờ hết giờ.
    await expect(bridge.refreshToken()).resolves.toBeNull();
    expect(posted).toEqual([]);
  });

  it("đã buộc ⇒ mọi thông điệp có dữ liệu CHỈ tới boundOrigin", () => {
    const { channel, send, posted } = setup();
    send({ data: setToken() });
    expect(channel.boundOrigin()).toBe(HOST);
    expect(channel.post({ type: "token_expired" })).toBe(true);
    expect(channel.post({ type: "open_portal", path: "/runs/1" })).toBe(true);
    expect(posted).toEqual([
      { message: { channel: IFRAME_CHANNEL, type: "token_expired" }, target: HOST },
      { message: { channel: IFRAME_CHANNEL, type: "open_portal", path: "/runs/1" }, target: HOST },
    ]);
  });

  it("đã buộc ⇒ ready của \"Thử lại\" cũng chỉ tới boundOrigin, không còn \"*\"", () => {
    const { channel, send, posted } = setup();
    send({ data: setToken() });
    expect(channel.post({ type: "ready" })).toBe(true);
    expect(posted).toEqual([{ message: { channel: IFRAME_CHANNEL, type: "ready" }, target: HOST }]);
  });

  it("reportAuthFailed bỏ token nhưng GIỮ origin đã buộc: auth_failed tới boundOrigin, origin khác vẫn bị bỏ qua", async () => {
    const { bridge, channel, send, posted } = setup();
    send({ data: setToken() });
    bridge.reportAuthFailed();
    expect(bridge.getToken()).toBeNull();
    expect(channel.boundOrigin()).toBe(HOST);
    expect(posted).toEqual([{ message: { channel: IFRAME_CHANNEL, type: "auth_failed" }, target: HOST }]);
    // "Thử lại": ready tới origin đã buộc; token từ origin khác không được nhận, token mới từ HOST thì được.
    const pending = bridge.requestInitialToken();
    expect(posted[1]).toEqual({ message: { channel: IFRAME_CHANNEL, type: "ready" }, target: HOST });
    send({ data: setToken(TOKEN_2), origin: OTHER });
    expect(bridge.getToken()).toBeNull();
    send({ data: setToken(TOKEN_2) });
    await expect(pending).resolves.toBe(TOKEN_2);
  });

  it("trang cha ném lỗi khi gửi ⇒ post trả false", () => {
    const { channel, parent } = setup();
    parent.postMessage.mockImplementation(() => { throw new Error("detached"); });
    expect(channel.post({ type: "ready" })).toBe(false);
  });
});

describe("kênh iframe — nhận set_token, buộc origin (AD-23)", () => {
  it("set_token hợp lệ ⇒ token tới bridge, buộc origin, chờ ready được trả", async () => {
    const { bridge, channel, send } = setup();
    const pending = bridge.requestInitialToken();
    send({ data: setToken(TOKEN, { expiresAt: Math.floor(Date.now() / 1000) + 3600 }) });
    await expect(pending).resolves.toBe(TOKEN);
    expect(channel.boundOrigin()).toBe(HOST);
  });

  it("từ event.source khác window.parent ⇒ bỏ qua, không buộc", () => {
    const { bridge, channel, send } = setup();
    send({ data: setToken(), source: {} });
    send({ data: setToken(), source: null });
    expect(bridge.getToken()).toBeNull();
    expect(channel.boundOrigin()).toBeNull();
  });

  it("thiếu channel / channel khác / data không phải đối tượng ⇒ bỏ qua, không buộc", () => {
    const { bridge, channel, send } = setup();
    send({ data: { type: "set_token", token: TOKEN } });
    send({ data: { channel: "other", type: "set_token", token: TOKEN } });
    send({ data: JSON.stringify(setToken()) });
    send({ data: null });
    expect(bridge.getToken()).toBeNull();
    expect(channel.boundOrigin()).toBeNull();
  });

  it("origin http:, null hoặc rỗng ⇒ bỏ qua, không buộc", () => {
    const { bridge, channel, send } = setup();
    for (const origin of ["http://intranet.example.com", "http://localhost:5173", "null", "", "https://"]) {
      send({ data: setToken(), origin });
    }
    expect(bridge.getToken()).toBeNull();
    expect(channel.boundOrigin()).toBeNull();
  });

  it("token sai (bộ kiểm của receiveToken) ⇒ bỏ qua và KHÔNG chiếm chỗ buộc", () => {
    const { bridge, channel, send } = setup();
    send({ data: setToken("<script>alert(1)</script>"), origin: OTHER });
    send({ data: setToken(TOKEN, { expiresAt: 5 }), origin: OTHER });
    expect(channel.boundOrigin()).toBeNull();
    send({ data: setToken() });
    expect(channel.boundOrigin()).toBe(HOST);
    expect(bridge.getToken()).toBe(TOKEN);
  });

  it("type lạ ⇒ bỏ qua, không buộc", () => {
    const { bridge, channel, send, onLocale } = setup();
    send({ data: { channel: IFRAME_CHANNEL, type: "setToken", token: TOKEN } });
    expect(bridge.getToken()).toBeNull();
    expect(channel.boundOrigin()).toBeNull();
    expect(onLocale).not.toHaveBeenCalled();
  });

  it("origin thứ hai sau khi buộc ⇒ token bị bỏ qua; origin đã buộc vẫn làm mới được", () => {
    const { bridge, channel, send } = setup();
    send({ data: setToken(TOKEN) });
    send({ data: setToken(TOKEN_2), origin: OTHER });
    expect(bridge.getToken()).toBe(TOKEN);
    expect(channel.boundOrigin()).toBe(HOST);
    send({ data: setToken(TOKEN_2) });
    expect(bridge.getToken()).toBe(TOKEN_2);
  });

  it("vite dev nhận thêm http://localhost / 127.0.0.1; bản build thì không", () => {
    const dev = { isDev: true, localhostSources: [] };
    const build = { isDev: false, localhostSources: [] };
    expect(acceptableOrigin("http://localhost:5173", dev)).toBe(true);
    expect(acceptableOrigin("http://127.0.0.1", dev)).toBe(true);
    expect(acceptableOrigin("http://localhost.evil.example", dev)).toBe(false);
    expect(acceptableOrigin("http://localhost:5173", build)).toBe(false);
    const { channel, send } = setup({ isDev: true });
    send({ data: setToken(), origin: "http://localhost:5173" });
    expect(channel.boundOrigin()).toBe("http://localhost:5173");
  });

  it("detach ⇒ không nghe nữa", () => {
    const { bridge, send, detach } = setup();
    detach();
    send({ data: setToken() });
    expect(bridge.getToken()).toBeNull();
  });
});

describe("kênh iframe — trang cha localhost theo frame-ancestors (AD-30)", () => {
  /** Gửi `set_token` từ `origin` trên kênh build (không dev) với danh sách đã cho; trả origin đã buộc. */
  function bindFrom(frameAncestors: string | undefined, origin: string): string | null {
    const { channel, send } = setup({ frameAncestors });
    send({ data: setToken(), origin });
    return channel.boundOrigin();
  }

  it("danh sách không có localhost (hoặc thiếu) ⇒ http://localhost bị từ chối, không buộc", () => {
    for (const list of [undefined, "", "'none'", "https:", "https://a.example"]) {
      expect(bindFrom(list, "http://localhost:3000")).toBeNull();
      expect(bindFrom(list, "http://127.0.0.1:3000")).toBeNull();
    }
  });

  it("\"https: http://localhost:*\" ⇒ localhost mọi cổng được nhận và buộc; 127.0.0.1 thì không", () => {
    const list = "https: http://localhost:*";
    expect(bindFrom(list, "http://localhost:3000")).toBe("http://localhost:3000");
    expect(bindFrom(list, "http://localhost:5173")).toBe("http://localhost:5173");
    expect(bindFrom(list, "http://127.0.0.1:3000")).toBeNull();
  });

  it("cổng cố định ⇒ chỉ đúng cổng đó; mục không cổng chỉ khớp origin không cổng", () => {
    expect(bindFrom("http://localhost:3000", "http://localhost:3000")).toBe("http://localhost:3000");
    expect(bindFrom("http://localhost:3000", "http://localhost:3001")).toBeNull();
    expect(bindFrom("http://localhost:3000", "http://localhost")).toBeNull();
    expect(bindFrom("http://localhost", "http://localhost")).toBe("http://localhost");
    expect(bindFrom("http://localhost", "http://localhost:3000")).toBeNull();
  });

  it("127.0.0.1 tương tự localhost", () => {
    const list = "https://a.example http://localhost:3000 http://127.0.0.1:*";
    expect(bindFrom(list, "http://127.0.0.1:8080")).toBe("http://127.0.0.1:8080");
    expect(bindFrom("http://127.0.0.1:3000", "http://127.0.0.1:3000")).toBe("http://127.0.0.1:3000");
    expect(bindFrom("http://127.0.0.1:3000", "http://127.0.0.1:3001")).toBeNull();
    expect(bindFrom("http://127.0.0.1:3000", "http://localhost:3000")).toBeNull();
  });

  it("mục độc trong danh sách bị bỏ: http://localhost.evil.com, http://*, http://10.0.0.1, http:", () => {
    expect(parseLocalhostSources("https: http://localhost.evil.com http://* http://10.0.0.1:* http:")).toEqual([]);
    expect(parseLocalhostSources("http://localhost:*/path http://localhost:3000x")).toEqual([]);
    const list = "http://localhost.evil.com:* http://* http://10.0.0.1:* http:";
    expect(bindFrom(list, "http://localhost.evil.com")).toBeNull();
    expect(bindFrom(list, "http://10.0.0.1")).toBeNull();
    expect(bindFrom(list, "http://localhost:3000")).toBeNull();
  });

  it("origin http://localhost.evil.com bị từ chối dù danh sách có localhost:*", () => {
    expect(bindFrom("http://localhost:*", "http://localhost.evil.com")).toBeNull();
    expect(bindFrom("http://localhost:*", "http://localhost.evil.com:3000")).toBeNull();
  });

  it("https không đổi: nhận với mọi danh sách, kể cả 'none'", () => {
    expect(bindFrom("'none'", HOST)).toBe(HOST);
    expect(bindFrom(undefined, HOST)).toBe(HOST);
  });

  it("installWindowBridge đọc embedFrameAncestors từ /config.js (window.__APP_CONFIG__)", () => {
    const g = window as unknown as { __APP_CONFIG__?: Record<string, unknown> };
    const prev = g.__APP_CONFIG__;
    vi.stubEnv("DEV", false); // vitest chạy như vite dev: tắt để chỉ danh sách quyết định
    try {
      for (const [list, bound] of [["https: http://localhost:*", true], ["https:", false]] as const) {
        g.__APP_CONFIG__ = { embedFrameAncestors: list };
        const { win, send } = framedWindow();
        const bridge = installWindowBridge(win as unknown as Window & typeof globalThis, "iframe");
        send({ data: setToken(), origin: "http://localhost:3000" });
        expect(bridge.getToken()).toBe(bound ? TOKEN : null);
      }
    } finally {
      g.__APP_CONFIG__ = prev;
      vi.unstubAllEnvs();
    }
  });

  it("đã buộc localhost ⇒ origin localhost cổng khác bị bỏ qua", () => {
    const { bridge, channel, send } = setup({ frameAncestors: "http://localhost:*" });
    send({ data: setToken(TOKEN), origin: "http://localhost:3000" });
    send({ data: setToken(TOKEN_2), origin: "http://localhost:3001" });
    expect(channel.boundOrigin()).toBe("http://localhost:3000");
    expect(bridge.getToken()).toBe(TOKEN);
  });
});

describe("kênh iframe — set_locale", () => {
  const setLocaleMsg = (locale: unknown) => ({ channel: IFRAME_CHANNEL, type: "set_locale", locale });

  it("chưa buộc ⇒ bỏ qua", () => {
    const { send, onLocale } = setup();
    send({ data: setLocaleMsg("en") });
    expect(onLocale).not.toHaveBeenCalled();
  });

  it("từ origin đã buộc ⇒ chuyển cho onLocale; origin khác ⇒ bỏ qua", () => {
    const { send, onLocale } = setup();
    send({ data: setToken() });
    send({ data: setLocaleMsg("en"), origin: OTHER });
    expect(onLocale).not.toHaveBeenCalled();
    send({ data: setLocaleMsg("en") });
    expect(onLocale).toHaveBeenCalledWith("en");
  });
});

describe("installWindowBridge + hostLinks qua kênh iframe (đúng cách main.tsx nối, R-11)", () => {
  const restores: Array<() => void> = [];
  afterEach(() => {
    while (restores.length) restores.pop()?.();
    document.body.innerHTML = "";
  });

  function framedBridge() {
    const frame = framedWindow({ open: vi.fn(() => null) });
    const win = frame.win as unknown as Window & typeof globalThis;
    const kind = selectHostChannel(win);
    const bridge = installWindowBridge(win, kind);
    restores.push(installExternalOpen(win, bridge.notify));
    restores.push(installLinkInterceptor(document, bridge.notify));
    return { ...frame, win, kind, bridge };
  }

  it("set_token qua postMessage tới được bridge của cửa sổ", () => {
    const { kind, bridge, send } = framedBridge();
    expect(kind).toBe("iframe");
    send({ data: setToken() });
    expect(bridge.getToken()).toBe(TOKEN);
  });

  it("window.open và bấm link ⇒ open_url / open_portal tới trang cha, đúng boundOrigin", () => {
    const { win, send, posted } = framedBridge();
    send({ data: setToken() });

    expect(win.open("https://files.example.com/a.pdf", "_blank")).not.toBeNull();

    const anchor = document.createElement("a");
    anchor.setAttribute("href", "/runs/42");
    document.body.appendChild(anchor);
    anchor.click();

    expect(posted).toEqual([
      { message: { channel: IFRAME_CHANNEL, type: "open_url", url: "https://files.example.com/a.pdf" }, target: HOST },
      { message: { channel: IFRAME_CHANNEL, type: "open_portal", path: "/runs/42" }, target: HOST },
    ]);
  });

  it("chưa buộc origin ⇒ window.open trả null (nơi gọi báo bị chặn), không gửi gì", () => {
    const { win, posted } = framedBridge();
    expect(win.open("https://files.example.com/a.pdf", "_blank")).toBeNull();
    expect(posted).toEqual([]);
  });
});
