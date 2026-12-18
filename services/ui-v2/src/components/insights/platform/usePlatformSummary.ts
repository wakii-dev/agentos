/**
 * MỘT chỗ gọi `GET /insights/platform/summary` cho cả phần thân (`PlatformPanel`) lẫn phần đầu dính (`PlatformHeader`
 * nằm trong khối sticky của trang Insights): cùng `platformSummaryKey` nên TanStack Query gộp thành một lần gọi.
 * Đổi tenant giữ số cũ tới khi số mới về (`keepPreviousData`).
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useOverviewUrl } from "@/components/insights/overviewUrl";
import { insightsPlatformApi, platformScope, type PlatformScope } from "@/lib/insightsPlatformApi";
import type { TicketWindow } from "@/lib/insightsTicketsApi";

export function platformSummaryKey(scope: PlatformScope) {
  return ["insights", "platform", "summary", scope.window ?? "", scope.from ?? "", scope.to ?? "", scope.tenant ?? ""] as const;
}

export function usePlatformSummary(win: TicketWindow) {
  const { range, tenant } = useOverviewUrl();
  const scope = platformScope(win, range, tenant);
  return useQuery({
    queryKey: platformSummaryKey(scope),
    queryFn: () => insightsPlatformApi.summary(scope),
    placeholderData: keepPreviousData,
    // Header, nút xuất và panel mount lệch nhau: không gọi lại khi observer sau mount (một lần gọi cho cả trang).
    refetchOnMount: false,
  });
}
