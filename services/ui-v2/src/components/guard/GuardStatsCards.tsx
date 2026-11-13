/**
 * "An toàn nội dung" — thẻ thống kê quyết định guard (spec llm-guardrails R-10).
 *
 * Đếm theo `direction × category × action` trong N ngày: tổng, chặn đầu vào, chặn
 * đầu ra, chuyển hỗ trợ (tự hại), + bảng tách theo nhóm. Chỉ hiển thị; backend là
 * nguồn số liệu (`GET /guard/stats`).
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { actionLabel, categoryLabel, directionLabel, guardApi } from "@/lib/guardApi";
import { defineMessages, t } from "@/lib/i18n";
import type { GuardStatBucket } from "@/lib/guardTypes";
import { Badge, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";

const MSG = defineMessages({
  heading: { id: "admin.guard.stats.heading", defaultMessage: "Thống kê {days} ngày", description: "Tiêu đề khối thống kê; {days} = số ngày" },
  range: { id: "admin.guard.stats.range", defaultMessage: "Khoảng thời gian", description: "Nhãn ô chọn khoảng thời gian" },
  rangeAria: { id: "admin.guard.stats.range-aria", defaultMessage: "Khoảng thời gian thống kê", description: "aria-label ô chọn khoảng thời gian" },
  days: { id: "admin.guard.stats.days-option", defaultMessage: "{days} ngày", description: "Lựa chọn số ngày" },
  loading: { id: "admin.guard.stats.loading", defaultMessage: "Đang tải thống kê…", description: "Spinner tải thống kê" },
  loadError: { id: "admin.guard.stats.load-error", defaultMessage: "Không tải được thống kê — có thể bạn thiếu quyền guard.admin.", description: "Lỗi tải thống kê" },
  total: { id: "admin.guard.stats.total", defaultMessage: "Tổng quyết định", description: "Thẻ: tổng số quyết định" },
  blockedIn: { id: "admin.guard.stats.blocked-input", defaultMessage: "Chặn đầu vào", description: "Thẻ: số câu vào bị chặn" },
  blockedOut: { id: "admin.guard.stats.blocked-output", defaultMessage: "Chặn đầu ra", description: "Thẻ: số câu ra bị chặn" },
  escalated: { id: "admin.guard.stats.escalated", defaultMessage: "Chuyển hỗ trợ", description: "Thẻ: số lượt chuyển hỗ trợ" },
  emptyTitle: { id: "admin.guard.stats.empty-title", defaultMessage: "Chưa có quyết định nào bị ghi nhận", description: "Trạng thái trống" },
  emptyHint: { id: "admin.guard.stats.empty-hint", defaultMessage: "Guard chỉ ghi sự kiện khi một câu bị chặn hoặc chuyển hỗ trợ. Trống nghĩa là chưa có câu nào vi phạm trong khoảng này.", description: "Gợi ý trạng thái trống" },
  caption: { id: "admin.guard.stats.caption", defaultMessage: "Đếm theo nhóm, hướng và hành động", description: "Caption ẩn của bảng" },
  colCategory: { id: "admin.guard.stats.col-category", defaultMessage: "Nhóm", description: "Cột nhóm nội dung" },
  colDirection: { id: "admin.guard.stats.col-direction", defaultMessage: "Hướng", description: "Cột hướng kiểm" },
  colAction: { id: "admin.guard.stats.col-action", defaultMessage: "Hành động", description: "Cột hành động" },
  colCount: { id: "admin.guard.stats.col-count", defaultMessage: "Số lượt", description: "Cột số lượt" },
});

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
          {t(MSG.heading, { days })}
        </h2>
        <label className="flex items-center gap-2 text-sm text-muted">
          {t(MSG.range)}
          <select
            aria-label={t(MSG.rangeAria)}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {DAY_OPTIONS.map((d) => (
              <option key={d} value={d}>{t(MSG.days, { days: d })}</option>
            ))}
          </select>
        </label>
      </div>

      {stats.isLoading && <Spinner label={t(MSG.loading)} />}
      {stats.isError && (
        <ErrorNote message={t(MSG.loadError)} />
      )}

      {!stats.isLoading && !stats.isError && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <StatCard label={t(MSG.total)} value={total} />
            <StatCard label={t(MSG.blockedIn)} value={sumWhere(by, (b) => b.direction === "input" && b.action === "block")} tone="text-status-err" />
            <StatCard label={t(MSG.blockedOut)} value={sumWhere(by, (b) => b.direction === "output" && b.action === "block")} tone="text-status-err" />
            <StatCard label={t(MSG.escalated)} value={sumWhere(by, (b) => b.action === "escalate")} tone="text-status-warn" />
          </div>

          {by.length === 0 ? (
            <EmptyState
              title={t(MSG.emptyTitle)}
              hint={t(MSG.emptyHint)}
            />
          ) : (
            <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
              <table className="w-full min-w-[36rem] text-left text-sm">
                <caption className="sr-only">{t(MSG.caption)}</caption>
                <thead className="bg-card-2 text-xs uppercase text-muted">
                  <tr>
                    <th scope="col" className="px-4 py-3">{t(MSG.colCategory)}</th>
                    <th scope="col" className="px-4 py-3">{t(MSG.colDirection)}</th>
                    <th scope="col" className="px-4 py-3">{t(MSG.colAction)}</th>
                    <th scope="col" className="px-4 py-3 text-right">{t(MSG.colCount)}</th>
                  </tr>
                </thead>
                <tbody>
                  {by.map((b, i) => (
                    <tr key={`${b.direction}-${b.category}-${b.action}-${i}`} className="border-t border-line-soft">
                      <td className="px-4 py-2.5 text-ink">{categoryLabel(b.category)}</td>
                      <td className="px-4 py-2.5 text-muted">{directionLabel(b.direction)}</td>
                      <td className="px-4 py-2.5">
                        <Badge className={b.action === "block" ? "bg-status-err-bg text-status-err" : b.action === "escalate" ? "bg-status-warn-bg text-status-warn" : "bg-status-ok-bg text-status-ok"}>
                          {actionLabel(b.action)}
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
