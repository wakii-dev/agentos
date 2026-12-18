/**
 * Phần đầu của dashboard nền tảng, nằm TRONG khối sticky của trang Insights (spec platform-overview-dashboard R-2,
 * R-9): dòng "Kỳ này…" + bộ lọc pháp nhân. Dùng chung số liệu với `PlatformPanel` qua `usePlatformSummary` (cùng
 * `platformSummaryKey` ⇒ không gọi API thêm).
 *
 * Bảo mật phía hiển thị: bộ lọc chỉ hiện khi phản hồi có HƠN MỘT tenant (backend chỉ trả tenant của chính người xem
 * cho người thuộc một tenant, nên họ không thấy lựa chọn nào để đổi). Tenant lạ trên URL ⇒ 422: vẫn có nút "Tất cả"
 * để thoát (chưa có phản hồi nên chưa có danh sách tenant).
 */
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { rangeLabel } from "@/components/insights/OverviewPanel.messages";
import { useOverviewUrl } from "@/components/insights/overviewUrl";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { PlatformExportButton } from "@/components/insights/platform/PlatformExportButton";
import { TenantFilter } from "@/components/insights/platform/TenantFilter";
import { usePlatformSummary } from "@/components/insights/platform/usePlatformSummary";
import type { TicketWindow } from "@/lib/insightsTicketsApi";

export function PlatformHeader({ win }: { win: TicketWindow }) {
  const { tenant, setTenant } = useOverviewUrl();
  const query = usePlatformSummary(win);
  const s = query.data;
  if (!s) {
    if (!query.isError || !tenant) return null;
    return (
      <div data-testid="platform-header" className="flex flex-wrap items-center gap-2">
        <TenantFilter tenants={[]} value={tenant} onChange={setTenant} />
      </div>
    );
  }
  return (
    <div data-testid="platform-header" className="flex flex-wrap items-center justify-between gap-2">
      <p className="text-xs text-muted">
        {t(MSG.periodLine, { current: rangeLabel(s.period, s.window === "today"), previous: rangeLabel(s.previous), asOf: fmtDateTime(s.as_of) })}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {s.tenants.length > 1 && <TenantFilter tenants={s.tenants} value={tenant} onChange={setTenant} />}
        <PlatformExportButton win={win} />
      </div>
    </div>
  );
}
