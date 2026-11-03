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
  BUCKET_LABELS, baselineTierLabel, groupByLabel, TREND_BUCKETS, TREND_METRICS, insightsApi,
  insightsErrorMessage, metricLabel, type ValueBreakdownGroup,
} from "@/lib/insightsApi";
import { t, tNode } from "@/lib/i18n";
import { useWorkflowNames } from "@/lib/useWorkflowNames";
import { valueWarningLabel } from "@/lib/insightsCodes";
import { MSG } from "./ValuePanel.messages";
import { workflowDisplayName } from "@/lib/workflowName";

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
  const { nameOf } = useWorkflowNames();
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
  // Cảnh báo của backend là MÃ ổn định ⇒ đi qua bảng nhãn; cái đã có băng riêng thì không in lại.
  const warnings = (s?.warning_codes ?? []).flatMap((w) => {
    const label = valueWarningLabel(w);
    return label ? [{ key: w, label }] : [];
  });

  return (
    <section className="flex flex-col gap-5" aria-labelledby="value-heading">
      <h2 id="value-heading" className="sr-only">{t(MSG.heading)}</h2>

      {summary.isLoading && <Spinner label={t(MSG.loading)} />}
      {summary.isError && <ErrorNote message={insightsErrorMessage(summary.error, "metrics.read")} />}

      {s && !configured && (
        <div className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="status">
          {t(MSG.notConfigured)}
        </div>
      )}
      {warnings.map(({ key, label }) => (
        <div key={key} className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">{label}</div>
      ))}

      {s && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard
            label={metricLabel("automation_rate")}
            value={pct(s.automation.rate)}
            hint={t(MSG.stepsRatio, { done: s.automation.auto_steps, total: s.automation.decision_steps })}
          />
          <MetricCard
            label={metricLabel("cycle_time_p50_seconds")}
            value={secs(s.cycle_time.p50_seconds)}
            hint={
              s.cycle_time.reduction != null
                ? t(s.cycle_time.reduction < 0 ? MSG.slower : MSG.faster, {
                  pct: pct(Math.abs(s.cycle_time.reduction)), baseline: baselineTierLabel(s.cycle_time.baseline_tier),
                })
                : baselineTierLabel(s.cycle_time.baseline_tier)
            }
          />
          <MetricCard
            label={metricLabel("escalation_rate")}
            value={pct(s.escalation.rate)}
            hint={t(MSG.escalationHint, { raised: s.escalation.approvals_raised, total: s.escalation.decision_steps, pending: s.escalation.pending })}
            tone="text-status-warn"
          />
          <MetricCard
            label={t(MSG.netValue)}
            value={usd(s.cost_value.net_value_usd)}
            hint={configured ? t(MSG.costHint, { cost: usd(s.cost_value.cost_usd) }) : t(MSG.noAssumptions)}
          />
        </div>
      )}

      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-ink">{t(MSG.trend)}</h3>
          <div className="flex items-center gap-2">
            <select aria-label={t(MSG.pickMetric)} className={SELECT_CLS} value={metric} onChange={(e) => setMetric(e.target.value)}>
              {TREND_METRICS.map((m) => (
                <option key={m} value={m}>{metricLabel(m)}</option>
              ))}
            </select>
            <select aria-label={t(MSG.pickBucket)} className={SELECT_CLS} value={bucket} onChange={(e) => setBucket(e.target.value)}>
              {TREND_BUCKETS.map((b) => (
                <option key={b} value={b}>{t(BUCKET_LABELS[b])}</option>
              ))}
            </select>
          </div>
        </div>
        {trend.isLoading && <Spinner label={t(MSG.loadingTrend)} />}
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
          <h3 className="text-sm font-semibold text-ink">{t(MSG.splitBy)}</h3>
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
                {groupByLabel(g)}
              </button>
            ))}
          </div>
        </div>
        {breakdown.isLoading && <Spinner label={t(MSG.loadingBreakdown)} />}
        {breakdown.isError && <ErrorNote message={insightsErrorMessage(breakdown.error, "metrics.read")} />}
        {breakdown.data && (breakdown.data.groups?.length ?? 0) === 0 && (
          <p className="text-sm text-muted">{t(MSG.noWorkflows)}</p>
        )}
        {(breakdown.data?.groups?.length ?? 0) > 0 && (
          <div className="scrollbar-ui overflow-x-auto rounded-xl border border-line">
            {/* Cột số/tiền một dòng (`whitespace-nowrap`): cột đầu (tên quy trình) nhận phần rộng còn lại, không để "0,00 USD" bẻ hai dòng (#1720). */}
            <table className="w-full min-w-[40rem] text-left text-sm">
              <caption className="sr-only">{t(MSG.caption, { group: groupByLabel(groupBy) })}</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3">{groupBy === "domain" ? t(MSG.colDomain) : t(MSG.colWorkflow)}</th>
                  <th scope="col" className="px-4 py-3 whitespace-nowrap">{t(MSG.colAuto)}</th>
                  <th scope="col" className="px-4 py-3 whitespace-nowrap">{t(MSG.colEscalation)}</th>
                  <th scope="col" className="px-4 py-3 whitespace-nowrap">{t(MSG.colP50)}</th>
                  <th scope="col" className="px-4 py-3 text-right whitespace-nowrap">{t(MSG.colCost)}</th>
                  <th scope="col" className="px-4 py-3 text-right whitespace-nowrap">{t(MSG.colNet)}</th>
                </tr>
              </thead>
              <tbody>
                {(breakdown.data?.groups ?? []).map((g: ValueBreakdownGroup) => (
                  <tr key={g.group} className="border-t border-line-soft">
                    <td className="px-4 py-2.5 text-ink" data-i18n="user-content">
                      {groupBy === "workflow_id" && nameOf(g.group) !== undefined ? (
                        <>
                          <span className="block">{workflowDisplayName(nameOf(g.group), g.group).text}</span>
                          <span className="block break-all font-mono text-[11px] text-muted">{g.group}</span>
                        </>
                      ) : (
                        // Nhóm "Theo lĩnh vực", hoặc quy trình chưa tra được tên: giữ giá trị gốc (id thu nhỏ khi là quy trình).
                        <span className={cn("break-all", groupBy === "workflow_id" && "font-mono text-xs text-muted")}>{g.group}</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-muted">{pct(g.automation_rate)}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-muted">{pct(g.escalation_rate)}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-muted">{secs(g.cycle_time_p50_seconds)}</td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap text-muted">{usd(g.cost_usd)}</td>
                    <td className="px-4 py-2.5 text-right font-semibold whitespace-nowrap text-ink">{usd(g.net_value_usd)}</td>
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
          {t(MSG.how)}
        </button>
        {showHow && (
          <div className="mt-4 flex flex-col gap-4">
            {definitions.isLoading && <Spinner label={t(MSG.loadingDefs)} />}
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
                      <dd className="mt-1 text-xs text-muted">{t(MSG.currentValue, { value: byUnit(d.unit, s.cost_value.net_value_usd) })}</dd>
                    )}
                  </div>
                ))}
              </dl>
            )}
            {s && (
              <p className="text-xs leading-5 text-muted">
                {tNode(MSG.note, { note: s.assumptions.note, i: (chunks) => <span className="italic">{chunks}</span> })}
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
