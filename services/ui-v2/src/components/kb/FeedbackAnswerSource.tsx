/**
 * Ô "Nguồn trả lời" của tab Đánh giá (spec kb-doc-faq-lifecycle v2 R-39, R-52).
 *
 * Đọc NGUYÊN `answer_source` server dựng từ trích dẫn ĐÃ LƯU của lượt trả lời — FE không
 * tính lại. Ba loại:
 *  - `faq` ⇒ mã FAQ `VB-…-Fnnn`, bấm mở chi tiết + lịch sử FAQ (`onOpenFaq`);
 *  - `document` ⇒ "Tìm trong văn bản" + mã văn bản, link sang tab Văn bản (router);
 *  - `none` ⇒ "Không có căn cứ".
 * FAQ chưa được cấp số ⇒ hiện `#id` (không bịa mã).
 */
import { Link } from "react-router-dom";
import type { KbFeedbackAnswerSource } from "@/lib/kbFeedbackTypes";
import { answerSourceCaption } from "@/lib/kbQualityLabels";
import { kbDocumentSearch } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  openFaq: { id: "kb.feedback-answer-source.open-faq", defaultMessage: "Mở FAQ {code}", description: "aria-label" },
  openDoc: { id: "kb.feedback-answer-source.open-doc", defaultMessage: "Mở văn bản {code}", description: "aria-label" },
});

const LINK_CLS =
  "text-xs font-semibold text-accent underline-offset-2 hover:underline " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FeedbackAnswerSource({ source, onOpenFaq }: {
  source: KbFeedbackAnswerSource | null | undefined;
  /** Mở chi tiết FAQ; không truyền ⇒ chỉ hiện mã (vd trong hộp chi tiết). */
  onOpenFaq?: (faqId: number, code: string) => void;
}) {
  const kind = source?.kind ?? "none";
  const caption = <span className="block text-xs text-muted">{answerSourceCaption(kind)}</span>;

  if (kind === "faq" && source?.faq_id != null) {
    const code = source.faq_code || `#${source.faq_id}`;
    const faqId = source.faq_id;
    return (
      <div>
        {caption}
        {onOpenFaq ? (
          <button type="button" className={LINK_CLS} onClick={() => onOpenFaq(faqId, code)}
            aria-label={t(MSG.openFaq, { code })}>
            {code}
          </button>
        ) : <span className="text-xs font-semibold text-ink">{code}</span>}
      </div>
    );
  }
  if (kind === "document" && source?.document_id != null) {
    const code = source.document_code || source.doc_code || `#${source.document_id}`;
    return (
      <div>
        {caption}
        <Link to={{ search: kbDocumentSearch(source.document_id) }} className={LINK_CLS}
          aria-label={t(MSG.openDoc, { code })}>
          {code}
        </Link>
      </div>
    );
  }
  return caption;
}
