/**
 * Dashboard nền tảng của tab "Tổng quan" khi admin chọn "Tất cả" phòng ban (spec platform-overview-dashboard R-2, R-3,
 * R-9, R-10, R-11). MỘT lần gọi `GET /insights/platform/summary` (typed client + TanStack Query) cho mọi khối: sáu ô
 * số; cột chồng lượt chạy theo ngày/giờ + vòng kết quả; thời gian theo mốc + theo quy trình; theo phòng ban + đà tăng;
 * top quy trình + giờ cao điểm; thẻ từng phòng (bấm mở dashboard phòng nếu có); cần chú ý. Kỳ dùng chung nút kỳ / khoảng
 * ngày của tab (`win` + `from`/`to` trên URL); tenant nằm trên URL (`tenant`). Không có số quy đổi làm tay, giờ tiết
 * kiệm hay tiền. Đổi tenant giữ số cũ mờ đi tới khi số mới về (không nhấp nháy về trắng).
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ErrorNote, Spinner } from "@/components/ui";
import { cn, fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { rangeLabel } from "@/components/insights/OverviewPanel.messages";
import { useOverviewUrl } from "@/components/insights/overviewUrl";
import { AttentionList } from "@/components/insights/platform/AttentionList";
import { DepartmentCards, DepartmentComparison } from "@/components/insights/platform/DepartmentCharts";
import { GrowthChart } from "@/components/insights/platform/GrowthChart";
import { KpiTiles } from "@/components/insights/platform/KpiTiles";
import { OutcomeDonut } from "@/components/insights/platform/OutcomeDonut";
import { PeakHeatmap } from "@/components/insights/platform/PeakHeatmap";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { RunsChart } from "@/components/insights/platform/RunsChart";
import { TenantFilter } from "@/components/insights/platform/TenantFilter";
import { TimingCharts } from "@/components/insights/platform/TimingCharts";
import { TopWorkflows } from "@/components/insights/platform/TopWorkflows";
import { insightsPlatformApi, platformScope, type PlatformScope } from "@/lib/insightsPlatformApi";
import type { TicketWindow } from "@/lib/insightsTicketsApi";

export function platformSummaryKey(scope: PlatformScope) {
  return ["insights", "platform", "summary", scope.window ?? "", scope.from ?? "", scope.to ?? "", scope.tenant ?? ""] as const;
}

export function PlatformPanel({ win }: { win: TicketWindow }) {
  const { range, tenant, setTenant, setDepartment } = useOverviewUrl();
  const scope = platformScope(win, range, tenant);
  const query = useQuery({
    queryKey: platformSummaryKey(scope),
    queryFn: () => insightsPlatformApi.summary(scope),
    placeholderData: keepPreviousData,
  });

  if (query.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (query.isError || !query.data) {
    // Tenant lạ trên URL ⇒ 422: vẫn cho nút "Tất cả" để thoát (không có danh sách tenant vì chưa có phản hồi).
    return (
      <div className="flex flex-col gap-3">
        {tenant && <TenantFilter tenants={[]} value={tenant} onChange={setTenant} />}
        <ErrorNote message={formatApiError(query.error, t(MSG.loadError))} onRetry={() => { void query.refetch(); }} />
      </div>
    );
  }
  const s = query.data;
  return (
    <div
      data-testid="platform-panel"
      aria-busy={query.isPlaceholderData}
      className={cn("flex flex-col gap-4", query.isPlaceholderData && "opacity-60")}
    >
      <h2 className="sr-only">{t(MSG.heading)}</h2>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted">
          {t(MSG.periodLine, { current: rangeLabel(s.period, s.window === "today"), previous: rangeLabel(s.previous), asOf: fmtDateTime(s.as_of) })}
        </p>
        {(s.tenants.length > 0 || tenant) && <TenantFilter tenants={s.tenants} value={tenant} onChange={setTenant} />}
      </div>
      <KpiTiles summary={s} />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]" data-testid="platform-row-runs">
        <RunsChart rows={s.runs_by_bucket} granularity={s.granularity} />
        <OutcomeDonut outcomes={s.outcomes} />
      </div>
      <TimingCharts summary={s} />
      <div className="grid gap-4 lg:grid-cols-2" data-testid="platform-row-departments">
        <DepartmentComparison departments={s.departments} />
        <GrowthChart growth={s.growth} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2" data-testid="platform-row-top">
        <TopWorkflows summary={s} />
        <PeakHeatmap heatmap={s.heatmap} />
      </div>
      <DepartmentCards departments={s.departments} tenants={s.tenants} onOpen={setDepartment} />
      <AttentionList items={s.attention} />
    </div>
  );
}
