/**
 * Mở link từ trang chat nhúng: WebView không có "tab mới" và không có trang Portal, nên mọi lối đi
 * ra khỏi trang đều qua app host.
 *
 *   `{ type: "open_url", url }`     — một link https NGOÀI (nguồn trích dẫn, tệp tải về, link trong câu trả lời):
 *                                      host mở bằng trình duyệt hệ thống.
 *   `{ type: "open_portal", path }` — một đường dẫn TRONG Portal (`/runs/<id>`…): host quyết định mở thế nào
 *                                      (mở cổng web tại đường dẫn đó, hoặc bỏ qua).
 *
 * Hai chỗ chạm vào trình duyệt, đều được bọc ở đây để các thẻ của portal dùng lại KHÔNG phải sửa:
 *   1. `window.open(...)` — `installExternalOpen` thay bằng thông điệp cho host (kể cả kiểu "mở about:blank
 *      ngay trong cú bấm rồi gán link sau" mà `CitationList` và `useFileDownload` dùng).
 *   2. Bấm `<a href>` — `installLinkInterceptor` chặn ở pha capture, trước React Router, và không để WebView
 *      tự điều hướng (trang nhúng chạy `MemoryRouter`, không có trang `/runs/:id`).
 *
 * Mọi link đều qua kiểm tra trước khi tới host: chỉ `https:` (không userinfo, không ký tự điều khiển, ≤ 4096
 * ký tự) hoặc đường dẫn Portal đúng `isPortalPath`. Cái khác bị chặn và KHÔNG gửi gì.
 */
import { isPortalPath } from "@/components/kb/IntentCards";

/** Thông điệp trang gửi host để mở link. */
export type HostLinkMessage =
  | { readonly type: "open_url"; readonly url: string }
  | { readonly type: "open_portal"; readonly path: string };

type Post = (message: HostLinkMessage) => boolean;

/** Link ký sẵn của kho file dài nhưng không quá vài KB; dài hơn ⇒ nghi ngờ. */
const MAX_URL_LENGTH = 4096;

/** Có ký tự điều khiển (≤ 0x20, tức cả khoảng trắng) hoặc 0x7f không? */
function hasControlOrSpace(value: string): boolean {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x20 || code === 0x7f) return true;
  }
  return false;
}

/** Link https an toàn để host mở, hoặc `null`. Trả đúng chuỗi đầu vào (không chuẩn hoá). */
export function safeExternalUrl(raw: string): string | null {
  if (raw.length === 0 || raw.length > MAX_URL_LENGTH || hasControlOrSpace(raw)) return null;
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.username !== "" || url.password !== "" || url.hostname === "") return null;
  // `new URL("https:///x")` chuẩn hoá được; yêu cầu chuỗi gốc cũng viết đúng dạng `https://host`.
  if (!/^https:\/\/[^/]/i.test(raw)) return null;
  return raw;
}

/** Một "tab giả": nhận link gán sau (`location.replace/href`) và chuyển cho host đúng một lần. */
function placeholderTab(post: Post): Window {
  let done = false;
  const send = (value: unknown) => {
    if (done) return;
    const safe = safeExternalUrl(String(value));
    if (!safe) return;
    done = true;
    post({ type: "open_url", url: safe });
  };
  const location = {
    set href(value: string) {
      send(value);
    },
    get href() {
      return "about:blank";
    },
    replace: (value: string) => send(value),
    assign: (value: string) => send(value),
  };
  const tab = {
    opener: null as unknown,
    closed: false,
    location,
    close() {
      done = true;
      tab.closed = true;
    },
    focus() {},
    blur() {},
  };
  return tab as unknown as Window;
}

/**
 * Thay `win.open`. Trả hàm khôi phục. `post` trả `false` khi không có kênh tới host ⇒ `open` trả `null`
 * (nơi gọi vốn đã xử lý "bị chặn popup" và hiện lỗi).
 */
export function installExternalOpen(win: Window, post: Post): () => void {
  const original = win.open;
  const replacement = (url?: string | URL, _target?: string, _features?: string): Window | null => {
    const href = url === undefined || url === null ? "" : String(url);
    if (href === "" || href === "about:blank") return placeholderTab(post);
    const safe = safeExternalUrl(href);
    if (!safe) return null;
    if (!post({ type: "open_url", url: safe })) return null;
    return placeholderTab(() => true);
  };
  (win as unknown as { open: typeof replacement }).open = replacement;
  return () => {
    (win as unknown as { open: typeof original }).open = original;
  };
}

/**
 * Chặn mọi cú bấm `<a href>` ở pha capture. Đường dẫn Portal ⇒ `open_portal`; https ngoài ⇒ `open_url`;
 * còn lại (kể cả `javascript:`, `http:`, `//host`, `mailto:`, đường dẫn có query hay `..`) bị chặn điều hướng
 * và không gửi gì. Link neo `#...` trong trang được để yên.
 */
export function installLinkInterceptor(doc: Document, post: Post): () => void {
  const handler = (event: Event) => {
    const target = event.target as Element | null;
    const anchor = target && typeof target.closest === "function" ? target.closest("a[href]") : null;
    if (!anchor) return;
    const raw = anchor.getAttribute("href") ?? "";
    if (raw.startsWith("#")) return;
    event.preventDefault();
    event.stopPropagation();
    if (isPortalPath(raw)) {
      post({ type: "open_portal", path: raw });
      return;
    }
    const safe = safeExternalUrl(raw);
    if (safe) post({ type: "open_url", url: safe });
  };
  doc.addEventListener("click", handler, true);
  return () => doc.removeEventListener("click", handler, true);
}
