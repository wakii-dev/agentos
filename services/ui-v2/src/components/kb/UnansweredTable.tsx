/**
 * Bảng backlog của tab "Câu chưa trả lời được" — tách khỏi `UnansweredList.tsx` (budget 300
 * LOC) khi kb-learning-loop thêm cột Nhóm nguyên nhân (R-2) và hai thao tác "Chẩn đoán" (R-1)
 * · "Đánh dấu ca kiểm" (R-3). Presentational: không tự gọi API.
 */
import { Plus } from "lucide-react";
import { faqStatusLabel } from "@/lib/kbFaqApi";
import type { KbUnansweredRow } from "@/lib/kbFaqTypes";
import type { KbUnansweredGroupDef } from "@/lib/kbLearningTypes";
import { fmtDateTime } from "@/lib/format";
import { unansweredReasonLabel } from "@/lib/kbLabels";
import { groupLabel } from "@/lib/kbLearningLabels";
import { departmentLabel } from "@/lib/kbQualityLabels";
import { Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  resolved: { id: "kb.unanswered-table.resolved", defaultMessage: "✓ Đã xử lý", description: "Đã xử lý" },
  created: { id: "kb.unanswered-table.created", defaultMessage: "Đã tạo", description: "Đã tạo FAQ" },
  openFaqAria: { id: "kb.unanswered-table.open-faq-aria", defaultMessage: "Mở FAQ {code}", description: "aria-label" },
  handled: { id: "kb.unanswered-table.handled", defaultMessage: "Đã xử lý", description: "Trạng thái" },
  createAria: { id: "kb.unanswered-table.create-aria", defaultMessage: "Tạo câu hỏi đáp cho câu chưa trả lời #{id}", description: "aria-label" },
  create: { id: "kb.unanswered-table.create", defaultMessage: "Tạo câu hỏi đáp", description: "Nút" },
  caption: { id: "kb.unanswered-table.caption", defaultMessage: "Câu hỏi chưa trả lời được", description: "Caption" },
  colQ: { id: "kb.unanswered-table.col-q", defaultMessage: "Câu hỏi (đã che dữ liệu cá nhân)", description: "Tiêu đề cột" },
  colGroup: { id: "kb.unanswered-table.col-group", defaultMessage: "Nhóm nguyên nhân", description: "Tiêu đề cột" },
  colReason: { id: "kb.unanswered-table.col-reason", defaultMessage: "Lý do", description: "Tiêu đề cột" },
  colCategory: { id: "kb.unanswered-table.col-category", defaultMessage: "Danh mục", description: "Tiêu đề cột" },
  colTier: { id: "kb.unanswered-table.col-tier", defaultMessage: "Dừng ở tầng", description: "Tiêu đề cột" },
  colAt: { id: "kb.unanswered-table.col-at", defaultMessage: "Thời điểm", description: "Tiêu đề cột" },
  colActions: { id: "kb.unanswered-table.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  dept: { id: "kb.unanswered-table.dept", defaultMessage: "Phòng ban: {d}", description: "Phòng ban" },
  score: { id: "kb.unanswered-table.score", defaultMessage: " · điểm {s}", description: "Hậu tố điểm (giữ dấu cách đầu)" },
  diagAria: { id: "kb.unanswered-table.diag-aria", defaultMessage: "Xem chẩn đoán câu #{id}", description: "aria-label" },
  diag: { id: "kb.unanswered-table.diag", defaultMessage: "Chẩn đoán", description: "Nút" },
  markAria: { id: "kb.unanswered-table.mark-aria", defaultMessage: "Đánh dấu ca kiểm cho câu #{id}", description: "aria-label" },
  mark: { id: "kb.unanswered-table.mark", defaultMessage: "Đánh dấu ca kiểm", description: "Nút" },
});

