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
/** http(s) và mailto cho liên kết; ảnh nhúng của mammoth là `data:image/...`. */
const ALLOWED_URI = /^(?:https?:|mailto:|data:image\/(?:png|jpe?g|gif|bmp|webp);base64,)/i;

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
  DOMPurify.addHook("afterSanitizeAttributes", (node) => {
    if (node.nodeName === "A") {
      node.setAttribute("target", "_blank");
      node.setAttribute("rel", "noopener noreferrer");
    }
    // Ảnh chỉ nhận ảnh NHÚNG trong file (data:image) — ảnh từ URL ngoài sẽ làm trình duyệt gọi ra ngoài
    // (theo dõi người xem) nên bị bỏ.
    if (node.nodeName === "IMG" && !/^data:image\//i.test(node.getAttribute("src") ?? "")) node.remove();
  });
  hooked = DOMPurify;
  return DOMPurify;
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
