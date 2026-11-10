/** Current-mission view: tokens/cost by worker and model, per-step table, cumulative cost sparkline. */
import { useMemo } from "react";
import { COMMON, fmt, t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { tokenCostUsd, totalTokens } from "@/domain/pricing";
import { modelLabel } from "@/ui/labels";
import { ModelBreakdown } from "./ModelBreakdown";
import { Metric } from "@/ui/common";
import { BarChart, CHART, ChartFrame, costUsd as usd, Disclosure, Sparkline, useTooltip } from "@/ui/charts";
import { cumulativeCostFromEvents, sumUsage } from "./series";
import { TOK } from "./messages";


export function MissionView() {
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const tokensByWorker = useStore((s) => s.snapshot.tokensByWorker);
  const tokensByModel = useStore((s) => s.snapshot.tokensByModel);
  const llmCostByWorker = useStore((s) => s.snapshot.llmCostByWorker);
  const llmCostUsd = useStore((s) => s.snapshot.llmCostUsd);
  const completedSteps = useStore((s) => s.snapshot.completedSteps);
  const steps = useStore((s) => s.snapshot.steps);
  const passed = useStore((s) => s.snapshot.passed);
  const focusWorker = useStore((s) => s.focusWorker);
  const tt = useTooltip();
  const byId = useMemo(() => new Map(workers.map((w) => [w.id, w])), [workers]);
  const ids = Object.keys(tokensByWorker);
  const names = ids.map((id) => byId.get(id)?.name ?? id);
  const total = sumUsage(tokensByWorker);
  const cum = useMemo(() => cumulativeCostFromEvents(mission, passed), [mission, passed]);
  const empty = ids.length === 0;
  const cumTitle = t(llmCostUsd > 0 ? TOK.cumulative : TOK.cumulativeTokens);

  return (
    <div className="space-y-3" data-testid="tokens-mission">
      <div className="grid grid-cols-2 gap-1.5">
        <Metric size="sm" label={t(COMMON.tokens)} value={fmt.tokens(totalTokens(total))} provenance="simulated" />
        <Metric size="sm" label={t(TOK.llmCost)} value={usd(llmCostUsd)} provenance="simulated" />
      </div>
      {empty && <p className="rounded-lg bg-status-info-bg px-2.5 py-1.5 text-[11px] text-status-info">{t(TOK.noMissionTokens)}</p>}
      {!empty && llmCostUsd <= 0 && <p data-testid="zero-cost-why" className="text-[11px] leading-snug text-muted">{t(CHART.selfHostedWhy)}</p>}
      <BarChart title={t(TOK.tokensByWorker)} categories={names} series={[{ id: "in", label: t(TOK.input), values: ids.map((id) => tokensByWorker[id].input) }, { id: "out", label: t(TOK.output), values: ids.map((id) => tokensByWorker[id].output) }]} format={fmt.tokens} labels="all" onSelect={(i) => focusWorker(ids[i])} provenance="simulated" testId="chart-mission-tokens-by-worker" />
      <Disclosure title={t(TOK.missionDetails)}>
        <Metric size="sm" label={t(TOK.costPerStep)} value={completedSteps > 0 ? usd(llmCostUsd / completedSteps) : null} provenance="simulated" />
        <ModelBreakdown rows={Object.entries(tokensByModel).map(([model, u]) => ({ id: model, label: modelLabel(model), costUsd: tokenCostUsd(model, u), tokens: totalTokens(u) }))} provenance="simulated" hideWhy />
        {llmCostUsd > 0 && <BarChart title={t(TOK.costByWorker)} categories={names} series={[{ id: "cost", label: t(TOK.llmCost), values: ids.map((id) => llmCostByWorker[id] ?? 0) }]} format={usd} labels="all" onSelect={(i) => focusWorker(ids[i])} provenance="simulated" testId="chart-mission-cost-by-worker" />}
        <table className="w-full border-collapse text-xs">
          <caption className="sr-only">{t(TOK.perStep)}</caption>
          <thead className="text-[10px] leading-tight text-muted">
            <tr><th scope="col" className="px-1 pb-1.5 text-left font-medium">{t(TOK.step)}</th><th scope="col" className="px-1 pb-1.5 text-right font-medium">{t(TOK.input)}</th><th scope="col" className="px-1 pb-1.5 text-right font-medium">{t(TOK.output)}</th><th scope="col" className="px-1 pb-1.5 text-right font-medium">{t(TOK.costLabel)}</th></tr>
          </thead>
          <tbody>
            {mission.steps.map((s) => {
              const st = steps[s.id];
              return (
                <tr key={s.id} className="border-t border-line-soft">
                  <th scope="row" className="px-1 py-1 text-left font-normal text-ink">{t(s.name)}<span className="block text-[10px] text-muted">{byId.get(s.workerId)?.name ?? s.workerId}</span></th>
                  <td className="whitespace-nowrap px-1 py-1 text-right tabular-nums text-ink">{fmt.tokens(st.tokens.input)}</td>
                  <td className="whitespace-nowrap px-1 py-1 text-right tabular-nums text-ink">{fmt.tokens(st.tokens.output)}</td>
                  <td className="whitespace-nowrap px-1 py-1 text-right tabular-nums text-ink">{usd(st.llmCostUsd)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <ChartFrame title={cumTitle} provenance="simulated" tooltip={tt.tip} empty={cum.values.length === 0} testId="chart-mission-cumulative"
          table={{ caption: cumTitle, columns: [t(TOK.time), t(COMMON.tokens), t(TOK.costLabel)], rows: cum.labels.map((l, i) => [l, fmt.tokens(cum.tokens[i]), usd(cum.values[i])]) }}>
          {(width) => <Sparkline values={llmCostUsd > 0 ? cum.values : cum.tokens} labels={cum.labels} format={llmCostUsd > 0 ? usd : fmt.tokens} width={width} height={56} tone="accent" area label={cumTitle} tooltipApi={tt} />}
        </ChartFrame>
      </Disclosure>
    </div>
  );
}