const LINK_CLS =
  "font-semibold text-accent underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/**
 * Ô FAQ của một dòng (v2 R-52): FAQ đã tạo từ câu này ⇒ "Đã tạo VB-…-Fnnn · trạng thái";
 * chưa có ⇒ nút tạo — trừ Quản trị chỉ xem (`admin_read_only`, D-15) thì "—".
 */
function FaqAction({ row, canCreate, onCreate, onOpenFaq }: {
  row: KbUnansweredRow; canCreate: boolean;
  onCreate: () => void; onOpenFaq: (id: number, code: string) => void;
}) {
  if (row.created_faq_id != null) {
    const code = row.created_faq_code || `#${row.created_faq_id}`;
    const faqId = row.created_faq_id;
    return (
      <p className="text-xs text-muted">
        {row.resolved_at ? <span className="text-status-ok">{t(MSG.resolved)}</span> : t(MSG.created)}{" "}
        <button type="button" onClick={() => onOpenFaq(faqId, code)} aria-label={t(MSG.openFaqAria, { code })} className={LINK_CLS}>
          {code}
        </button>
        {row.created_faq_status && ` · ${faqStatusLabel(row.created_faq_status)}`}
      </p>
    );
  }
  if (row.resolved_at) return <span className="text-xs text-status-ok">{t(MSG.handled)}</span>;
  if (!canCreate) return <span className="text-xs text-muted">—</span>;
  return (
    <Button variant="ghost" className="px-2 py-1 text-xs" onClick={onCreate}
      aria-label={t(MSG.createAria, { id: row.id })}>
      <Plus className="h-3 w-3" aria-hidden="true" /> {t(MSG.create)}
    </Button>
  );
}

export function UnansweredTable({ rows, groups, canCreate, onCreate, onOpenFaq, onDiagnose, onMarkCase }: {
  rows: KbUnansweredRow[];
  /** Từ vựng nhóm do API trả (`/kb/unanswered/groups`). */
  groups: readonly KbUnansweredGroupDef[];
  canCreate: boolean;
  onCreate: (row: KbUnansweredRow) => void;
  onOpenFaq: (id: number, code: string) => void;
  onDiagnose: (row: KbUnansweredRow) => void;
  onMarkCase: (row: KbUnansweredRow) => void;
}) {
  return (
    <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[64rem] text-left text-sm">
        <caption className="sr-only">{t(MSG.caption)}</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">{t(MSG.colQ)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colGroup)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colReason)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colCategory)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colTier)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colAt)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colActions)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 text-ink" data-i18n="user-content">{row.question_redacted}</td>
              <td className="px-4 py-3 text-xs text-ink">{groupLabel(row.diagnosis_group, groups)}</td>
              <td className="px-4 py-3 text-xs text-muted">{unansweredReasonLabel(row.reason)}</td>
              {/* Nhãn danh mục do API trả — không tra lại từ GET /kb/categories. */}
              <td className="px-4 py-3 text-xs text-muted">
                <p>{row.category_label || "—"}</p>
                <p>{t(MSG.dept, { d: departmentLabel(row.department_slug) })}</p>
              </td>
              <td className="px-4 py-3 text-xs text-muted">
                {row.stopped_at_tier || "—"}
                {row.top_score != null && t(MSG.score, { s: row.top_score.toFixed(2) })}
              </td>
              <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
              <td className="px-4 py-3">
                <div className="flex flex-col items-start gap-1">
                  <FaqAction row={row} canCreate={canCreate} onCreate={() => onCreate(row)} onOpenFaq={onOpenFaq} />
                  <button type="button" className={`text-xs ${LINK_CLS}`} onClick={() => onDiagnose(row)}
                    aria-label={t(MSG.diagAria, { id: row.id })}>
                    {t(MSG.diag)}
                  </button>
                  <button type="button" className={`text-xs ${LINK_CLS}`} onClick={() => onMarkCase(row)}
                    aria-label={t(MSG.markAria, { id: row.id })}>
                    {t(MSG.mark)}
                  </button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
