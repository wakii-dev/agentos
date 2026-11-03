/**
 * MỘT truy vấn tóm tắt cuối lượt (`GET /runs/{id}/summary`) cho mọi thẻ trên trang kết quả
 * (tóm tắt số, bảng "Kết quả"): cùng khoá ⇒ TanStack Query gọi API một lần. `404` = lượt chưa
 * có tóm tắt ⇒ không thử lại.
 */
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { teachRunResultApi } from "@/lib/teachRunResultApi";

export function useRunSummary(runId: string, ready: boolean) {
  return useQuery({
    queryKey: ["run-summary", runId],
    queryFn: () => teachRunResultApi.summary(runId),
    enabled: ready,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
}
