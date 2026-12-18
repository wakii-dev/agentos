/**
 * Tab "Tổng quan" theo ticket của màn "Giá trị & điểm nghẽn" (spec insights-ticket-dashboard R-1…R-12).
 *
 * MỘT lần gọi `GET /insights/tickets/summary` (dùng chung với nút xuất ở thanh trên qua `useTicketSummary`) cho các khối:
 * Trạng thái ticket; Ticket theo Monitor; Ticket theo dự án và loại yêu cầu + Phiếu được tự duyệt (cạnh nhau, bằng đáy);
 * Nhắc ticket im lặng (hàng riêng rộng hết trang); Trạng thái Jira + Thời gian xử lý tự động (hàng cuối, cạnh nhau).
 * Kỳ là một nút có sẵn HOẶC một khoảng ngày (`from`/`to` trên URL), tính theo ngày tạo ticket trên Jira. Mỗi số là một
 * nút: rê / focus hiện tooltip, bấm mở ngăn nguồn với
 * đúng danh sách tạo ra số đó (`items` cùng hàm backend với `summary`). FE không tính lại số nào. Phòng, kỳ và ngăn
 * đang mở nằm trên URL (`overviewUrl.ts`). Khối `null` = phòng chưa khai vai đó ⇒ "Chưa cấu hình" trong thẻ.
 *
 * Admin có thêm lựa chọn "Tất cả" (`department=all`, spec platform-overview-dashboard R-9): thay cho dashboard ticket
 * bằng `PlatformPanel` (số liệu nền tảng, MỘT lần gọi `GET /insights/platform/summary`); chọn một phòng ⇒ dashboard
 * ticket ở trên, không đổi. Dòng "Kỳ này…" + bộ lọc pháp nhân + nút "Xuất Excel" (`GET /insights/platform/export`,
 * #3399) của dashboard nền tảng nằm trong khối sticky của trang (`OverviewSubheader` → `PlatformHeader`), không nằm
 * trong `PlatformPanel`.
 */
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { TimingCard } from "@/components/insights/TimingCard";
import { AutoApprovalCard } from "@/components/insights/AutoApprovalCard";
import { DepartmentPicker, pickerValue, useDepartment } from "@/components/insights/DepartmentPicker";
import { ExportButton } from "@/components/insights/ExportButton";
import { JiraStatusCard } from "@/components/insights/JiraStatusCard";
import { MonitorTable } from "@/components/insights/MonitorTable";
import { MSG as SHARED, rangeLabel } from "@/components/insights/OverviewPanel.messages";
import { PlatformHeader } from "@/components/insights/platform/PlatformHeader";
import { PlatformPanel } from "@/components/insights/platform/PlatformPanel";
import { ProjectsAndTypes } from "@/components/insights/ProjectsAndTypes";
import { ReminderChart } from "@/components/insights/ReminderChart";
import { SourceDrawer } from "@/components/insights/SourceDrawer";
import { TicketStatusBar } from "@/components/insights/TicketStatusBar";
import { useOverviewUrl } from "@/components/insights/overviewUrl";
import { useTicketSummary } from "@/components/insights/useTicketSummary";
import { ticketScope, type TicketScope, type TicketWindow } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  loadingDepartments: { id: "misc.insights.tickets.department.loading", defaultMessage: "Đang tải danh sách phòng…", description: "Spinner khi tải phòng ban" },
  noDepartment: { id: "misc.insights.tickets.department.none", defaultMessage: "Bạn chưa xem được dashboard của phòng nào", description: "Người xem không lead phòng nào có dashboard" },
  noDepartmentHint: { id: "misc.insights.tickets.department.none-hint", defaultMessage: "Tab này dành cho trưởng phòng và quản trị nền tảng.", description: "Giải thích khi không có phòng nào" },
  unknownDepartment: { id: "misc.insights.tickets.department.unknown", defaultMessage: "Bạn không xem được dashboard của phòng {id}.", description: "Mã phòng trên URL không thuộc các phòng người xem được xem" },
  notConfigured: { id: "misc.insights.tickets.department.not-configured", defaultMessage: "Phòng này chưa có dashboard", description: "Phòng ban chưa khai khối insights" },
  notConfiguredHint: { id: "misc.insights.tickets.department.not-configured-hint", defaultMessage: "Gói phòng ban chưa khai cách tính số cho tab Tổng quan.", description: "Giải thích phòng chưa có dashboard" },
  periodLine: { id: "misc.insights.tickets.period-line", defaultMessage: "Ticket tính theo ngày tạo trên Jira · Kỳ này: {current} · so với kỳ trước: {previous} · số lúc {asOf}", description: "Dòng mô tả kỳ của tab Tổng quan; ticket thuộc kỳ theo ngày tạo trên Jira (nhắc và phiếu duyệt giữ mốc riêng)" },
  loadError: { id: "misc.insights.tickets.load-error", defaultMessage: "Không tải được tổng quan — vui lòng thử lại.", description: "Lỗi tải summary" },
});

