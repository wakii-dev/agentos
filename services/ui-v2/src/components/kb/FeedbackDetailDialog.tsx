/**
 * Chi tiết một lượt đã đánh giá (spec kb-feedback-wave **R-9**, #5).
 *
 * Bảng chỉ hiện câu trả lời rút gọn; hộp này cho người quản trị đọc ĐẦY ĐỦ câu hỏi
 * (đúng chữ nhân viên gõ), câu trả lời, và **trích dẫn** — đó là cách duy nhất phán
 * được "Tím trả lời sai" hay "văn bản nguồn sai".
 *
 * Dùng lại `CitationList`: cùng cách hiển thị căn cứ với màn chat, nên hai nơi
 * không bao giờ nói khác nhau về cùng một trích dẫn.
 */
import { fmtDateTime } from "@/lib/format";
import { verdictLabel } from "@/lib/kbLabels";
import { feedbackReasonLabel, feedbackValueLabel, type KbFeedbackRow } from "@/lib/kbFeedbackTypes";
import { Badge, Button } from "@/components/ui";
import { Linkify } from "@/components/kb/Linkify";
import { Modal } from "@/components/sessions/Modal";
import { CitationList } from "@/components/kb/CitationList";
import { FeedbackAnswerSource } from "@/components/kb/FeedbackAnswerSource";
import { departmentLabel } from "@/lib/kbQualityLabels";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  tier: { id: "kb.feedback-detail-dialog.tier", defaultMessage: "tier {tier}", description: "Tầng trả lời (FAQ T1/…) của lượt; {tier} là mã tầng" },
  title: { id: "kb.feedback-detail-dialog.title", defaultMessage: "Chi tiết lượt đánh giá", description: "Tiêu đề" },
  close: { id: "kb.feedback-detail-dialog.close", defaultMessage: "Đóng", description: "Nút" },
  note: { id: "kb.feedback-detail-dialog.note", defaultMessage: "Ghi chú của người gửi", description: "Tiêu đề mục" },
  question: { id: "kb.feedback-detail-dialog.question", defaultMessage: "Câu hỏi của nhân viên", description: "Tiêu đề mục" },
  noQuestion: { id: "kb.feedback-detail-dialog.no-question", defaultMessage: "(không lấy được câu hỏi)", description: "Không có câu hỏi" },
  understood: { id: "kb.feedback-detail-dialog.understood", defaultMessage: "Tím hiểu thành:", description: "Tiền tố câu Tím hiểu" },
  answer: { id: "kb.feedback-detail-dialog.answer", defaultMessage: "Câu trả lời của Tím", description: "Tiêu đề mục" },
  source: { id: "kb.feedback-detail-dialog.source", defaultMessage: "Nguồn trả lời", description: "Tiêu đề mục" },
  dept: { id: "kb.feedback-detail-dialog.dept", defaultMessage: "Phòng ban: {d}", description: "Phòng ban" },
  conversation: { id: "kb.feedback-detail-dialog.conversation", defaultMessage: "Hội thoại: {c}", description: "Hội thoại gốc" },
});

export function FeedbackDetailDialog({
  row, onClose,
}: { row: KbFeedbackRow; onClose: () => void }) {
  // R-15: đọc CẢ `tier`, không chỉ verdict. Người quản trị đọc hộp này để phán
  // "Tím trả lời sai" hay "văn bản nguồn sai"; dán "Không đủ căn cứ" lên một câu
  // vốn NGOÀI kho văn bản (hoặc một việc cần thao tác) đẩy họ đi tìm một lỗ hổng
  // tài liệu không tồn tại — chính cái R-15 đi sửa ở đường trả lời.
  const verdict = verdictLabel(row.verdict, row.tier);

  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.title)}
      size="lg"
      footer={<Button onClick={onClose}>{t(MSG.close)}</Button>}
    >
      <div className="flex flex-col gap-4 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <Badge
            className={row.feedback === 1 ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}
          >
            {feedbackValueLabel(row.feedback)}
          </Badge>
          {row.feedback_reason && (
            <Badge className="bg-card-2 text-ink">{feedbackReasonLabel(row.feedback_reason)}</Badge>
          )}
          {verdict && <Badge className={verdict.cls}>{verdict.text}</Badge>}
          {row.tier && <span className="text-xs text-muted">{t(MSG.tier, { tier: row.tier })}</span>}
          <span className="text-xs text-muted">· {fmtDateTime(row.created_at)}</span>
          {row.user_sub && <span className="text-xs text-muted">· {row.user_sub}</span>}
        </div>

        {row.feedback_note && (
          <section>
            <h4 className="text-xs font-semibold uppercase text-muted">{t(MSG.note)}</h4>
            <p className="mt-1 whitespace-pre-wrap rounded-xl bg-card-2 px-3 py-2 text-ink" data-i18n="user-content">
              {/* R-14: ghi chú có thể chứa link người gửi dán vào. */}
              <Linkify text={row.feedback_note} />
            </p>
          </section>
        )}

        <section>
          <h4 className="text-xs font-semibold uppercase text-muted">{t(MSG.question)}</h4>
          <p className="mt-1 whitespace-pre-wrap text-ink" data-i18n="user-content">{row.question || t(MSG.noQuestion)}</p>
          {row.standalone_question && row.standalone_question !== row.question && (
            <p className="mt-1 text-xs text-muted">
              {t(MSG.understood)} <span className="text-ink" data-i18n="user-content">{row.standalone_question}</span>
            </p>
          )}
        </section>

        <section>
          <h4 className="text-xs font-semibold uppercase text-muted">{t(MSG.answer)}</h4>
          <p className="mt-1 whitespace-pre-wrap text-ink" data-i18n="user-content">
            <Linkify text={row.answer} />
          </p>
          <CitationList citations={row.citations ?? []} />
        </section>

        <section>
          <h4 className="text-xs font-semibold uppercase text-muted">{t(MSG.source)}</h4>
          <div className="mt-1"><FeedbackAnswerSource source={row.answer_source} /></div>
          <p className="mt-1 text-xs text-muted">{t(MSG.dept, { d: departmentLabel(row.department_slug) })}</p>
        </section>

        <p className="text-xs text-muted">
          {t(MSG.conversation, { c: row.conversation_title || row.conversation_id })}
        </p>
      </div>
    </Modal>
  );
}
