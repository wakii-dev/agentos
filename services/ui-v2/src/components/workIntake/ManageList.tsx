/**
 * "Quản lý đăng ký Oshin số" — danh sách (spec work-intake T-19, `/work-intake/manage`, R-18): bộ lọc trên URL
 * (`ManageFilters`), bảng phiếu mọi tenant, xuất xlsx/csv/json theo CÙNG bộ lọc (mẫu `FeedbackExport.tsx` →
 * `saveExportFile`, đường tải duy nhất). Quá 5000 dòng ⇒ 422: hiện NGUYÊN VĂN câu của server (fail-loud). Cổng quyền
 * (`manage | view_all`) ở route/nav (T-22, AD-28); nút xuất chỉ với `work_intake.manage` (D39, cùng cổng BE của
 * `/export`; chưa biết quyền ⇒ hiện, backend là cổng thật).
 */
import { rowWorkplaceLabel } from "@/components/workIntake/workIntakeCopy";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { saveExportFile } from "@/lib/fileDownload";
import { fmtDateTime, fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { useCapabilitySet } from "@/lib/useCapability";
import { WORK_INTAKE_KEYS, workIntakeApi } from "@/lib/workIntakeApi";
import { WORK_INTAKE_EXPORT_FORMATS, type WorkIntakeExportFormat, type WorkIntakeManageFilters } from "@/lib/workIntakeTypes";
import { filtersFromParams, filtersToParams, ManageFilters } from "@/components/workIntake/ManageFilters";
import {
  dupLabel, INPUT_CLS, IntakeStatusBadge, laneLabel, LoadMore, TD, TH, useIntakePages, useWorkIntakeSettings,
} from "@/components/workIntake/workIntakePortal";

const MSG = defineMessages({
  title: { id: "work.intake.manage.title", defaultMessage: "Quản lý đăng ký Oshin số", description: "Tiêu đề màn quản lý phiếu" },
  loading: { id: "work.intake.manage.loading", defaultMessage: "Đang tải phiếu…", description: "Spinner tải danh sách quản lý" },
  loadError: { id: "work.intake.manage.load-error", defaultMessage: "Không tải được danh sách phiếu.", description: "Lỗi tải danh sách quản lý" },
  empty: { id: "work.intake.manage.empty", defaultMessage: "Không có phiếu nào khớp bộ lọc", description: "Danh sách quản lý rỗng" },
  colCode: { id: "work.intake.manage.col.code", defaultMessage: "Mã", description: "Cột mã phiếu" },
  colWorkplace: { id: "work.intake.manage.col.workplace", defaultMessage: "Nơi làm", description: "Cột nơi làm (chế độ + chuỗi)" },
  colTenant: { id: "work.intake.manage.col.tenant", defaultMessage: "Đơn vị", description: "Cột tên tenant" },
  colTitle: { id: "work.intake.manage.col.title", defaultMessage: "Việc muốn giao", description: "Cột tiêu đề phiếu" },
  colStatus: { id: "work.intake.manage.col.status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colLane: { id: "work.intake.manage.col.lane", defaultMessage: "Làn", description: "Cột làn xử lý" },
  colDup: { id: "work.intake.manage.col.dup", defaultMessage: "Mức trùng", description: "Cột mức trùng" },
  colHours: { id: "work.intake.manage.col.hours", defaultMessage: "Giờ/tháng", description: "Cột số giờ mỗi tháng" },
  colSubmitted: { id: "work.intake.manage.col.submitted", defaultMessage: "Ngày gửi", description: "Cột thời điểm gửi phiếu" },
  format: { id: "work.intake.manage.export.format", defaultMessage: "Định dạng tệp", description: "Nhãn ô chọn định dạng xuất" },
  export: { id: "work.intake.manage.export.run", defaultMessage: "Xuất tệp", description: "Nút xuất danh sách theo bộ lọc" },
  exporting: { id: "work.intake.manage.export.running", defaultMessage: "Đang xuất…", description: "Nút xuất khi đang tải" },
  exportError: { id: "work.intake.manage.export.error", defaultMessage: "Không xuất được danh sách phiếu.", description: "Lỗi xuất khi server không trả câu cụ thể" },
  noCode: { id: "work.intake.manage.no-code", defaultMessage: "Bản nháp", description: "Thay mã phiếu khi phiếu chưa có mã" },
});

const FORMAT_LABEL = defineMessages({
  xlsx: { id: "work.intake.manage.export.format.xlsx", defaultMessage: "Excel (.xlsx)", description: "Định dạng tệp xuất: Excel" },
  csv: { id: "work.intake.manage.export.format.csv", defaultMessage: "CSV", description: "Định dạng tệp xuất: CSV" },
  json: { id: "work.intake.manage.export.format.json", defaultMessage: "JSON", description: "Định dạng tệp xuất: JSON" },
}) satisfies Record<WorkIntakeExportFormat, unknown>;

function ExportControl({ filters }: { filters: WorkIntakeManageFilters }) {
  const id = useId();
  const [format, setFormat] = useState<WorkIntakeExportFormat>("xlsx");
  const run = useMutation({ mutationFn: async () => saveExportFile(await workIntakeApi.exportFile({ ...filters, format })) });
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-format`} className="text-xs font-medium text-ink">{t(MSG.format)}</label>
          <select id={`${id}-format`} className={INPUT_CLS} value={format} onChange={(e) => setFormat(e.target.value as WorkIntakeExportFormat)}>
            {WORK_INTAKE_EXPORT_FORMATS.map((f) => <option key={f} value={f}>{t(FORMAT_LABEL[f])}</option>)}
          </select>
        </div>
        <Button variant="ghost" disabled={run.isPending} onClick={() => run.mutate()}>
          <Download className="h-4 w-4" aria-hidden="true" /> {run.isPending ? t(MSG.exporting) : t(MSG.export)}
        </Button>
      </div>
      {run.isError && <ErrorNote message={formatApiError(run.error, t(MSG.exportError))} />}
    </div>
  );
}

export function ManageList() {
  const id = useId();
  const [params, setParams] = useSearchParams();
  const settings = useWorkIntakeSettings();
  const { can } = useCapabilitySet();
  const lanes = settings.data?.lanes ?? [];
  const filters = filtersFromParams(params, lanes);
  const { list, items } = useIntakePages(
    WORK_INTAKE_KEYS.manage(filters),
    (cursor) => workIntakeApi.listManage({ ...filters, cursor }),
  );
  return (
    <section aria-labelledby={`${id}-title`} className="flex flex-col gap-4">
      <h1 id={`${id}-title`} className="text-2xl font-semibold text-ink">{t(MSG.title)}</h1>
      <div className="flex flex-wrap items-end justify-between gap-3 rounded-2xl border border-line bg-card p-4">
        <ManageFilters value={filters} lanes={lanes} onChange={(next) => setParams(filtersToParams(next), { replace: true })} />
        {can("work_intake.manage") && <ExportControl filters={filters} />}
      </div>
      {list.isLoading && <Spinner label={t(MSG.loading)} />}
      {list.isError && !list.isFetchNextPageError && <ErrorNote message={formatApiError(list.error, t(MSG.loadError))} />}
      {list.isSuccess && items.length === 0 && <EmptyState title={t(MSG.empty)} />}
      {items.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line bg-card">
          <table className="w-full text-left text-sm" aria-label={t(MSG.title)}>
            <thead className="border-b border-line text-xs text-muted">
              <tr>
                {[MSG.colCode, MSG.colTenant, MSG.colWorkplace, MSG.colTitle, MSG.colStatus, MSG.colLane, MSG.colDup, MSG.colHours, MSG.colSubmitted].map((m) => (
                  <th key={m.id} scope="col" className={TH}>{t(m)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr key={row.intake_id} className="border-b border-line last:border-b-0">
                  <td className={TD}>
                    <Link to={`/work-intake/manage/${encodeURIComponent(row.intake_id)}`} className="font-semibold text-accent hover:underline">
                      {row.code ?? t(MSG.noCode)}
                    </Link>
                  </td>
                  <td className={`${TD} text-ink`} data-i18n="user-content">{row.tenant_name ?? row.tenant_id}</td>
                  <td className={`${TD} text-ink`} data-i18n="user-content">{rowWorkplaceLabel(row)}</td>
                  <td className={`${TD} text-ink`} data-i18n="user-content">{row.title}</td>
                  <td className={TD}><IntakeStatusBadge status={row.status} /></td>
                  <td className={`${TD} text-ink`}>{laneLabel(row.lane)}</td>
                  <td className={`${TD} text-ink`}>{dupLabel(row.duplicate_status === "unavailable" ? "unavailable" : row.duplicate_level)}</td>
                  <td className={`${TD} text-ink`}>{fmtNumber(row.hours_per_month, { maximumFractionDigits: 1 })}</td>
                  <td className={`${TD} text-muted`}>{fmtDateTime(row.submitted_at)}</td>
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
