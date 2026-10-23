/**
 * Tóm tắt cuối lượt (R-14): số TẤT ĐỊNH do code tính (khớp / lệch / chỉ một bên …, tác
 * động từng quy tắc) + câu kể chỉ khi đã kiểm (`narrative_status = verified`); câu kể bị
 * giữ (`held`) thì chỉ hiện bảng số. `404` = lượt chưa có tóm tắt ⇒ không hiện gì.
 */
import { useQuery } from "@tanstack/react-query";
import { Card } from "@/components/ui";
import { ApiError } from "@/lib/http";
// Một client + MỘT renderer cho `run_result` (dùng chung với thẻ chat, review UI-11).
import { teachRunResultApi } from "@/lib/teachRunResultApi";
import { RunSummaryNumbers } from "@/components/runs/RunSummaryNumbers";

export function RunSummaryCard({ runId, ready }: { runId: string; ready: boolean }) {
  const q = useQuery({
    queryKey: ["run-summary", runId],
    queryFn: () => teachRunResultApi.summary(runId),
    enabled: ready,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  if (!q.data) return null;
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">Tóm tắt kết quả</h2>
      <RunSummaryNumbers summary={q.data} />
    </Card>
  );
}
