/**
 * HTML đã sanitize của DOCX → DOM. Không `dangerouslySetInnerHTML`: HTML (đã qua DOMPurify allowlist
 * ở `parseDocx`) được vẽ bằng `SafeHtml` (parse bằng `DOMParser`, gắn nút DOM vào khung).
 */
import { t } from "@/lib/i18n";
import { PREVIEW_MSG } from "./messages";
import { SafeHtml, isBlankHtml } from "./SafeHtml";

export function DocxPreview({ html }: { html: string }) {
  if (isBlankHtml(html)) return <p className="text-sm text-muted">{t(PREVIEW_MSG.emptyDoc)}</p>;
  return <SafeHtml html={html} testId="docx-preview" />;
}
