/**
 * "An toàn nội dung" — thẻ thống kê quyết định guard (spec llm-guardrails R-10).
 *
 * Đếm theo `direction × category × action` trong N ngày: tổng, chặn đầu vào, chặn
 * đầu ra, chuyển hỗ trợ (tự hại), + bảng tách theo nhóm. Chỉ hiển thị; backend là
 * nguồn số liệu (`GET /guard/stats`).
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ACTION_LABELS, DIRECTION_LABELS, categoryLabel, guardApi } from "@/lib/guardApi";
import type { GuardStatBucket } from "@/lib/guardTypes";
import { Badge, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";

const DAY_OPTIONS = [7, 30, 90] as const;

function sumWhere(by: GuardStatBucket[], pred: (b: GuardStatBucket) => boolean): number {
  return by.filter(pred).reduce((n, b) => n + (b.count ?? 0), 0);
}

function StatCard({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <Card className="flex flex-col gap-1">
      <span className="text-xs font-medium uppercase tracking-wide text-muted">{label}</span>
      <span className={`text-2xl font-semibold ${tone ?? "text-ink"}`}>{value}</span>
    </Card>
  );
}

export function GuardStatsCards() {
  const [days, setDays] = useState<number>(7);
  const stats = useQuery({
    queryKey: ["guard", "stats", days],
    queryFn: () => guardApi.getStats(days),
  });

  const by = stats.data?.by ?? [];
  const total = stats.data?.total ?? 0;

  return (
    <section className="flex flex-col gap-4" aria-labelledby="guard-stats-heading">
      <div className="flex items-center justify-between gap-3">
        <h2 id="guard-stats-heading" className="text-base font-semibold text-ink">
          Thống kê {days} ngày
        </h2>
        <label className="flex items-center gap-2 text-sm text-muted">
          Khoảng thời gian
          <select
            aria-label="Khoảng thời gian thống kê"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {DAY_OPTIONS.map((d) => (
              <option key={d} value={d}>{d} ngày</option>
            ))}
          </select>
        </label>
      </div>

      {stats.isLoading && <Spinner label="Đang tải thống kê…" />}
      {stats.isError && (
        <ErrorNote message="Không tải được thống kê — có thể bạn thiếu quyền guard.admin." />
      )}

      {!stats.isLoading && !stats.isError && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <StatCard label="Tổng quyết định" value={total} />
            <StatCard label="Chặn đầu vào" value={sumWhere(by, (b) => b.direction === "input" && b.action === "block")} tone="text-status-err" />
            <StatCard label="Chặn đầu ra" value={sumWhere(by, (b) => b.direction === "output" && b.action === "block")} tone="text-status-err" />
            <StatCard label="Chuyển hỗ trợ" value={sumWhere(by, (b) => b.action === "escalate")} tone="text-status-warn" />
          </div>

          {by.length === 0 ? (
            <EmptyState
              title="Chưa có quyết định nào bị ghi nhận"
              hint="Guard chỉ ghi sự kiện khi một câu bị chặn hoặc chuyển hỗ trợ. Trống nghĩa là chưa có câu nào vi phạm trong khoảng này."
            />
          ) : (
            <div className="overflow-x-auto rounded-2xl border border-line">
              <table className="w-full min-w-[36rem] text-left text-sm">
                <caption className="sr-only">Đếm theo nhóm, hướng và hành động</caption>
                <thead className="bg-card-2 text-xs uppercase text-muted">
                  <tr>
                    <th scope="col" className="px-4 py-3">Nhóm</th>
                    <th scope="col" className="px-4 py-3">Hướng</th>
                    <th scope="col" className="px-4 py-3">Hành động</th>
                    <th scope="col" className="px-4 py-3 text-right">Số lượt</th>
                  </tr>
                </thead>
                <tbody>
                  {by.map((b, i) => (
                    <tr key={`${b.direction}-${b.category}-${b.action}-${i}`} className="border-t border-line-soft">
                      <td className="px-4 py-2.5 text-ink">{categoryLabel(b.category)}</td>
                      <td className="px-4 py-2.5 text-muted">{DIRECTION_LABELS[b.direction] ?? b.direction}</td>
                      <td className="px-4 py-2.5">
                        <Badge className={b.action === "block" ? "bg-status-err-bg text-status-err" : b.action === "escalate" ? "bg-status-warn-bg text-status-warn" : "bg-status-ok-bg text-status-ok"}>
                          {ACTION_LABELS[b.action] ?? b.action}
                        </Badge>
                      </td>
                      <td className="px-4 py-2.5 text-right font-semibold text-ink">{b.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
