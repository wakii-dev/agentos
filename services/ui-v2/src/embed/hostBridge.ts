/**
 * Cầu nối giữa trang chat nhúng và app di động chứa WebView (Flutter).
 *
 * Vì sao cần cầu nối: header `Authorization` đặt khi mở trang chỉ đi cùng request HTML đầu tiên;
 * các `fetch` của JavaScript trong trang không tự mang nó, và WebView không cho gắn header cho
 * request con. Nên app host ĐƯA token vào trang bằng lời gọi hàm, và trang xin token mới khi
 * hết hạn.
 *
 *   Trang → host : kênh `KbChatHost` (`postMessage(<JSON>)`), thông điệp `HostMessage`.
 *   Host → trang : `window.__kbChat.setToken(token, expiresAtEpochSec)`, `.setLocale("vi"|"en")`.
 *
 * Trang nằm trong `<iframe>` của một web host (không có `KbChatHost`) dùng kênh thứ hai `iframeHost.ts`
 * (`window.postMessage`, spec §3b) — cùng bộ thông điệp, cùng `createHostBridge`, cùng bộ kiểm token.
 *
 * Token chỉ nằm trong BIẾN của module này: không storage, không cookie, không URL, không log.
 * Mọi giá trị host đưa vào đều bị kiểm (kiểu, độ dài, ký tự) trước khi dùng.
 */
import { LOCALES, setLocale, type Locale } from "@/lib/i18n";
import { createIframeChannel, isFramed } from "@/embed/iframeHost";
import { getEmbedFrameAncestors } from "@/lib/runtimeConfig";

/** Thông điệp trang gửi cho host. */
export type HostMessage =
  | { readonly type: "ready" }
  | { readonly type: "token_expired" }
  | { readonly type: "auth_failed" }
  | { readonly type: "close" }
  /** Link https ngoài (nguồn trích dẫn, tệp tải về): host mở bằng trình duyệt hệ thống. Xem `hostLinks.ts`. */
  | { readonly type: "open_url"; readonly url: string }
  /** Đường dẫn trong Portal (`/runs/<id>`…): host quyết định mở thế nào. Xem `hostLinks.ts`. */
  | { readonly type: "open_portal"; readonly path: string };

/** Thời gian chờ host trả token (ms). Quá hạn ⇒ coi như host không có token. */
export const TOKEN_WAIT_MS = 10_000;
/** Token còn dưới chừng này (ms) thì coi như đã hết hạn — chừa chỗ cho độ lệch đồng hồ + mạng. */
export const TOKEN_SKEW_MS = 30_000;
/** Trần độ dài token (JWT của Inside ~1,3 KB); dài hơn ⇒ nghi ngờ, từ chối. */
const MAX_TOKEN_LENGTH = 16_384;
/** Ký tự hợp lệ của một bearer token (RFC 6750 `b64token`): chữ, số, `-._~+/` và `=` cuối. */
const TOKEN_CHARS = /^[A-Za-z0-9\-._~+/]+=*$/;

export interface HostBridgeOptions {
  /** Gửi một thông điệp cho host; trả `false` khi không có kênh (chạy ngoài WebView). */
  readonly post: (message: HostMessage) => boolean;
  /** Đồng hồ (ms) — tiêm vào để test. */
  readonly now?: () => number;
  readonly waitMs?: number;
  readonly skewMs?: number;
}

export interface HostBridge {
  /** Token còn hạn (đã trừ độ lệch), hoặc `null`. */
  getToken(): string | null;
  /** Báo `ready` rồi chờ token đầu tiên; trả ngay nếu đã có. `null` khi quá hạn chờ. */
  requestInitialToken(): Promise<string | null>;
  /** Xin host token mới (`token_expired`). Các lời gọi đồng thời dùng chung một lượt. */
  refreshToken(): Promise<string | null>;
  /** Host đưa token vào. Trả `false` (và bỏ qua) khi giá trị không hợp lệ hoặc đã hết hạn. */
  receiveToken(token: unknown, expiresAtEpochSec?: unknown): boolean;
  /** Gửi thông điệp cho host (`close`…). */
  notify(message: HostMessage): boolean;
  /** Không còn token dùng được: báo host `auth_failed` (một lần) và gọi các listener. */
  reportAuthFailed(): void;
  onAuthFailed(listener: () => void): () => void;
}

