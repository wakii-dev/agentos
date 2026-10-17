/**
 * Tab "Giá trị" của màn `/insights` (parity v2 `/value`).
 *
 * Bốn số đo tổng + đường xu hướng + bảng tách theo quy trình/nghiệp vụ + mục "Số này
 * tính thế nào?" (định nghĩa do backend trả) + form giả định ROI (quyền `metrics.write`).
 *
 * `assumptions.configured === false` ⇒ mọi số TIỀN là N/A: nói rõ bằng băng cảnh báo
 * thay vì hiện 0 (0 USD và "chưa khai giả định" là hai chuyện khác nhau).
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { Card, ErrorNote, Spinner } from "@/components/ui";
import { useCapability } from "@/lib/useCapability";
import { cn } from "@/lib/format";
import { Sparkline } from "@/components/insights/Sparkline";
import { MetricCard, byUnit, pct, secs, usd } from "@/components/insights/format";
import { ValueAssumptionsForm } from "@/components/insights/ValueAssumptionsForm";
import {
  BASELINE_TIER_LABELS, GROUP_BY_LABELS, TREND_BUCKETS, TREND_METRICS, insightsApi,
  insightsErrorMessage, metricLabel, type ValueBreakdownGroup,
} from "@/lib/insightsApi";

const SELECT_CLS =
  "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

function trendFormatter(metric: string): (v: number) => string {
  if (metric.endsWith("_rate")) return pct;
  if (metric.includes("seconds")) return secs;
  if (metric.endsWith("_usd")) return usd;
  return (v: number) => String(v);
}

export function ValuePanel({ from, to }: { from: string; to: string }) {
  const [metric, setMetric] = useState<string>(TREND_METRICS[0]);
  const [bucket, setBucket] = useState<string>(TREND_BUCKETS[0]);
  const [groupBy, setGroupBy] = useState<"workflow_id" | "domain">("workflow_id");
  const [showHow, setShowHow] = useState(false);
  const queryClient = useQueryClient();
  const canWrite = useCapability("metrics.write");

  const summary = useQuery({
    queryKey: ["insights", "value", "summary", from, to],
    queryFn: () => insightsApi.valueSummary({ from, to }),
  });
  const trend = useQuery({
    queryKey: ["insights", "value", "trend", from, to, metric, bucket],
    queryFn: () => insightsApi.valueTrend({ from, to, metric, bucket }),
  });
  const breakdown = useQuery({
    queryKey: ["insights", "value", "breakdown", from, to, groupBy],
    queryFn: () => insightsApi.valueBreakdown({ from, to, group_by: groupBy }),
  });
  const definitions = useQuery({
    queryKey: ["insights", "value", "definitions"],
    queryFn: () => insightsApi.valueDefinitions(),
    enabled: showHow,
  });

  const s = summary.data;
  const configured = s?.assumptions?.configured ?? false;

  return (
    <section className="flex flex-col gap-5" aria-labelledby="value-heading">
      <h2 id="value-heading" className="sr-only">Giá trị và ROI</h2>

      {summary.isLoading && <Spinner label="Đang tải số liệu giá trị…" />}
      {summary.isError && <ErrorNote message={insightsErrorMessage(summary.error, "metrics.read")} />}

      {s && !configured && (
        <div className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="status">
          Chưa khai giả định quy đổi tiền nên các số tiền hiển thị là “—”. Mở “Số này tính thế nào?” bên dưới để khai.
        </div>
      )}
      {s?.warnings?.map((w) => (
        <div key={w} className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">{w}</div>
      ))}

      {s && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard
            label="Tỷ lệ tự động"
            value={pct(s.automation.rate)}
            hint={`${s.automation.auto_steps}/${s.automation.decision_steps} bước`}
          />
          <MetricCard
            label="Thời gian một ca (p50)"
            value={secs(s.cycle_time.p50_seconds)}
            hint={
              s.cycle_time.reduction != null
                ? `Nhanh hơn ${pct(s.cycle_time.reduction)} so với ${BASELINE_TIER_LABELS[s.cycle_time.baseline_tier] ?? s.cycle_time.baseline_tier}`
                : BASELINE_TIER_LABELS[s.cycle_time.baseline_tier] ?? s.cycle_time.baseline_tier
            }
          />
          <MetricCard
            label="Tỷ lệ phải xin duyệt"
            value={pct(s.escalation.rate)}
            hint={`${s.escalation.approvals_raised}/${s.escalation.decision_steps} bước · còn chờ ${s.escalation.pending}`}
            tone="text-status-warn"
          />
          <MetricCard
            label="Giá trị ròng (ước tính)"
            value={usd(s.cost_value.net_value_usd)}
            hint={configured ? `Chi phí ${usd(s.cost_value.cost_usd)}` : "Chưa khai giả định"}
          />
        </div>
      )}

      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-ink">Xu hướng</h3>
          <div className="flex items-center gap-2">
            <select aria-label="Chọn số đo cho đường xu hướng" className={SELECT_CLS} value={metric} onChange={(e) => setMetric(e.target.value)}>
              {TREND_METRICS.map((m) => (
                <option key={m} value={m}>{metricLabel(m)}</option>
              ))}
            </select>
            <select aria-label="Chọn mức gộp thời gian" className={SELECT_CLS} value={bucket} onChange={(e) => setBucket(e.target.value)}>
              {TREND_BUCKETS.map((b) => (
                <option key={b} value={b}>{b === "day" ? "Theo ngày" : b === "week" ? "Theo tuần" : "Theo tháng"}</option>
              ))}
            </select>
          </div>
        </div>
        {trend.isLoading && <Spinner label="Đang tải xu hướng…" />}
        {trend.isError && <ErrorNote message={insightsErrorMessage(trend.error, "metrics.read")} />}
        {trend.data && (
          <Sparkline
            label={metricLabel(metric)}
            format={trendFormatter(metric)}
            points={trend.data.series.map((p) => ({ label: p.bucket, value: p.value }))}
          />
        )}
      </Card>

      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-ink">Tách theo</h3>
          <div className="flex items-center gap-1">
            {(["workflow_id", "domain"] as const).map((g) => (
              <button
                key={g}
                type="button"
                onClick={() => setGroupBy(g)}
                aria-pressed={groupBy === g}
                className={cn(
                  "rounded-lg px-3 py-1.5 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                  groupBy === g ? "bg-accent/10 text-accent" : "text-muted hover:text-ink",
                )}
              >
                {GROUP_BY_LABELS[g]}
              </button>
            ))}
          </div>
        </div>
        {breakdown.isLoading && <Spinner label="Đang tải bảng tách…" />}
        {breakdown.isError && <ErrorNote message={insightsErrorMessage(breakdown.error, "metrics.read")} />}
        {breakdown.data && (breakdown.data.groups?.length ?? 0) === 0 && (
          <p className="text-sm text-muted">Không có quy trình nào chạy trong khoảng này.</p>
        )}
        {(breakdown.data?.groups?.length ?? 0) > 0 && (
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full min-w-[40rem] text-left text-sm">
              <caption className="sr-only">Số đo giá trị theo {GROUP_BY_LABELS[groupBy]}</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3">{groupBy === "domain" ? "Nghiệp vụ" : "Quy trình"}</th>
                  <th scope="col" className="px-4 py-3">Tự động</th>
                  <th scope="col" className="px-4 py-3">Xin duyệt</th>
                  <th scope="col" className="px-4 py-3">Thời gian p50</th>
                  <th scope="col" className="px-4 py-3 text-right">Chi phí</th>
                  <th scope="col" className="px-4 py-3 text-right">Giá trị ròng</th>
                </tr>
              </thead>
              <tbody>
                {(breakdown.data?.groups ?? []).map((g: ValueBreakdownGroup) => (
                  <tr key={g.group} className="border-t border-line-soft">
                    <td className="px-4 py-2.5 text-ink">{g.group}</td>
                    <td className="px-4 py-2.5 text-muted">{pct(g.automation_rate)}</td>
                    <td className="px-4 py-2.5 text-muted">{pct(g.escalation_rate)}</td>
                    <td className="px-4 py-2.5 text-muted">{secs(g.cycle_time_p50_seconds)}</td>
                    <td className="px-4 py-2.5 text-right text-muted">{usd(g.cost_usd)}</td>
                    <td className="px-4 py-2.5 text-right font-semibold text-ink">{usd(g.net_value_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <button
          type="button"
          onClick={() => setShowHow((v) => !v)}
          aria-expanded={showHow}
          className="flex items-center gap-2 text-sm font-semibold text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <ChevronDown className={cn("h-4 w-4 transition", showHow && "rotate-180")} aria-hidden="true" />
          Số này tính thế nào?
        </button>
        {showHow && (
          <div className="mt-4 flex flex-col gap-4">
            {definitions.isLoading && <Spinner label="Đang tải định nghĩa…" />}
            {definitions.isError && <ErrorNote message={insightsErrorMessage(definitions.error, "metrics.read")} />}
            {definitions.data && (
              <dl className="grid gap-3 md:grid-cols-2">
                {definitions.data.metrics.map((d) => (
                  <div key={d.key} className="rounded-xl border border-line p-3">
                    <dt className="flex items-center justify-between text-sm font-semibold text-ink">
                      <span>{metricLabel(d.key)}</span>
                      <span className="text-xs font-normal text-muted">{d.unit}</span>
                    </dt>
                    <dd className="mt-1 text-xs leading-5 text-muted">{d.description}</dd>
                    {s && d.key === "net_value_usd" && (
                      <dd className="mt-1 text-xs text-muted">Hiện tại: {byUnit(d.unit, s.cost_value.net_value_usd)}</dd>
                    )}
                  </div>
                ))}
              </dl>
            )}
            {s && (
              <p className="text-xs leading-5 text-muted">
                Ghi chú của hệ thống về giả định: <span className="italic">{s.assumptions.note}</span>
              </p>
            )}
            {canWrite.allowed && (
              <ValueAssumptionsForm
                current={s?.assumptions}
                onSaved={() => queryClient.invalidateQueries({ queryKey: ["insights", "value"] })}
              />
            )}
          </div>
        )}
      </Card>
    </section>
  );
}
