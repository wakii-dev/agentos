/**
 * Tóm tắt cuối lượt (R-14): số TẤT ĐỊNH do code tính (khớp / lệch / chỉ một bên …, tác
 * động từng quy tắc) + câu kể chỉ khi đã kiểm (`narrative_status = verified`); câu kể bị
 * giữ (`held`) thì chỉ hiện bảng số. `404` = lượt chưa có tóm tắt ⇒ không hiện gì.
 *
 * Tóm tắt RỖNG (quy trình không đếm dòng — spec mcp-aegis-jira-confluence R-13) ⇒ thẻ hiện
 * `emptyNote` (câu trạng thái do trang ca làm soạn) thay vì một khung trống; không có
 * `emptyNote` thì không hiện thẻ.
 */
import { useQuery } from "@tanstack/react-query";
import { Card } from "@/components/ui";
import { ApiError } from "@/lib/http";
// Một client + MỘT renderer cho `run_result` (dùng chung với thẻ chat, review UI-11).
import { summaryHasContent, teachRunResultApi } from "@/lib/teachRunResultApi";
import { RunSummaryNumbers } from "@/components/runs/RunSummaryNumbers";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.runs.summary.title", defaultMessage: "Tóm tắt kết quả", description: "Tiêu đề thẻ tóm tắt cuối ca làm" },
});

export function RunSummaryCard({ runId, ready, emptyNote }: { runId: string; ready: boolean; emptyNote?: string }) {
  const q = useQuery({
    queryKey: ["run-summary", runId],
    queryFn: () => teachRunResultApi.summary(runId),
    enabled: ready,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  if (!q.data) return null;
  const hasContent = summaryHasContent(q.data);
  if (!hasContent && !emptyNote) return null;
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">{t(MSG.title)}</h2>
      {hasContent ? <RunSummaryNumbers summary={q.data} /> : <p className="text-sm leading-6 text-ink">{emptyNote}</p>}
    </Card>
  );
}
