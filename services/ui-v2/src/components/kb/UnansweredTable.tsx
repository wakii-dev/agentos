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
        {row.resolved_at ? <span className="text-status-ok">✓ Đã xử lý</span> : "Đã tạo"}{" "}
        <button type="button" onClick={() => onOpenFaq(faqId, code)} aria-label={`Mở FAQ ${code}`} className={LINK_CLS}>
          {code}
        </button>
        {row.created_faq_status && ` · ${faqStatusLabel(row.created_faq_status)}`}
      </p>
    );
  }
  if (row.resolved_at) return <span className="text-xs text-status-ok">Đã xử lý</span>;
  if (!canCreate) return <span className="text-xs text-muted">—</span>;
  return (
    <Button variant="ghost" className="px-2 py-1 text-xs" onClick={onCreate}
      aria-label={`Tạo câu hỏi đáp cho câu chưa trả lời #${row.id}`}>
      <Plus className="h-3 w-3" aria-hidden="true" /> Tạo câu hỏi đáp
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
    <div className="overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[64rem] text-left text-sm">
        <caption className="sr-only">Câu hỏi chưa trả lời được</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">Câu hỏi (đã che dữ liệu cá nhân)</th>
            <th scope="col" className="px-4 py-3">Nhóm nguyên nhân</th>
            <th scope="col" className="px-4 py-3">Lý do</th>
            <th scope="col" className="px-4 py-3">Danh mục</th>
            <th scope="col" className="px-4 py-3">Dừng ở tầng</th>
            <th scope="col" className="px-4 py-3">Thời điểm</th>
            <th scope="col" className="px-4 py-3">Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 text-ink">{row.question_redacted}</td>
              <td className="px-4 py-3 text-xs text-ink">{groupLabel(row.diagnosis_group, groups)}</td>
              <td className="px-4 py-3 text-xs text-muted">{unansweredReasonLabel(row.reason)}</td>
              {/* Nhãn danh mục do API trả — không tra lại từ GET /kb/categories. */}
              <td className="px-4 py-3 text-xs text-muted">
                <p>{row.category_label || "—"}</p>
                <p>Phòng ban: {departmentLabel(row.department_slug)}</p>
              </td>
              <td className="px-4 py-3 text-xs text-muted">
                {row.stopped_at_tier || "—"}
                {row.top_score != null && ` · điểm ${row.top_score.toFixed(2)}`}
              </td>
              <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
              <td className="px-4 py-3">
                <div className="flex flex-col items-start gap-1">
                  <FaqAction row={row} canCreate={canCreate} onCreate={() => onCreate(row)} onOpenFaq={onOpenFaq} />
                  <button type="button" className={`text-xs ${LINK_CLS}`} onClick={() => onDiagnose(row)}
                    aria-label={`Xem chẩn đoán câu #${row.id}`}>
                    Chẩn đoán
                  </button>
                  <button type="button" className={`text-xs ${LINK_CLS}`} onClick={() => onMarkCase(row)}
                    aria-label={`Đánh dấu ca kiểm cho câu #${row.id}`}>
                    Đánh dấu ca kiểm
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
