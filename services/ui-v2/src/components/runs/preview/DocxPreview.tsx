/**
 * HTML đã sanitize của DOCX → DOM. Không `dangerouslySetInnerHTML`: HTML (đã qua DOMPurify allowlist
 * ở `parseDocx`) được parse bằng `DOMParser` (không chạy script) rồi gắn nút DOM vào khung.
 */
import { useEffect, useRef } from "react";
import { t } from "@/lib/i18n";
import { PREVIEW_MSG } from "./messages";

const PROSE =
  "text-sm leading-relaxed text-ink [overflow-wrap:anywhere] [&_a]:text-accent [&_a]:underline "
  + "[&_blockquote]:border-l-2 [&_blockquote]:border-line [&_blockquote]:pl-3 [&_blockquote]:text-muted "
  + "[&_h1]:mb-2 [&_h1]:text-xl [&_h1]:font-semibold [&_h2]:mb-2 [&_h2]:text-lg [&_h2]:font-semibold "
  + "[&_h3]:mb-1 [&_h3]:text-base [&_h3]:font-semibold [&_img]:max-w-full [&_li]:ml-5 [&_ol]:list-decimal "
  + "[&_p]:mb-2 [&_table]:my-2 [&_table]:border-collapse [&_td]:border [&_td]:border-line [&_td]:px-2 [&_td]:py-1 "
  + "[&_th]:border [&_th]:border-line [&_th]:bg-card-2 [&_th]:px-2 [&_th]:py-1 [&_ul]:list-disc";

export function DocxPreview({ html }: { html: string }) {
  const host = useRef<HTMLDivElement | null>(null);
  const empty = html.replace(/<[^>]*>/g, "").trim() === "" && !/<img\b/i.test(html);
  useEffect(() => {
    const doc = new DOMParser().parseFromString(html, "text/html");
    host.current?.replaceChildren(...Array.from(doc.body.childNodes));
  }, [html]);
  if (empty) return <p className="text-sm text-muted">{t(PREVIEW_MSG.emptyDoc)}</p>;
  return <div ref={host} className={PROSE} data-i18n="user-content" data-testid="docx-preview" />;
}
