/**
 * Tóm tắt cuối lượt (R-14): số TẤT ĐỊNH do code tính (khớp / lệch / chỉ một bên …, tác
 * động từng quy tắc) + câu kể chỉ khi đã kiểm (`narrative_status = verified`); câu kể bị
 * giữ (`held`) thì chỉ hiện bảng số. `404` = lượt chưa có tóm tắt ⇒ không hiện gì.
 */
import { useQuery } from "@tanstack/react-query";
import { Card } from "@/components/ui";
import { ApiError } from "@/lib/http";
// Một client + một bảng nhãn + một luật câu kể cho `run_result` (dùng chung với thẻ chat).
import { countLabel, teachRunResultApi, verifiedNarrative } from "@/lib/teachRunResultApi";

export function RunSummaryCard({ runId, ready }: { runId: string; ready: boolean }) {
  const q = useQuery({
    queryKey: ["run-summary", runId],
    queryFn: () => teachRunResultApi.summary(runId),
    enabled: ready,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  if (!q.data) return null;
  const s = q.data;
  const counts = Object.entries(s.numbers.counts);
  const narrative = verifiedNarrative(s);
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">Tóm tắt kết quả</h2>
      {narrative && <p className="mb-3 text-sm text-ink">{narrative}</p>}
      {s.narrative_status === "held" && (
        <p className="mb-3 text-xs text-muted">Câu tóm tắt tự viết chưa khớp số liệu nên được giữ lại — chỉ hiện bảng số.</p>
      )}
      {counts.length > 0 && (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {counts.map(([key, value]) => (
            <div key={key} className="rounded-xl bg-card-2 px-3 py-2">
              <dt className="text-xs text-muted">{countLabel(key)}</dt>
              <dd className="text-lg font-semibold text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {(s.numbers.rules ?? []).length > 0 && (
        <ul className="mt-3 flex flex-col gap-1 text-sm">
          {(s.numbers.rules ?? []).map((r) => (
            <li key={r.rule_id} className="flex justify-between gap-2">
              <span className="text-ink">{r.label}</span>
              <span className="text-xs text-muted">{r.rows_before} → {r.rows_after} dòng</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
