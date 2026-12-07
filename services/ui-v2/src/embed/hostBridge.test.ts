import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createHostBridge, installWindowBridge, type HostMessage } from "@/embed/hostBridge";

const TOKEN = "eyJhbGciOiJSUzI1NiJ9.payload-part.sig-part";
const TOKEN_2 = "eyJhbGciOiJSUzI1NiJ9.payload-two.sig-two";

/** Bridge với đồng hồ giả và kênh host ghi lại thông điệp. `online=false` ⇒ không có kênh host. */
function setup(opts: { online?: boolean; waitMs?: number } = {}) {
  const sent: HostMessage[] = [];
  const clock = { now: 1_700_000_000_000 };
  const bridge = createHostBridge({
    post: (message) => {
      if (opts.online === false) return false;
      sent.push(message);
      return true;
    },
    now: () => clock.now,
    waitMs: opts.waitMs ?? 1_000,
    skewMs: 30_000,
  });
  return { bridge, sent, clock };
}

const expiresIn = (clock: { now: number }, seconds: number) => Math.floor(clock.now / 1000) + seconds;

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("createHostBridge — nhận token", () => {
  it("lưu token hợp lệ và trả lại qua getToken", () => {
    const { bridge, clock } = setup();
    expect(bridge.getToken()).toBeNull();
    expect(bridge.receiveToken(TOKEN, expiresIn(clock, 3600))).toBe(true);
    expect(bridge.getToken()).toBe(TOKEN);
  });

  it("token không báo hạn vẫn dùng được", () => {
    const { bridge } = setup();
    expect(bridge.receiveToken(TOKEN)).toBe(true);
    expect(bridge.getToken()).toBe(TOKEN);
  });

  it("từ chối giá trị sai kiểu, quá ngắn, quá dài hoặc có ký tự lạ", () => {
    const { bridge } = setup();
    expect(bridge.receiveToken(undefined)).toBe(false);
    expect(bridge.receiveToken(123)).toBe(false);
    expect(bridge.receiveToken("short")).toBe(false);
    expect(bridge.receiveToken("a".repeat(16_385))).toBe(false);
    expect(bridge.receiveToken("has space in token value")).toBe(false);
    expect(bridge.receiveToken("line\nbreak-token-value")).toBe(false);
    expect(bridge.receiveToken('quote"token-value-here')).toBe(false);
    expect(bridge.getToken()).toBeNull();
  });

  it("từ chối hạn sai kiểu hoặc không dương", () => {
    const { bridge } = setup();
    expect(bridge.receiveToken(TOKEN, "123")).toBe(false);
    expect(bridge.receiveToken(TOKEN, Number.NaN)).toBe(false);
    expect(bridge.receiveToken(TOKEN, 0)).toBe(false);
    expect(bridge.receiveToken(TOKEN, -5)).toBe(false);
    expect(bridge.getToken()).toBeNull();
  });

  it("từ chối token đã hết hạn hoặc còn dưới độ lệch an toàn", () => {
    const { bridge, clock } = setup();
    expect(bridge.receiveToken(TOKEN, expiresIn(clock, -10))).toBe(false);
    expect(bridge.receiveToken(TOKEN, expiresIn(clock, 10))).toBe(false);
    expect(bridge.getToken()).toBeNull();
  });

  it("token hết hạn theo thời gian ⇒ getToken trả null", () => {
    const { bridge, clock } = setup();
    bridge.receiveToken(TOKEN, expiresIn(clock, 120));
    expect(bridge.getToken()).toBe(TOKEN);
    clock.now += 100_000; // còn 20 s < độ lệch 30 s
    expect(bridge.getToken()).toBeNull();
  });
});

