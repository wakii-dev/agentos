/**
 * Kênh host thứ hai của trang chat nhúng: trang nằm trong `<iframe>` của một web nội bộ (spec §3b, #2849).
 *
 * Cùng bộ thông điệp với kênh WebView (§3, `hostBridge.ts`), chỉ khác đường chuyển: `window.postMessage`
 * giữa trang và `window.parent`. Thông điệp là đối tượng JS thường (structured clone), luôn có
 * `channel: "kb-chat"` để không lẫn với `postMessage` khác của web host (AD-22).
 *
 *   Trang → host : `{ channel, type: "ready" }` gửi `"*"` khi chưa buộc (không mang dữ liệu — ngoại lệ DUY NHẤT;
 *                  đã buộc thì `ready` cũng chỉ tới `boundOrigin`);
 *                  mọi thông điệp khác (`token_expired`, `auth_failed`, `close`, `open_url`, `open_portal`)
 *                  CHỈ tới `boundOrigin`. Chưa buộc ⇒ không gửi, `post` trả `false` (như không có kênh).
 *   Host → trang : `{ channel, type: "set_token", token, expiresAt? }`, `{ channel, type: "set_locale", locale }`.
 *
 * Buộc origin (AD-23): `set_token` đầu tiên mà `bridge.receiveToken` NHẬN (trả `true`) ghi `boundOrigin =
 * event.origin`; từ đó origin khác bị bỏ qua, kể cả `set_locale`. Thông điệp rác đến trước không chiếm chỗ.
 * `boundOrigin` chỉ sống trong bộ nhớ của một lần tải trang.
 *
 * Mọi thông điệp sai hình (nguồn không phải `window.parent`, thiếu `channel`, `type` lạ, origin không https)
 * bị bỏ qua lặng lẽ: đây là ranh giới nhận dữ liệu không tin cậy, không phải lỗi người dùng. Giá trị token
 * vẫn qua đúng bộ kiểm của `hostBridge.receiveToken` — không có đường token thứ hai.
 */
import type { HostBridge, HostMessage } from "@/embed/hostBridge";

/** Nhãn kênh trên mọi thông điệp hai chiều. */
export const IFRAME_CHANNEL = "kb-chat";

/** Thông điệp trang gửi trang cha: `HostMessage` kèm nhãn kênh. */
export type IframeOutMessage = HostMessage & { readonly channel: typeof IFRAME_CHANNEL };

/** Cửa sổ tối thiểu mà kênh cần — tiêm vào để test giả `parent` / `source` / `origin`. */
export interface IframeWindow {
  readonly parent: unknown;
  addEventListener(type: "message", listener: (event: MessageEvent) => void): void;
  removeEventListener(type: "message", listener: (event: MessageEvent) => void): void;
}

export interface IframeChannelOptions {
  readonly win: IframeWindow;
  /** `import.meta.env.DEV`: nhận thêm `http://localhost` / `http://127.0.0.1` (mọi cổng). */
  readonly isDev?: boolean;
}

export interface IframeChannel {
  /** Gửi cho trang cha. `false` khi chưa buộc origin (trừ `ready`) hoặc gửi lỗi. */
  post(message: HostMessage): boolean;
  /** Nghe `message` của trang cha: token vào `bridge.receiveToken`, ngôn ngữ vào `onLocale`. Trả hàm gỡ. */
  attach(bridge: Pick<HostBridge, "receiveToken">, onLocale: (locale: unknown) => void): () => void;
  /** Origin đã buộc, hoặc `null`. */
  boundOrigin(): string | null;
}

interface ParentLike {
  postMessage(message: unknown, targetOrigin: string): void;
}

/** Trang có nằm trong khung không (`window.parent` là cửa sổ khác)? */
export function isFramed(win: { readonly parent?: unknown }): boolean {
  return win.parent !== undefined && win.parent !== null && win.parent !== win;
}

const DEV_ORIGIN = /^http:\/\/(localhost|127\.0\.0\.1)(:\d{1,5})?$/;

/** Origin của trang cha có được nhận không: `https://…`; bản vite dev nhận thêm localhost http. */
export function acceptableOrigin(origin: unknown, isDev: boolean): origin is string {
  if (typeof origin !== "string") return false;
  if (origin.startsWith("https://") && origin.length > "https://".length) return true;
  return isDev && DEV_ORIGIN.test(origin);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function createIframeChannel(options: IframeChannelOptions): IframeChannel {
  const { win } = options;
  const isDev = options.isDev ?? false;
  let bound: string | null = null;

  function post(message: HostMessage): boolean {
    const parent = win.parent as ParentLike | null | undefined;
    if (!parent || typeof parent.postMessage !== "function") return false;
    // Đã buộc ⇒ mọi thông điệp (kể cả `ready` của "Thử lại") chỉ tới origin đó. Chưa buộc ⇒ chỉ `ready`
    // (không dữ liệu) được gửi `"*"`; mọi thứ khác không gửi.
    const target = bound ?? (message.type === "ready" ? "*" : null);
    if (target === null) return false;
    try {
      const out: IframeOutMessage = { ...message, channel: IFRAME_CHANNEL };
      parent.postMessage(out, target);
      return true;
    } catch {
      // Trang cha đã đi / khung bị gỡ ⇒ coi như không có kênh.
      return false;
    }
  }

  function attach(bridge: Pick<HostBridge, "receiveToken">, onLocale: (locale: unknown) => void): () => void {
    const handler = (event: MessageEvent) => {
      if (!isFramed(win) || event.source !== win.parent) return;
      const data: unknown = event.data;
      if (!isRecord(data) || data.channel !== IFRAME_CHANNEL) return;
      if (!acceptableOrigin(event.origin, isDev)) return;
      if (bound !== null && event.origin !== bound) return;
      if (data.type === "set_token") {
        if (bridge.receiveToken(data.token, data.expiresAt) && bound === null) bound = event.origin;
        return;
      }
      if (data.type === "set_locale" && bound !== null) onLocale(data.locale);
    };
    win.addEventListener("message", handler);
    return () => win.removeEventListener("message", handler);
  }

  return { post, attach, boundOrigin: () => bound };
}
