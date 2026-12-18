/**
 * MỘT truy vấn `summary` cho cả nút "Xuất Excel" ở thanh trên và bảng Tổng quan (spec insights-ticket-dashboard
 * R-13, §Design 5): cùng `queryKey` ⇒ cùng một lần gọi, cùng một bản cache. Nút xuất cần nó để đặt tên tệp theo kỳ
 * đúng như backend (`exportFilename`), nên nút bị khoá tới khi `summary` về. `scope === null` (chưa có phòng hợp lệ
 * hoặc phòng chưa khai dashboard) ⇒ không gọi.
 */
import { skipToken, useQuery } from "@tanstack/react-query";
import { insightsTicketsApi, type TicketScope } from "@/lib/insightsTicketsApi";

export function ticketSummaryKey(scope: TicketScope | null) {
  return ["insights", "tickets", "summary", scope?.department ?? "", scope?.window ?? "", scope?.from ?? "", scope?.to ?? ""] as const;
}

export function useTicketSummary(scope: TicketScope | null) {
  return useQuery({
    queryKey: ticketSummaryKey(scope),
    queryFn: scope ? () => insightsTicketsApi.summary(scope) : skipToken,
  });
}