describe("createHostBridge — token đầu tiên", () => {
  it("báo ready rồi trả token khi host đưa vào", async () => {
    const { bridge, sent } = setup();
    const pending = bridge.requestInitialToken();
    expect(sent).toEqual([{ type: "ready" }]);
    bridge.receiveToken(TOKEN);
    await expect(pending).resolves.toBe(TOKEN);
  });

  it("đã có token thì trả ngay, không gửi ready", async () => {
    const { bridge, sent } = setup();
    bridge.receiveToken(TOKEN);
    await expect(bridge.requestInitialToken()).resolves.toBe(TOKEN);
    expect(sent).toEqual([]);
  });

  it("host không trả lời trong hạn ⇒ null", async () => {
    const { bridge } = setup({ waitMs: 1_000 });
    const pending = bridge.requestInitialToken();
    await vi.advanceTimersByTimeAsync(1_001);
    await expect(pending).resolves.toBeNull();
  });

  it("không có kênh host (mở ngoài WebView) ⇒ null ngay, không chờ hết giờ", async () => {
    const { bridge } = setup({ online: false });
    await expect(bridge.requestInitialToken()).resolves.toBeNull();
  });
});

describe("createHostBridge — làm mới token", () => {
  it("gửi token_expired và trả token mới khi host đưa vào", async () => {
    const { bridge, sent } = setup();
    bridge.receiveToken(TOKEN);
    const pending = bridge.refreshToken();
    expect(sent).toEqual([{ type: "token_expired" }]);
    bridge.receiveToken(TOKEN_2);
    await expect(pending).resolves.toBe(TOKEN_2);
    expect(bridge.getToken()).toBe(TOKEN_2);
  });

  it("nhiều lời gọi đồng thời dùng chung MỘT lượt xin", async () => {
    const { bridge, sent } = setup();
    const a = bridge.refreshToken();
    const b = bridge.refreshToken();
    const c = bridge.refreshToken();
    expect(sent).toEqual([{ type: "token_expired" }]);
    bridge.receiveToken(TOKEN_2);
    await expect(Promise.all([a, b, c])).resolves.toEqual([TOKEN_2, TOKEN_2, TOKEN_2]);
  });

  it("xong một lượt thì lượt sau xin lại được", async () => {
    const { bridge, sent } = setup();
    const first = bridge.refreshToken();
    bridge.receiveToken(TOKEN);
    await first;
    const second = bridge.refreshToken();
    bridge.receiveToken(TOKEN_2);
    await second;
    expect(sent.filter((m) => m.type === "token_expired")).toHaveLength(2);
  });

  it("host im lặng ⇒ null sau hạn chờ, và lần xin sau không bị kẹt", async () => {
    const { bridge, sent } = setup({ waitMs: 500 });
    const silent = bridge.refreshToken();
    await vi.advanceTimersByTimeAsync(501);
    await expect(silent).resolves.toBeNull();

    const again = bridge.refreshToken();
    expect(sent.filter((m) => m.type === "token_expired")).toHaveLength(2);
    bridge.receiveToken(TOKEN);
    await expect(again).resolves.toBe(TOKEN);
  });

  it("không có kênh host ⇒ null ngay", async () => {
    const { bridge } = setup({ online: false });
    await expect(bridge.refreshToken()).resolves.toBeNull();
  });
});

