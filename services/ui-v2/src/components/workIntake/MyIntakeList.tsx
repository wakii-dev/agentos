/**
 * "Việc của tôi" (spec work-intake T-19, `/work-intake/mine`): các phiếu của chính người dùng, lọc trạng thái tuỳ
 * chọn, phân trang cursor "Xem thêm" (mẫu `components/feedback/FeedbackList.tsx`). Bản nháp / đang xác nhận mở lại
 * form kể việc (`/work-intake/:id/story`); phiếu đã gửi mở chi tiết (`/work-intake/:id`). Không có thông báo đổi
 * trạng thái giai đoạn này (OQ-31) — người gửi xem trạng thái ở đây.
 */
import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { WORK_INTAKE_KEYS, workIntakeApi } from "@/lib/workIntakeApi";
import { WORK_INTAKE_STATUSES, type WorkIntakeStatus, type WorkIntakeSummary } from "@/lib/workIntakeTypes";
import { rowWorkplaceLabel } from "@/components/workIntake/workIntakeCopy";
import {
  INPUT_CLS, IntakeStatusBadge, LoadMore, statusLabel, TD, TH, useIntakePages,
} from "@/components/workIntake/workIntakePortal";

const MSG = defineMessages({
  title: { id: "work.intake.mine.title", defaultMessage: "Phiếu của tôi", description: "Tiêu đề danh sách phiếu của người dùng" },
  status: { id: "work.intake.mine.filter.status", defaultMessage: "Trạng thái", description: "Nhãn ô lọc trạng thái" },
  any: { id: "work.intake.mine.filter.any", defaultMessage: "Mọi trạng thái", description: "Lựa chọn: không lọc trạng thái" },
  loading: { id: "work.intake.mine.loading", defaultMessage: "Đang tải phiếu…", description: "Spinner tải danh sách" },
  loadError: { id: "work.intake.mine.load-error", defaultMessage: "Không tải được danh sách phiếu.", description: "Lỗi tải danh sách" },
  empty: { id: "work.intake.mine.empty", defaultMessage: "Chưa có phiếu nào", description: "Danh sách rỗng" },
  emptyHint: { id: "work.intake.mine.empty-hint", defaultMessage: "Kể một việc đang làm hằng ngày để giao cho Oshin số.", description: "Gợi ý dưới danh sách rỗng" },
  draft: { id: "work.intake.mine.draft", defaultMessage: "Bản nháp", description: "Thay mã phiếu khi phiếu chưa gửi" },
  colCode: { id: "work.intake.mine.col.code", defaultMessage: "Mã", description: "Cột mã phiếu" },
  colTitle: { id: "work.intake.mine.col.title", defaultMessage: "Việc muốn giao", description: "Cột tiêu đề phiếu" },
  colStatus: { id: "work.intake.mine.col.status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colMode: { id: "work.intake.mine.col.mode", defaultMessage: "Nơi làm", description: "Cột chế độ nơi làm" },
  colUpdated: { id: "work.intake.mine.col.updated", defaultMessage: "Cập nhật", description: "Cột thời điểm cập nhật" },
});

/** Bản nháp / đang xác nhận ⇒ mở lại form kể việc; còn lại ⇒ chi tiết. */
export function mineRowPath(row: Pick<WorkIntakeSummary, "intake_id" | "status">): string {
  const base = `/work-intake/${encodeURIComponent(row.intake_id)}`;
  return row.status === "draft" || row.status === "asking" ? `${base}/story` : base;
}

export function MyIntakeList() {
  const id = useId();
  const [status, setStatus] = useState<WorkIntakeStatus | undefined>(undefined);
  const { list, items } = useIntakePages(
    WORK_INTAKE_KEYS.mine({ status }),
    (cursor) => workIntakeApi.listMine({ status, cursor }),
  );
  return (
    <section aria-labelledby={`${id}-title`} className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 id={`${id}-title`} className="text-2xl font-semibold text-ink">{t(MSG.title)}</h1>
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-status`} className="text-xs font-medium text-ink">{t(MSG.status)}</label>
          <select
            id={`${id}-status`} className={INPUT_CLS} value={status ?? ""}
            onChange={(e) => setStatus((e.target.value || undefined) as WorkIntakeStatus | undefined)}
          >
            <option value="">{t(MSG.any)}</option>
            {WORK_INTAKE_STATUSES.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
          </select>
        </div>
      </div>
      {list.isLoading && <Spinner label={t(MSG.loading)} />}
      {list.isError && !list.isFetchNextPageError && <ErrorNote message={formatApiError(list.error, t(MSG.loadError))} />}
      {list.isSuccess && items.length === 0 && <EmptyState title={t(MSG.empty)} hint={t(MSG.emptyHint)} />}
      {items.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line bg-card">
          <table className="w-full text-left text-sm" aria-label={t(MSG.title)}>
            <thead className="border-b border-line text-xs text-muted">
              <tr>
                <th scope="col" className={TH}>{t(MSG.colCode)}</th>
                <th scope="col" className={TH}>{t(MSG.colTitle)}</th>
                <th scope="col" className={TH}>{t(MSG.colStatus)}</th>
                <th scope="col" className={TH}>{t(MSG.colMode)}</th>
                <th scope="col" className={TH}>{t(MSG.colUpdated)}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr key={row.intake_id} className="border-b border-line last:border-b-0">
                  <td className={TD}>
                    <Link to={mineRowPath(row)} className="font-semibold text-accent hover:underline">{row.code ?? t(MSG.draft)}</Link>
                  </td>
                  <td className={`${TD} text-ink`} data-i18n="user-content">{row.title}</td>
                  <td className={TD}><IntakeStatusBadge status={row.status} /></td>
                  <td className={`${TD} text-ink`}>{rowWorkplaceLabel(row)}</td>
                  <td className={`${TD} text-muted`}>{fmtDateTime(row.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <LoadMore list={list} />
    </section>
  );
}
