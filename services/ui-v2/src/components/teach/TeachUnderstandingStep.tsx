/**
 * Bước ① "Hiểu việc" của cột phải trang Dạy việc (spec `ui-ux-polish-wave-2` R-A2): hệ thống hiểu
 * việc của người dạy thế nào — tóm tắt, dữ liệu dùng tới, quy tắc đã ghi nhận (điều người dạy NÓI,
 * `analysis.business_rules`), câu còn thiếu, ghi chú, bước cần duyệt. Đọc từ `draftUnderstanding`
 * (thuần); component không tự suy luận. Sửa bằng lời ở hội thoại.
 */
import { ClipboardList } from "lucide-react";
import { draftUnderstanding } from "@/components/teach/teachDraftModel";
import type { TeachDraft } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  understanding: { id: "teach.draft-panel.understanding", defaultMessage: "Hệ thống hiểu việc của bạn", description: "Tiêu đề thẻ: hệ thống hiểu việc thế nào" },
  understandingEmpty: { id: "teach.draft-panel.understanding-empty", defaultMessage: "Chưa có gì — hãy mô tả việc bên trái hoặc kéo một file mẫu vào.", description: "Gợi ý khi bản nháp chưa có tóm tắt" },
  dataSources: { id: "teach.draft-panel.data-sources", defaultMessage: "Dữ liệu dùng tới", description: "Tiêu đề danh sách nguồn dữ liệu" },
  unnamedSource: { id: "teach.draft-panel.unnamed-source", defaultMessage: "Nguồn chưa đặt tên", description: "Tên thay thế khi nguồn dữ liệu chưa có tên" },
  rules: { id: "teach.draft-panel.rules", defaultMessage: "Quy tắc đã ghi nhận", description: "Tiêu đề danh sách quy tắc" },
  openQuestions: { id: "teach.draft-panel.open-questions", defaultMessage: "Còn thiếu thông tin", description: "Tiêu đề danh sách câu hỏi còn mở" },
  notes: { id: "teach.draft-panel.notes", defaultMessage: "Ghi chú của hệ thống", description: "Tiêu đề danh sách ghi chú của hệ thống" },
  approvals: { id: "teach.draft-panel.approvals", defaultMessage: "Có bước cần người duyệt: {steps}.", description: "Câu liệt kê bước cần duyệt; {steps} = danh sách bước nối bằng “; ”" },
});

export function TeachUnderstandingStep({ draft }: { draft: TeachDraft | null }) {
  const understanding = draftUnderstanding(draft);
  return (
    <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
      <header className="flex items-center gap-2">
        <ClipboardList className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">{t(MSG.understanding)}</h2>
      </header>
      {understanding.summary === "" ? (
        <p className="mt-3 text-sm leading-6 text-muted">
          {t(MSG.understandingEmpty)}
        </p>
      ) : (
        <p className="mt-3 text-sm leading-6 text-ink" data-i18n="user-content">{understanding.summary}</p>
      )}

      {understanding.dataSources.length > 0 && (
        <dl className="mt-4 flex flex-col gap-2">
          <dt className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.dataSources)}</dt>
          {understanding.dataSources.map((source) => (
            <dd key={`${source.name}-${source.description}`} className="text-sm leading-6 text-ink" data-i18n="user-content">
              <span className="font-medium">{source.name || t(MSG.unnamedSource)}</span>
              {source.description && <span className="text-muted"> — {source.description}</span>}
            </dd>
          ))}
        </dl>
      )}

      {understanding.rules.length > 0 && (
        <div className="mt-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.rules)}</p>
          <ul className="mt-1 flex flex-col gap-1" data-i18n="user-content">
            {understanding.rules.map((rule) => (
              <li key={rule} className="text-sm leading-6 text-ink">• {rule}</li>
            ))}
          </ul>
        </div>
      )}

      {understanding.openQuestions.length > 0 && (
        <div className="mt-4 rounded-xl border border-status-warn/30 bg-status-warn-bg px-3 py-2">
          <p className="text-xs font-semibold text-status-warn">{t(MSG.openQuestions)}</p>
          <ul className="mt-1 flex flex-col gap-1" data-i18n="user-content">
            {understanding.openQuestions.map((question) => (
              <li key={question} className="text-sm leading-6 text-ink">• {question}</li>
            ))}
          </ul>
        </div>
      )}

      {understanding.notes.length > 0 && (
        <div className="mt-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.notes)}</p>
          <ul className="mt-1 flex flex-col gap-1" data-i18n="user-content">
            {understanding.notes.map((note) => (
              <li key={note} className="text-sm leading-6 text-muted">• {note}</li>
            ))}
          </ul>
        </div>
      )}

      {understanding.approvals.length > 0 && (
        <p className="mt-4 text-sm leading-6 text-muted">
          {t(MSG.approvals, { steps: understanding.approvals.join("; ") })}
        </p>
      )}
    </article>
  );
}