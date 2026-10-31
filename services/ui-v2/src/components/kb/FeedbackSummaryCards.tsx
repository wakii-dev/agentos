/**
 * Thẻ tổng hợp đánh giá (spec kb-feedback-wave **R-9**, #5).
 *
 * Đếm trên CÙNG bộ lọc với danh sách bên dưới (backend dùng chung một WHERE), nên
 * con số ở đây không bao giờ nói khác các dòng đang hiện.
 *
 * `by_reason` luôn đủ 5 khoá kể cả 0 ⇒ hàng thẻ không nhảy chỗ khi dữ liệu đổi.
 */
import { FEEDBACK_REASONS, type KbFeedbackSummary } from "@/lib/kbFeedbackTypes";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  summary: { id: "kb.feedback-summary-cards.summary", defaultMessage: "Tổng hợp đánh giá", description: "aria-label" },
  total: { id: "kb.feedback-summary-cards.total", defaultMessage: "Lượt đã đánh giá", description: "Ô số tổng hợp" },
  up: { id: "kb.feedback-summary-cards.up", defaultMessage: "Hữu ích 👍", description: "Ô số tổng hợp" },
  down: { id: "kb.feedback-summary-cards.down", defaultMessage: "Chưa hữu ích 👎", description: "Ô số tổng hợp" },
  noReason: { id: "kb.feedback-summary-cards.no-reason", defaultMessage: "Không nêu lý do", description: "Ô số tổng hợp" },
});

function Stat({ label, value, cls }: { label: string; value: number; cls?: string }) {
  return (
    <div className="rounded-xl border border-line-soft bg-card-2 px-3 py-2">
      <p className="text-xs text-muted">{label}</p>
      <p className={`text-lg font-semibold ${cls ?? "text-ink"}`}>{value}</p>
    </div>
  );
}

export function FeedbackSummaryCards({ summary }: { summary: KbFeedbackSummary }) {
  return (
    // Vùng có nhãn: cùng một chữ ("Hữu ích 👍") xuất hiện cả ở thẻ và ở ô lọc, nên
    // người dùng trình đọc màn hình (và test) cần biết mình đang ở khối nào.
    <section aria-label={t(MSG.summary)} className="flex flex-col gap-2">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label={t(MSG.total)} value={summary.total} />
        <Stat label={t(MSG.up)} value={summary.up} cls="text-status-ok" />
        <Stat label={t(MSG.down)} value={summary.down} cls="text-status-err" />
        <Stat label={t(MSG.noReason)} value={summary.no_reason} cls="text-muted" />
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {FEEDBACK_REASONS.map((r) => (
          <Stat key={r.id} label={r.label} value={summary.by_reason?.[r.id] ?? 0} />
        ))}
      </div>
    </section>
  );
}