describe("createHostBridge — báo phiên hỏng", () => {
  it("gửi auth_failed MỘT lần và gọi listener, cho tới khi có token mới", () => {
    const { bridge, sent } = setup();
    const listener = vi.fn();
    bridge.onAuthFailed(listener);

    bridge.reportAuthFailed();
    bridge.reportAuthFailed();
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(1);
    expect(listener).toHaveBeenCalledTimes(1);

    bridge.receiveToken(TOKEN);
    bridge.reportAuthFailed();
    expect(sent.filter((m) => m.type === "auth_failed")).toHaveLength(2);
    expect(listener).toHaveBeenCalledTimes(2);
  });

  it("sau auth_failed token hỏng bị bỏ: 'Thử lại' phải xin host (ready), không dùng lại token cũ", async () => {
    // Lỗi tìm thấy khi chạy thật trong Chromium: bridge giữ token đã bị server từ chối nên nút Thử lại
    // lấy lại đúng nó và không bao giờ báo ready cho host.
    const { bridge, sent, clock } = setup();
    bridge.receiveToken(TOKEN, expiresIn(clock, 3600));
    bridge.reportAuthFailed();
    expect(bridge.getToken()).toBeNull();

    sent.length = 0;
    const pending = bridge.requestInitialToken();
    expect(sent).toEqual([{ type: "ready" }]);
    bridge.receiveToken(TOKEN_2, expiresIn(clock, 3600));
    await expect(pending).resolves.toBe(TOKEN_2);
  });

  it("đã auth_failed và chưa có token mới: refreshToken thất bại ngay, không hỏi host nữa", async () => {
    const { bridge, sent } = setup();
    bridge.reportAuthFailed();
    sent.length = 0;

    await expect(bridge.refreshToken()).resolves.toBeNull();
    expect(sent).toEqual([]);
  });

  it("host đưa token mới thì refreshToken hoạt động lại", async () => {
    const { bridge, sent, clock } = setup();
    bridge.reportAuthFailed();
    bridge.receiveToken(TOKEN, expiresIn(clock, 3600));
    sent.length = 0;

    const pending = bridge.refreshToken();
    expect(sent).toEqual([{ type: "token_expired" }]);
    bridge.receiveToken(TOKEN_2, expiresIn(clock, 3600));
    await expect(pending).resolves.toBe(TOKEN_2);
  });

  it("huỷ đăng ký listener", () => {
    const { bridge } = setup();
    const listener = vi.fn();
    const off = bridge.onAuthFailed(listener);
    off();
    bridge.reportAuthFailed();
    expect(listener).not.toHaveBeenCalled();
  });

  it("notify chuyển thông điệp cho host", () => {
    const { bridge, sent } = setup();
    expect(bridge.notify({ type: "close" })).toBe(true);
    expect(sent).toEqual([{ type: "close" }]);
  });
});

describe("installWindowBridge", () => {
  type FakeWin = Window & typeof globalThis & {
    KbChatHost?: { postMessage: (m: string) => void };
    __kbChat?: { setToken: (t: unknown, e?: unknown) => void; setLocale: (l: unknown) => void };
  };

  it("gửi JSON qua window.KbChatHost và nhận token qua window.__kbChat.setToken", async () => {
    const posted: string[] = [];
    const win = { KbChatHost: { postMessage: (m: string) => posted.push(m) } } as unknown as FakeWin;
    const bridge = installWindowBridge(win);

    const pending = bridge.requestInitialToken();
    expect(posted).toEqual([JSON.stringify({ type: "ready" })]);

    win.__kbChat?.setToken(TOKEN);
    await expect(pending).resolves.toBe(TOKEN);
  });

  it("dùng webkit.messageHandlers khi không có window.KbChatHost", () => {
    const posted: string[] = [];
    const win = {
      webkit: { messageHandlers: { KbChatHost: { postMessage: (m: string) => posted.push(m) } } },
    } as unknown as FakeWin;
    const bridge = installWindowBridge(win);

    expect(bridge.notify({ type: "close" })).toBe(true);
    expect(posted).toEqual([JSON.stringify({ type: "close" })]);
  });

  it("không có kênh nào ⇒ notify trả false (không ném)", () => {
    const bridge = installWindowBridge({} as unknown as FakeWin);
    expect(bridge.notify({ type: "close" })).toBe(false);
  });

  it("kênh host ném lỗi ⇒ coi như không có kênh", () => {
    const win = {
      KbChatHost: { postMessage: () => { throw new Error("detached"); } },
    } as unknown as FakeWin;
    const bridge = installWindowBridge(win);
    expect(bridge.notify({ type: "close" })).toBe(false);
  });

  it("setToken từ host với giá trị sai bị bỏ qua", () => {
    const win = { KbChatHost: { postMessage: () => undefined } } as unknown as FakeWin;
    const bridge = installWindowBridge(win);
    win.__kbChat?.setToken("<script>alert(1)</script>");
    expect(bridge.getToken()).toBeNull();
  });
});
