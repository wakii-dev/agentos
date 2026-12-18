/**
 * HTML ĐÃ làm sạch → DOM. Không `dangerouslySetInnerHTML`: HTML (đã qua DOMPurify allowlist ở
 * `sanitizePreviewHtml` của `lib/artifactPreview/parseDocx`) được parse bằng `DOMParser` (không chạy
 * script) rồi gắn nút DOM vào khung. Một chỗ vẽ chữ HTML đã sạch cho xem trước DOCX và nội dung mail
 * của phiếu duyệt — kiểu chữ (`PROSE`) chỉ khai một lần.
 *
 * Caller PHẢI làm sạch trước; component này không làm sạch lại.
 */
import { useEffect, useRef } from "react";

const PROSE =
  "text-sm leading-relaxed text-ink [overflow-wrap:anywhere] [&_a]:text-accent [&_a]:underline "
  + "[&_blockquote]:border-l-2 [&_blockquote]:border-line [&_blockquote]:pl-3 [&_blockquote]:text-muted "
  + "[&_h1]:mb-2 [&_h1]:text-xl [&_h1]:font-semibold [&_h2]:mb-2 [&_h2]:text-lg [&_h2]:font-semibold "
  + "[&_h3]:mb-1 [&_h3]:text-base [&_h3]:font-semibold [&_img]:max-w-full [&_li]:ml-5 [&_ol]:list-decimal "
  + "[&_p]:mb-2 [&_table]:my-2 [&_table]:border-collapse [&_td]:border [&_td]:border-line [&_td]:px-2 [&_td]:py-1 "
  + "[&_th]:border [&_th]:border-line [&_th]:bg-card-2 [&_th]:px-2 [&_th]:py-1 [&_ul]:list-disc";

/** HTML không có chữ và không có ảnh ⇒ không có gì để hiện. */
export function isBlankHtml(html: string): boolean {
  return html.replace(/<[^>]*>/g, "").trim() === "" && !/<img\b/i.test(html);
}

export function SafeHtml({ html, testId }: { html: string; testId?: string }) {
  const host = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const doc = new DOMParser().parseFromString(html, "text/html");
    host.current?.replaceChildren(...Array.from(doc.body.childNodes));
  }, [html]);
  return <div ref={host} className={PROSE} data-i18n="user-content" data-testid={testId} />;
}
