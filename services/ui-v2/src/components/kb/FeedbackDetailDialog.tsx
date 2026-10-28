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
      title="Chi tiết lượt đánh giá"
      size="lg"
      footer={<Button onClick={onClose}>Đóng</Button>}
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
          {row.tier && <span className="text-xs text-muted">tier {row.tier}</span>}
          <span className="text-xs text-muted">· {fmtDateTime(row.created_at)}</span>
          {row.user_sub && <span className="text-xs text-muted">· {row.user_sub}</span>}
        </div>

        {row.feedback_note && (
          <section>
            <h4 className="text-xs font-semibold uppercase text-muted">Ghi chú của người gửi</h4>
            <p className="mt-1 whitespace-pre-wrap rounded-xl bg-card-2 px-3 py-2 text-ink">
              {/* R-14: ghi chú có thể chứa link người gửi dán vào. */}
              <Linkify text={row.feedback_note} />
            </p>
          </section>
        )}

        <section>
          <h4 className="text-xs font-semibold uppercase text-muted">Câu hỏi của nhân viên</h4>
          <p className="mt-1 whitespace-pre-wrap text-ink">{row.question || "(không lấy được câu hỏi)"}</p>
          {row.standalone_question && row.standalone_question !== row.question && (
            <p className="mt-1 text-xs text-muted">
              Tím hiểu thành: <span className="text-ink">{row.standalone_question}</span>
            </p>
          )}
        </section>

        <section>
          <h4 className="text-xs font-semibold uppercase text-muted">Câu trả lời của Tím</h4>
          <p className="mt-1 whitespace-pre-wrap text-ink">
            <Linkify text={row.answer} />
          </p>
          <CitationList citations={row.citations ?? []} />
        </section>

        <section>
          <h4 className="text-xs font-semibold uppercase text-muted">Nguồn trả lời</h4>
          <div className="mt-1"><FeedbackAnswerSource source={row.answer_source} /></div>
          <p className="mt-1 text-xs text-muted">Phòng ban: {departmentLabel(row.department_slug)}</p>
        </section>

        <p className="text-xs text-muted">
          Hội thoại: {row.conversation_title || row.conversation_id}
        </p>
      </div>
    </Modal>
  );
}
