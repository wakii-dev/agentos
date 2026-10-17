/**
 * Danh sách bản ghi của một kỹ năng (`GET /skills/{id}/recordings` — mảng PHẲNG,
 * sắp theo `version DESC`). Mỗi dòng mở được "xem lại" hoặc "sửa các bước".
 */
import { Link } from "react-router-dom";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { recordingStatusLabel, type RecordingSummary } from "@/lib/recordingApi";

export interface RecordingLibraryTableProps {
  skillId: string;
  recordings: RecordingSummary[] | undefined;
  loading: boolean;
  error: unknown;
}

export function RecordingLibraryTable({ skillId, recordings, loading, error }: RecordingLibraryTableProps) {
  if (loading) return <Spinner label="Đang tải bản ghi…" />;
  if (error) {
    return <ErrorNote message="Không tải được danh sách bản ghi — có thể bạn thiếu quyền recording.manage." />;
  }
  if (!recordings || recordings.length === 0) {
    return (
      <EmptyState
        title="Kỹ năng này chưa có bản ghi nào"
        hint="Bấm “Ghi thao tác mới” để mở cổng web và dạy nhân viên số cách lấy dữ liệu."
      />
    );
  }

  const base = `/recording-studio/${encodeURIComponent(skillId)}/recordings`;

  return (
    <div className="overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[44rem] text-left text-sm">
        <caption className="sr-only">Các bản ghi của kỹ năng, bản mới nhất ở trên</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">Bản</th>
            <th scope="col" className="px-4 py-3">Trạng thái</th>
            <th scope="col" className="px-4 py-3">Số bước</th>
            <th scope="col" className="px-4 py-3">Ghi lúc</th>
            <th scope="col" className="px-4 py-3">Người ghi</th>
            <th scope="col" className="px-4 py-3 text-right">Mở</th>
          </tr>
        </thead>
        <tbody>
          {recordings.map((r) => {
            const status = recordingStatusLabel(r.status);
            return (
              <tr key={r.id} className="border-t border-line-soft">
                <td className="px-4 py-2.5 font-semibold text-ink">v{r.version}</td>
                <td className="px-4 py-2.5"><Badge className={status.cls}>{status.text}</Badge></td>
                <td className="px-4 py-2.5 text-muted">{r.step_count ?? "—"}</td>
                <td className="px-4 py-2.5 text-muted">{fmtDateTime(r.recorded_at)}</td>
                <td className="px-4 py-2.5 text-muted">{r.recorded_by ?? "—"}</td>
                <td className="px-4 py-2.5 text-right">
                  <Link
                    to={`${base}/${encodeURIComponent(r.id)}/review`}
                    className="font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    Xem lại
                  </Link>
                  <span className="px-2 text-line" aria-hidden="true">|</span>
                  <Link
                    to={`${base}/${encodeURIComponent(r.id)}/edit`}
                    className="font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    Sửa bước
                  </Link>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
