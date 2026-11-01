/**
 * Mâu thuẫn nội dung đang mở — phần dưới của tab "Nhật ký cổng" (spec R-24, R-25). Tách khỏi
 * `GateLogTab.tsx` (budget 300 LOC, v2 T-23 thêm tab con + phòng ban); không đổi hành vi.
 * Hệ thống cố tình KHÔNG tự chọn bên nào (ADR-0054) — người xử lý đánh dấu "đã xử lý".
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { conflictKindLabel, faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import { fmtDateTime } from "@/lib/format";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  markError: { id: "kb.gate-log-conflicts.mark-error", defaultMessage: "Không đánh dấu được mâu thuẫn.", description: "Lỗi" },
  loading: { id: "kb.gate-log-conflicts.loading", defaultMessage: "Đang tải mâu thuẫn…", description: "Spinner" },
  loadError: { id: "kb.gate-log-conflicts.load-error", defaultMessage: "Không tải được danh sách mâu thuẫn.", description: "Lỗi" },
  emptyTitle: { id: "kb.gate-log-conflicts.empty-title", defaultMessage: "Không có mâu thuẫn nào đang mở", description: "Rỗng" },
  emptyHint: { id: "kb.gate-log-conflicts.empty-hint", defaultMessage: "Mâu thuẫn xuất hiện khi hai nguồn đang hiệu lực nói khác nhau cùng một phạm vi, hoặc khi hai bản văn bản không xếp được thứ tự theo ngày ghi trong văn bản.", description: "Rỗng" },
  caption: { id: "kb.gate-log-conflicts.caption", defaultMessage: "Mâu thuẫn nội dung đang mở", description: "Caption" },
  colKind: { id: "kb.gate-log-conflicts.col-kind", defaultMessage: "Loại", description: "Tiêu đề cột" },
  colSubject: { id: "kb.gate-log-conflicts.col-subject", defaultMessage: "Đối tượng", description: "Tiêu đề cột" },
  colDetail: { id: "kb.gate-log-conflicts.col-detail", defaultMessage: "Chi tiết", description: "Tiêu đề cột" },
  colScope: { id: "kb.gate-log-conflicts.col-scope", defaultMessage: "Phạm vi", description: "Tiêu đề cột" },
  colAt: { id: "kb.gate-log-conflicts.col-at", defaultMessage: "Thời điểm", description: "Tiêu đề cột" },
  colActions: { id: "kb.gate-log-conflicts.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  resolved: { id: "kb.gate-log-conflicts.resolved", defaultMessage: "Đã xử lý", description: "Nút đánh dấu đã xử lý" },
  note: { id: "kb.gate-log-conflicts.note", defaultMessage: "Đánh dấu \"đã xử lý\" chỉ đóng việc theo dõi — nội dung chỉ trở lại câu trả lời nhanh khi văn bản nguồn được sửa và chạy lại qua cổng.", description: "Giải thích đánh dấu đã xử lý" },
});

export function ConflictsPanel() {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const conflicts = useQuery({
    queryKey: ["kb", "conflicts"],
    queryFn: () => kbFaqApi.listConflicts(),
  });

  const resolve = useMutation({
    mutationFn: (id: number) => kbFaqApi.resolveConflict(id),
    onMutate: () => setError(""),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "conflicts"] }),
    onError: (err) => setError(faqErrorMessage(err, t(MSG.markError))),
  });

  if (conflicts.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (conflicts.isError) return <ErrorNote message={t(MSG.loadError)} />;

  const rows = conflicts.data ?? [];
  if (rows.length === 0) {
    return (
      <EmptyState
        title={t(MSG.emptyTitle)}
        hint={t(MSG.emptyHint)}
      />
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {error && <ErrorNote message={error} />}
      <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[48rem] text-left text-sm">
          <caption className="sr-only">{t(MSG.caption)}</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              <th scope="col" className="px-4 py-3">{t(MSG.colKind)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colSubject)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colDetail)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colScope)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colAt)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colActions)}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3 text-xs text-ink">{conflictKindLabel(row.kind)}</td>
                <td className="px-4 py-3 text-xs text-muted">
                  <p>{row.subject_a}</p>
                  <p>{row.subject_b}</p>
                </td>
                <td className="px-4 py-3 text-xs text-ink">{row.detail || row.attribute}</td>
                <td className="px-4 py-3 text-xs text-muted">{row.scope_label || "—"}</td>
                <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
                <td className="px-4 py-3">
                  <Button
                    variant="ghost"
                    className="px-2 py-1 text-xs"
                    disabled={resolve.isPending}
                    onClick={() => resolve.mutate(row.id)}
                  >
                    {t(MSG.resolved)}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted">
        {t(MSG.note)}
      </p>
    </div>
  );
}