function validToken(value: unknown): value is string {
  return typeof value === "string" && value.length >= 8 && value.length <= MAX_TOKEN_LENGTH && TOKEN_CHARS.test(value);
}

export function createHostBridge(options: HostBridgeOptions): HostBridge {
  const { post } = options;
  const now = options.now ?? Date.now;
  const waitMs = options.waitMs ?? TOKEN_WAIT_MS;
  const skewMs = options.skewMs ?? TOKEN_SKEW_MS;

  let token: string | null = null;
  /** Hạn dùng (ms epoch); `null` = host không báo hạn. */
  let expiresAtMs: number | null = null;
  let waiters: Array<(value: string | null) => void> = [];
  let refreshing: Promise<string | null> | null = null;
  let failureReported = false;
  const failureListeners = new Set<() => void>();

  function getToken(): string | null {
    if (token === null) return null;
    if (expiresAtMs !== null && expiresAtMs - now() <= skewMs) return null;
    return token;
  }

  /** Chờ `receiveToken` kế tiếp, tối đa `waitMs`. */
  function waitForToken(): Promise<string | null> {
    return new Promise<string | null>((resolve) => {
      let timer: ReturnType<typeof setTimeout> | undefined;
      const settle = (value: string | null) => {
        if (timer !== undefined) clearTimeout(timer);
        waiters = waiters.filter((w) => w !== settle);
        resolve(value);
      };
      waiters.push(settle);
      timer = setTimeout(() => settle(null), waitMs);
    });
  }

  /** Kết thúc mọi lượt chờ với `null` (không có host để trả lời). */
  function giveUpWaiting(): void {
    const pending = waiters;
    waiters = [];
    for (const settle of pending) settle(null);
  }

  function receiveToken(value: unknown, expiresAtEpochSec?: unknown): boolean {
    if (!validToken(value)) return false;
    let expiry: number | null = null;
    if (expiresAtEpochSec !== undefined && expiresAtEpochSec !== null) {
      if (typeof expiresAtEpochSec !== "number" || !Number.isFinite(expiresAtEpochSec) || expiresAtEpochSec <= 0) {
        return false;
      }
      expiry = expiresAtEpochSec * 1000;
      // Host đưa token đã (gần) hết hạn: dùng được nó chỉ sinh thêm 401 ⇒ từ chối ngay.
      if (expiry - now() <= skewMs) return false;
    }
    token = value;
    expiresAtMs = expiry;
    failureReported = false;
    const pending = waiters;
    waiters = [];
    for (const resolve of pending) resolve(value);
    return true;
  }

  return {
    getToken,
    receiveToken,
    notify: post,

    requestInitialToken(): Promise<string | null> {
      const have = getToken();
      if (have) return Promise.resolve(have);
      const waiting = waitForToken();
      if (!post({ type: "ready" })) giveUpWaiting();
      return waiting;
    },

    refreshToken(): Promise<string | null> {
      if (refreshing) return refreshing;
      // Đã báo `auth_failed` và host chưa đưa token mới: đừng hỏi lại (mỗi lần chờ 10 giây và một
      // thông điệp thừa). Các request còn sót thất bại ngay; nút "Thử lại" đi đường `requestInitialToken`.
      if (failureReported) return Promise.resolve(null);
      const waiting = waitForToken();
      // Không có kênh tới host (trang mở ngoài WebView) ⇒ không ai trả lời: thất bại ngay, đừng chờ hết giờ.
      if (!post({ type: "token_expired" })) giveUpWaiting();
      const run = waiting.finally(() => {
        refreshing = null;
      });
      refreshing = run;
      return run;
    },

    reportAuthFailed(): void {
      if (failureReported) return;
      failureReported = true;
      // Token đang giữ vừa bị server từ chối (hoặc hết hạn): bỏ nó, để "Thử lại" PHẢI xin host token mới
      // thay vì dùng lại đúng token hỏng.
      token = null;
      expiresAtMs = null;
      post({ type: "auth_failed" });
      for (const listener of failureListeners) listener();
    },

    onAuthFailed(listener: () => void): () => void {
      failureListeners.add(listener);
      return () => {
        failureListeners.delete(listener);
      };
    },
  };
}

