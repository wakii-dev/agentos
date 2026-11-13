/** Period view: cost by model is the key chart; breakdowns and daily tokens sit one click below it. */
import { useMemo } from "react";
import { fmt, t } from "@/i18n";
import { useStore } from "@/engine/store";
import type { DepartmentId } from "@/domain/types";
import { Metric } from "@/ui/common";
import { BarChart, costUsd as usd, Disclosure, LineChart, usd as money } from "@/ui/charts";
import { totalTokens } from "@/domain/pricing";
import { DEPARTMENT_SHORT, modelLabel } from "@/ui/labels";
import { groupByDepartment, type WorkforceEconomy } from "@/ui/economy/useWorkforceEconomy";
import { costByModel, dailyTokenSeries } from "./series";
import { ModelBreakdown } from "./ModelBreakdown";
import { RulesPanel } from "./RulesPanel";
import { TOK } from "./messages";

export function PeriodView({ wf }: { wf: WorkforceEconomy }) {
  const workers = useStore((s) => s.workers);
  const focusWorker = useStore((s) => s.focusWorker);
  const focusDepartment = useStore((s) => s.focusDepartment);
  const ai = wf.rows.filter((r) => r.worker.kind === "ai").sort((a, b) => b.econ.totalTokens - a.econ.totalTokens);
  // null means N/A, not $0: a worker without a ratio gets no bar and no "$0" label.
  const withValue = ai.filter((r) => r.econ.valuePer1kTokens !== null).sort((a, b) => (b.econ.valuePer1kTokens ?? 0) - (a.econ.valuePer1kTokens ?? 0));
  const totals = ai.reduce((acc, r) => ({ input: acc.input + r.econ.tokens.input, output: acc.output + r.econ.tokens.output, cached: acc.cached + r.econ.tokens.cached, reasoning: acc.reasoning + (r.econ.tokens.reasoning ?? 0) }), { input: 0, output: 0, cached: 0, reasoning: 0 });
  const models = useMemo(() => costByModel(workers), [workers]);
  const daily = useMemo(() => dailyTokenSeries(workers, wf.period), [workers, wf.period]);
  const prov = wf.kpis.provenance;
  const selfHosted = models.filter((m) => m.pricing.kind === "self-hosted");
  // Self-hosted models bill no tokens: compare usage instead of drawing an all-$0 chart.
  const anyCost = wf.kpis.llmCostUsd > 0;
  const perRow = (e: WorkforceEconomy["rows"][number]["econ"]) => (anyCost ? e.llmCostUsd : e.totalTokens);
  const fmtRow = anyCost ? usd : fmt.tokens;
  const rowLabel = t(anyCost ? TOK.llmCost : TOK.tokensLabel);
  // Departments with no AI worker have nothing to compare here: leave them out rather than list zeros.
  const groupTotal = (rows: WorkforceEconomy["rows"]) => rows.reduce((n, r) => n + perRow(r.econ), 0);
  const groups = [...groupByDepartment(wf.rows).entries()].filter(([, rows]) => groupTotal(rows) > 0).sort((a, b) => groupTotal(b[1]) - groupTotal(a[1]));
  const deptIds = groups.map(([id]) => id as DepartmentId);

  return (
    <div className="space-y-3" data-testid="tokens-period">
      <ModelBreakdown rows={models.map((m) => ({ id: m.model, label: modelLabel(m.model), costUsd: m.costUsd, tokens: totalTokens(m.tokens) }))} provenance={prov} why={t(TOK.zeroCostWhy, { infra: money(selfHosted.reduce((n, m) => n + m.infraUsd, 0), 0) })} />
      {anyCost && selfHosted.map((m) => <p key={m.model} className="text-[11px] leading-snug text-muted">{t(TOK.selfHostedNote, { model: modelLabel(m.model), infra: money(m.infraUsd, 0) })}</p>)}
      <div className="grid grid-cols-2 gap-1.5">
        <Metric size="sm" label={t(TOK.input)} value={fmt.tokens(totals.input)} provenance={prov} />
        <Metric size="sm" label={t(TOK.output)} value={fmt.tokens(totals.output)} provenance={prov} />
        <Metric size="sm" label={t(TOK.llmCost)} value={usd(wf.kpis.llmCostUsd)} provenance={prov} />
        <Metric size="sm" label={t(TOK.costPerTask)} value={wf.kpis.costPerTask === null ? null : usd(wf.kpis.costPerTask)} provenance={prov} />
      </div>
      <Disclosure title={t(TOK.breakdown)}>
        <BarChart title={t(anyCost ? TOK.costByWorker : TOK.tokensByWorker)} subtitle={t(TOK.aiOnly)} categories={ai.map((r) => r.worker.name)} series={[{ id: "by-worker", label: rowLabel, values: ai.map((r) => perRow(r.econ)) }]} format={fmtRow} labels="all" onSelect={(i) => focusWorker(ai[i].worker.id)} provenance={prov} testId="chart-cost-by-worker" />
        <BarChart title={t(anyCost ? TOK.costByDept : TOK.tokensByDept)} subtitle={t(TOK.aiOnly)} categories={deptIds.map((id) => t(DEPARTMENT_SHORT[id]))} series={[{ id: "by-dept", label: rowLabel, values: groups.map(([, rows]) => groupTotal(rows)) }]} format={fmtRow} labels="all" onSelect={(i) => focusDepartment(deptIds[i])} provenance={prov} testId="chart-cost-by-dept" />
        <BarChart title={t(TOK.valuePer1k)} subtitle={t(TOK.valuePer1kHint)} categories={withValue.map((r) => r.worker.name)} series={[{ id: "v1k", label: t(TOK.valuePer1k), values: withValue.map((r) => r.econ.valuePer1kTokens ?? 0) }]} format={(v) => money(v)} labels="all" onSelect={(i) => focusWorker(withValue[i].worker.id)} provenance="estimated" testId="chart-value-per-1k" />
      </Disclosure>
      <Disclosure title={t(TOK.overTime)}>
        <LineChart subtitle={t(TOK.overTimeHint)} xLabels={daily.labels} series={[{ id: "in", label: t(TOK.input), values: daily.input }, { id: "out", label: t(TOK.output), values: daily.output }]} format={fmt.tokens} demo testId="chart-tokens-daily" />
      </Disclosure>
      <RulesPanel cached={totals.cached} reasoning={totals.reasoning} provenance={prov} models={models.map((m) => m.model)} />
    </div>
  );
}