/** Phòng đang xem + phạm vi gọi API (kỳ có sẵn hoặc khoảng ngày trên URL); `scope === null` khi chưa có phòng hợp lệ. */
function useScope(win: TicketWindow) {
  const url = useOverviewUrl();
  const dep = useDepartment(url.department);
  const scope: TicketScope | null = dep.selected ? ticketScope(dep.selected.id, win, url.range) : null;
  return { url, dep, scope };
}

/** Phần cạnh bộ chọn kỳ: ô chọn phòng + "Xuất Excel" toàn màn (R-7, R-12). Dùng chung `summary` với bảng bên dưới.
 * Chọn "Tất cả" (admin, spec platform-overview-dashboard R-1) ⇒ không có nút xuất ticket ở đây (tệp Excel đó là của
 * ticket MỘT phòng); nút xuất của dashboard nền tảng nằm ở `OverviewSubheader` → `PlatformHeader` (#3399). */
export function OverviewToolbar({ win }: { win: TicketWindow }) {
  const { url, dep, scope } = useScope(win);
  const exportable = !dep.isAll && scope && dep.selected?.configured ? scope : null;
  const summary = useTicketSummary(exportable);
  return (
    <>
      <DepartmentPicker canPick={dep.canPick} canAll={dep.canAll} items={dep.items} value={pickerValue(dep)} onChange={url.setDepartment} />
      {exportable && <ExportButton scope={exportable} summary={summary.data} testId="overview-export" />}
    </>
  );
}

/** Phần dưới bộ chọn kỳ + dãy tab (khối sticky của trang): với "Tất cả" (admin) là dòng "Kỳ này…" + bộ lọc pháp nhân +
 * nút "Xuất Excel" của dashboard nền tảng; dashboard ticket giữ dòng kỳ của nó trong thân nên ở đây không có gì. Cùng `platformSummaryKey`
 * (qua `usePlatformSummary`) với `PlatformPanel` ⇒ không gọi API thêm. */
export function OverviewSubheader({ win }: { win: TicketWindow }) {
  const { dep } = useScope(win);
  return dep.isAll ? <PlatformHeader win={win} /> : null;
}

function Dashboard({ scope }: { scope: TicketScope }) {
  const { drawer, openDrawer, closeDrawer } = useOverviewUrl();
  const summary = useTicketSummary(scope);
  if (summary.isLoading) return <Spinner label={t(SHARED.loading)} />;
  if (summary.isError || !summary.data) {
    return <ErrorNote message={formatApiError(summary.error, t(MSG.loadError))} onRetry={() => { void summary.refetch(); }} />;
  }
  const s = summary.data;
  const labels = { current: rangeLabel(s.period, s.window === "today"), previous: rangeLabel(s.previous) };
  return (
    <div data-testid="overview-panel" className="flex flex-col gap-4">
      <h2 className="sr-only">{t(SHARED.heading)}</h2>
      <p className="text-xs text-muted">
        {t(MSG.periodLine, { current: labels.current, previous: labels.previous, asOf: fmtDateTime(s.as_of) })}
      </p>
      <TicketStatusBar block={s.status} onOpen={openDrawer} />
      <MonitorTable monitors={s.monitors} onOpen={openDrawer} />
      {/* Hàng 2 (§Design 5b): dự án + loại yêu cầu bên trái, phiếu tự duyệt ở cột phải 20rem. Lưới KHÔNG `items-start`
          để hai thẻ giãn bằng đáy nhau; hẹp hơn `lg` thì xếp một cột. Nhắc ticket có hàng riêng rộng hết trang. */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]" data-testid="overview-row">
        <ProjectsAndTypes projects={s.projects} types={s.request_types} labels={labels} onOpen={openDrawer} />
        <AutoApprovalCard block={s.approvals} labels={labels} onOpen={openDrawer} />
      </div>
      <ReminderChart block={s.reminders} today={s.period.to} onOpen={openDrawer} />
      {/* Hàng cuối (đợt 3): trạng thái Jira và thời gian xử lý tự động, hai thẻ bằng đáy; dưới `lg` một cột. */}
      <div className="grid gap-4 lg:grid-cols-2" data-testid="overview-row-extra">
        <JiraStatusCard block={s.jira_status} onOpen={openDrawer} />
        <TimingCard block={s.timing} onOpen={openDrawer} />
      </div>
      {drawer && <SourceDrawer target={drawer} scope={scope} summary={s} onClose={closeDrawer} onChange={openDrawer} />}
    </div>
  );
}

export function OverviewPanel({ win }: { win: TicketWindow }) {
  const { dep, scope } = useScope(win);
  if (dep.query.isLoading) return <Spinner label={t(MSG.loadingDepartments)} />;
  if (dep.query.isError) {
    return <ErrorNote message={formatApiError(dep.query.error, t(MSG.loadError))} onRetry={() => { void dep.query.refetch(); }} />;
  }
  if (dep.isAll) return <PlatformPanel win={win} />;
  if (dep.unknown) return <ErrorNote message={t(MSG.unknownDepartment, { id: dep.unknown })} />;
  if (!dep.selected || !scope) return <EmptyState title={t(MSG.noDepartment)} hint={t(MSG.noDepartmentHint)} />;
  if (!dep.selected.configured) return <EmptyState title={t(MSG.notConfigured)} hint={t(MSG.notConfiguredHint)} />;
  return <Dashboard scope={scope} />;
}