/** API host → trang, gắn vào `window.__kbChat`. */
export interface KbChatHostApi {
  setToken(token: unknown, expiresAtEpochSec?: unknown): void;
  setLocale(locale: unknown): void;
}

interface HostWindow {
  KbChatHost?: { postMessage?: (message: string) => void };
  webkit?: { messageHandlers?: { KbChatHost?: { postMessage?: (message: string) => void } } };
  __kbChat?: KbChatHostApi;
}

/** Kênh tới host: WebView (`KbChatHost`), iframe (`postMessage` tới trang cha) hoặc không có. */
export type HostChannelKind = "webview" | "iframe" | "none";

/**
 * Chọn kênh (spec §3b): có `KbChatHost` ⇒ WebView, kể cả khi (hiếm) cũng nằm trong khung (R-12);
 * không có mà trang nằm trong khung ⇒ iframe; còn lại ⇒ không có host.
 */
export function selectHostChannel(win: Window = window): HostChannelKind {
  const host = win as unknown as HostWindow;
  if (typeof host.KbChatHost?.postMessage === "function"
    || typeof host.webkit?.messageHandlers?.KbChatHost?.postMessage === "function") {
    return "webview";
  }
  return isFramed(win as unknown as { parent?: unknown }) ? "iframe" : "none";
}

/** Host đổi ngôn ngữ: chỉ nhận đúng một giá trị trong `LOCALES`, còn lại bỏ qua. */
function applyHostLocale(locale: unknown): void {
  if (typeof locale === "string" && (LOCALES as readonly string[]).includes(locale)) {
    void setLocale(locale as Locale);
  }
}

/** Kênh gửi tới host: `window.KbChatHost` (webview_flutter), rồi `webkit.messageHandlers`. */
function postToHost(win: HostWindow, message: HostMessage): boolean {
  const payload = JSON.stringify(message);
  try {
    if (typeof win.KbChatHost?.postMessage === "function") {
      win.KbChatHost.postMessage(payload);
      return true;
    }
    const handler = win.webkit?.messageHandlers?.KbChatHost;
    if (typeof handler?.postMessage === "function") {
      handler.postMessage(payload);
      return true;
    }
  } catch {
    // Kênh hỏng ⇒ coi như không có host.
  }
  return false;
}

/**
 * Bridge gắn vào cửa sổ thật: chọn kênh MỘT lần (`selectHostChannel`), cài `window.__kbChat` cho host
 * WebView gọi vào, và — khi kênh là iframe — nghe `message` của trang cha. PHẢI gọi trước khi gửi
 * `ready` (host chỉ đưa token sau khi thấy `ready`).
 */
export function installWindowBridge(
  win: Window & typeof globalThis = window,
  kind: HostChannelKind = selectHostChannel(win),
): HostBridge {
  const host = win as unknown as HostWindow;
  // Trang cha localhost http chỉ được nhận khi `frame-ancestors` của môi trường liệt kê nó (spec AD-30).
  const iframe = kind === "iframe"
    ? createIframeChannel({ win, isDev: import.meta.env.DEV, frameAncestors: getEmbedFrameAncestors() })
    : null;
  const bridge = createHostBridge({
    post: (message) => (iframe ? iframe.post(message) : postToHost(host, message)),
  });
  // Giữ cả với kênh iframe (vô hại): trang cha khác origin không gọi được vào đây.
  host.__kbChat = {
    setToken: (token, expiresAtEpochSec) => {
      bridge.receiveToken(token, expiresAtEpochSec);
    },
    setLocale: applyHostLocale,
  };
  iframe?.attach(bridge, applyHostLocale);
  // Chỉ `vite dev`: chạy trang trong trình duyệt thường với một token thử (không bao giờ vào bản build).
  const devToken = import.meta.env.DEV ? import.meta.env.VITE_EMBED_DEV_TOKEN : undefined;
  if (devToken) bridge.receiveToken(devToken);
  return bridge;
}
