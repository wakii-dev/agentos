/**
 * DOCX → HTML đã làm sạch. `mammoth` đổi văn bản sang HTML ngữ nghĩa (không chạy macro); kết
 * quả vẫn đi qua DOMPurify với danh sách thẻ/thuộc tính cho phép HẸP — mọi thứ ngoài danh sách
 * (script, style, iframe, on* …) bị loại; liên kết chỉ nhận http(s)/mailto và luôn mở tab mới
 * với `noopener noreferrer`. Hộp thoại gắn kết quả bằng DOM đã parse (không
 * `dangerouslySetInnerHTML`).
 */
import { PreviewError } from "./kinds";
import { assertSafeZip } from "./zipGuard";

const ALLOWED_TAGS = [
  "p", "br", "h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "em", "i", "u", "s", "sub", "sup",
  "ul", "ol", "li", "blockquote", "table", "thead", "tbody", "tr", "td", "th", "a", "img",
];
const ALLOWED_ATTR = ["href", "src", "alt", "colspan", "rowspan", "title", "target", "rel"];
/** Ảnh nhúng của mammoth: chỉ ảnh điểm ảnh (raster) — KHÔNG svg. */
const RASTER_DATA_URI = /^data:image\/(?:png|jpe?g|gif|bmp|webp);base64,/i;
/** http(s) và mailto cho liên kết; ảnh nhúng là `RASTER_DATA_URI`. */
const ALLOWED_URI = new RegExp(`^(?:https?:|mailto:|${RASTER_DATA_URI.source.slice(1)})`, "i");

export interface DocxModel {
  kind: "docx";
  /** HTML đã sanitize. */
  html: string;
}

type PurifyInstance = typeof import("dompurify").default;
let hooked: PurifyInstance | null = null;

async function purifier(): Promise<PurifyInstance> {
  if (hooked) return hooked;
  const { default: DOMPurify } = await import("dompurify");
  // Instance RIÊNG của xem trước (không phải export mặc định): hook ép `target=_blank` / gỡ ảnh dưới đây
  // không được rò sang nơi khác trong ứng dụng cũng dùng dompurify.
  const purify = DOMPurify(window);
  purify.addHook("afterSanitizeAttributes", (node) => {
    if (node.nodeName === "A") {
      node.setAttribute("target", "_blank");
      node.setAttribute("rel", "noopener noreferrer");
    }
    // Ảnh chỉ nhận ảnh raster NHÚNG trong file — ảnh từ URL ngoài sẽ làm trình duyệt gọi ra ngoài (theo dõi
    // người xem) nên bị bỏ; `data:image/svg+xml` lọt qua `ALLOWED_URI_REGEXP` (DOMPurify miễn kiểm `src` của
    // `img` với data URI) nên phải kiểm lại ở đây.
    if (node.nodeName === "IMG" && !RASTER_DATA_URI.test(node.getAttribute("src") ?? "")) node.remove();
  });
  hooked = purify;
  return purify;
}

/** Làm sạch HTML bất kỳ theo danh sách cho phép — đường duy nhất HTML của file vào giao diện. */
export async function sanitizePreviewHtml(dirty: string): Promise<string> {
  const purify = await purifier();
  return purify.sanitize(dirty, {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
    ALLOWED_URI_REGEXP: ALLOWED_URI,
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
  });
}

export async function parseDocx(bytes: ArrayBuffer): Promise<DocxModel> {
  assertSafeZip(bytes);
  const mammoth = await import("mammoth");
  let html: string;
  try {
    ({ value: html } = await mammoth.convertToHtml({ arrayBuffer: bytes }));
  } catch {
    throw new PreviewError("invalid_file");
  }
  return { kind: "docx", html: await sanitizePreviewHtml(html) };
}
