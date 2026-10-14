/**
 * Tab "Câu chưa trả lời được" — backlog mọi lượt từ chối (R-07). Đây là danh sách
 * việc "bổ sung văn bản", nên câu hỏi đã được redact PII trước khi lưu (R-08).
 */
import { useQuery } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { fmtDateTime } from "@/lib/format";
import { unansweredReasonLabel } from "@/lib/kbLabels";
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";

export function UnansweredTab() {
  const backlog = useQuery({ queryKey: ["kb", "unanswered"], queryFn: () => kbApi.listUnanswered() });

  if (backlog.isLoading) return <Spinner label="Đang tải backlog…" />;
  if (backlog.isError) {
    return <ErrorNote message="Không tải được backlog — có thể bạn thiếu quyền kb.admin." />;
  }
  if (!backlog.data?.length) {
    return (
      <EmptyState
        title="Không có câu hỏi nào bị từ chối"
        hint="Mỗi lần trợ lý không đủ căn cứ để trả lời, câu hỏi sẽ xuất hiện ở đây."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[44rem] text-left text-sm">
        <caption className="sr-only">Câu hỏi chưa trả lời được</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">Câu hỏi (đã che dữ liệu cá nhân)</th>
            <th scope="col" className="px-4 py-3">Lý do</th>
            <th scope="col" className="px-4 py-3">Dừng ở tầng</th>
            <th scope="col" className="px-4 py-3">Thời điểm</th>
          </tr>
        </thead>
        <tbody>
          {backlog.data.map((row) => (
            <tr key={row.id} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 text-ink">{row.question_redacted}</td>
              <td className="px-4 py-3 text-xs text-muted">{unansweredReasonLabel(row.reason)}</td>
              <td className="px-4 py-3 text-xs text-muted">
                {row.stopped_at_tier || "—"}
                {row.top_score != null && ` · điểm ${row.top_score.toFixed(2)}`}
              </td>
              <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
