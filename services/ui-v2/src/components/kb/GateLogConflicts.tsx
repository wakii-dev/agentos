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
    onError: (err) => setError(faqErrorMessage(err, "Không đánh dấu được mâu thuẫn.")),
  });

  if (conflicts.isLoading) return <Spinner label="Đang tải mâu thuẫn…" />;
  if (conflicts.isError) return <ErrorNote message="Không tải được danh sách mâu thuẫn." />;

  const rows = conflicts.data ?? [];
  if (rows.length === 0) {
    return (
      <EmptyState
        title="Không có mâu thuẫn nào đang mở"
        hint="Mâu thuẫn xuất hiện khi hai nguồn đang hiệu lực nói khác nhau cùng một phạm vi, hoặc khi hai bản văn bản không xếp được thứ tự theo ngày ghi trong văn bản."
      />
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {error && <ErrorNote message={error} />}
      <div className="overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[48rem] text-left text-sm">
          <caption className="sr-only">Mâu thuẫn nội dung đang mở</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              <th scope="col" className="px-4 py-3">Loại</th>
              <th scope="col" className="px-4 py-3">Đối tượng</th>
              <th scope="col" className="px-4 py-3">Chi tiết</th>
              <th scope="col" className="px-4 py-3">Phạm vi</th>
              <th scope="col" className="px-4 py-3">Thời điểm</th>
              <th scope="col" className="px-4 py-3">Thao tác</th>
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
                    Đã xử lý
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted">
        Đánh dấu "đã xử lý" chỉ đóng việc theo dõi — nội dung chỉ trở lại câu trả lời
        nhanh khi văn bản nguồn được sửa và chạy lại qua cổng.
      </p>
    </div>
  );
}
