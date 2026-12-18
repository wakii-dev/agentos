/**
 * Dashboard nền tảng của tab "Tổng quan" khi admin chọn "Tất cả" phòng ban (spec platform-overview-dashboard R-2, R-3,
 * R-9, R-10, R-11). MỘT lần gọi `GET /insights/platform/summary` (typed client + TanStack Query, `usePlatformSummary`)
 * cho mọi khối: sáu ô số; cột chồng lượt chạy + vòng kết quả; thời gian theo mốc + đà tăng; theo phòng ban + giờ cao
 * điểm; top quy trình chạy tự động + top quy trình kích hoạt; thẻ từng phòng (bấm mở dashboard phòng nếu có); cần
 * chú ý. Mỗi hàng lưới lấp đầy chiều ngang và các ô trong hàng cao bằng nhau (`items-stretch`, thẻ `h-full`). Kỳ dùng
 * chung nút kỳ / khoảng ngày của tab (`win` + `from`/`to` trên URL); tenant nằm trên URL (`tenant`). Dòng "Kỳ này…"
 * và bộ lọc pháp nhân KHÔNG nằm ở đây mà ở `PlatformHeader` (khối sticky của trang). Không có số quy đổi làm tay, giờ
 * tiết kiệm hay tiền. Đổi tenant giữ số cũ mờ đi tới khi số mới về (không nhấp nháy về trắng).
 */
import { ErrorNote, Spinner } from "@/components/ui";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { useOverviewUrl } from "@/components/insights/overviewUrl";
import { AttentionList } from "@/components/insights/platform/AttentionList";
import { DepartmentCards, DepartmentComparison } from "@/components/insights/platform/DepartmentCharts";
import { GrowthChart } from "@/components/insights/platform/GrowthChart";
import { KpiTiles } from "@/components/insights/platform/KpiTiles";
import { OutcomeDonut } from "@/components/insights/platform/OutcomeDonut";
import { PeakHeatmap } from "@/components/insights/platform/PeakHeatmap";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { RunsChart } from "@/components/insights/platform/RunsChart";
import { TimingCharts } from "@/components/insights/platform/TimingCharts";
import { TopWorkflows } from "@/components/insights/platform/TopWorkflows";
import { usePlatformSummary } from "@/components/insights/platform/usePlatformSummary";
import type { TicketWindow } from "@/lib/insightsTicketsApi";

const ROW = "grid items-stretch gap-4 lg:grid-cols-2";

export function PlatformPanel({ win }: { win: TicketWindow }) {
  const { setDepartment } = useOverviewUrl();
  const query = usePlatformSummary(win);

  if (query.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (query.isError || !query.data) {
    return <ErrorNote message={formatApiError(query.error, t(MSG.loadError))} onRetry={() => { void query.refetch(); }} />;
  }
  const s = query.data;
  return (
    <div
      data-testid="platform-panel"
      aria-busy={query.isPlaceholderData}
      className={cn("flex flex-col gap-4", query.isPlaceholderData && "opacity-60")}
    >
      <h2 className="sr-only">{t(MSG.heading)}</h2>
      <KpiTiles summary={s} />
      <div className="grid items-stretch gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]" data-testid="platform-row-runs">
        <RunsChart rows={s.runs_by_bucket} granularity={s.granularity} />
        <OutcomeDonut outcomes={s.outcomes} />
      </div>
      <div className={ROW} data-testid="platform-row-trends">
        <TimingCharts summary={s} />
        <GrowthChart growth={s.growth} />
      </div>
      <div className={ROW} data-testid="platform-row-departments">
        <DepartmentComparison departments={s.departments} />
        <PeakHeatmap heatmap={s.heatmap} />
      </div>
      <TopWorkflows summary={s} />
      <DepartmentCards departments={s.departments} tenants={s.tenants} onOpen={setDepartment} />
      <AttentionList items={s.attention} />
    </div>
  );
}
