/**
 * Danh sách bản ghi của một kỹ năng (`GET /skills/{id}/recordings` — mảng PHẲNG,
 * sắp theo `version DESC`). Mỗi dòng mở được "xem lại" hoặc "sửa các bước".
 */
import { Link } from "react-router-dom";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime, fmtVersion } from "@/lib/format";
import { recordingStatusLabel, type RecordingSummary } from "@/lib/recordingApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loading: { id: "teach.recording-library-table.loading", defaultMessage: "Đang tải bản ghi…", description: "Spinner khi tải danh sách thao tác đã dạy" },
  error: { id: "teach.recording-library-table.load-error", defaultMessage: "Không tải được danh sách bản ghi — có thể bạn thiếu quyền recording.manage.", description: "Lỗi tải danh sách thao tác đã dạy (thường do thiếu quyền)" },
  emptyTitle: { id: "teach.recording-library-table.empty-title", defaultMessage: "Kỹ năng này chưa có bản ghi nào", description: "Tiêu đề trạng thái rỗng" },
  emptyHint: { id: "teach.recording-library-table.empty-hint", defaultMessage: "Bấm “Ghi thao tác mới” để mở cổng web và dạy nhân viên số cách lấy dữ liệu.", description: "Gợi ý trạng thái rỗng" },
  caption: { id: "teach.recording-library-table.caption", defaultMessage: "Các bản ghi của kỹ năng, bản mới nhất ở trên", description: "Chú thích bảng (chỉ cho trình đọc màn hình)" },
  colVersion: { id: "teach.recording-library-table.col-version", defaultMessage: "Bản", description: "Cột phiên bản" },
  colStatus: { id: "teach.recording-library-table.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colSteps: { id: "teach.recording-library-table.col-steps", defaultMessage: "Số bước", description: "Cột số bước" },
  colRecordedAt: { id: "teach.recording-library-table.col-recorded-at", defaultMessage: "Ghi lúc", description: "Cột thời điểm ghi" },
  colRecordedBy: { id: "teach.recording-library-table.col-recorded-by", defaultMessage: "Người ghi", description: "Cột người ghi" },
  colOpen: { id: "teach.recording-library-table.col-open", defaultMessage: "Mở", description: "Cột liên kết mở" },
  review: { id: "teach.recording-library-table.review", defaultMessage: "Xem lại", description: "Liên kết xem lại bản ghi" },
  edit: { id: "teach.recording-library-table.edit", defaultMessage: "Sửa bước", description: "Liên kết sửa các bước của bản ghi" },
});

export interface RecordingLibraryTableProps {
  skillId: string;
  recordings: RecordingSummary[] | undefined;
  loading: boolean;
  error: unknown;
}

export function RecordingLibraryTable({ skillId, recordings, loading, error }: RecordingLibraryTableProps) {
  if (loading) return <Spinner label={t(MSG.loading)} />;
  if (error) {
    return <ErrorNote message={t(MSG.error)} />;
  }
  if (!recordings || recordings.length === 0) {
    return (
      <EmptyState
        title={t(MSG.emptyTitle)}
        hint={t(MSG.emptyHint)}
      />
    );
  }

  const base = `/recording-studio/${encodeURIComponent(skillId)}/recordings`;

  return (
    <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[44rem] text-left text-sm">
        <caption className="sr-only">{t(MSG.caption)}</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">{t(MSG.colVersion)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colStatus)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colSteps)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colRecordedAt)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colRecordedBy)}</th>
            <th scope="col" className="px-4 py-3 text-right">{t(MSG.colOpen)}</th>
          </tr>
        </thead>
        <tbody>
          {recordings.map((r) => {
            const status = recordingStatusLabel(r.status);
            return (
              <tr key={r.id} className="border-t border-line-soft">
                <td className="px-4 py-2.5 font-semibold text-ink">{fmtVersion(r.version)}</td>
                <td className="px-4 py-2.5"><Badge className={status.cls}>{status.text}</Badge></td>
                <td className="px-4 py-2.5 text-muted">{r.step_count ?? "—"}</td>
                <td className="px-4 py-2.5 text-muted">{fmtDateTime(r.recorded_at)}</td>
                <td className="px-4 py-2.5 text-muted" data-i18n="user-content">{r.recorded_by ?? "—"}</td>
                <td className="px-4 py-2.5 text-right">
                  <Link
                    to={`${base}/${encodeURIComponent(r.id)}/review`}
                    className="font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    {t(MSG.review)}
                  </Link>
                  <span className="px-2 text-line" aria-hidden="true">|</span>
                  <Link
                    to={`${base}/${encodeURIComponent(r.id)}/edit`}
                    className="font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    {t(MSG.edit)}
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
