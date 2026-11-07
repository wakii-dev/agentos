/**
 * Spend or usage by model. Cost when any model bills; tokens when none does, because self-hosted
 * models have no per-token price and an all-$0 chart would be empty. One model is a tile, not a lone
 * ring. Always says why the cost is $0 instead of leaving the reader to wonder.
 */
import { fmt, t } from "@/i18n";
import { Metric } from "@/ui/common";
import { CHART, costUsd, Donut } from "@/ui/charts";
import { TOK } from "./messages";

export interface ModelRow { id: string; label: string; costUsd: number; tokens: number }

export function ModelBreakdown({ rows, provenance, why, hideWhy }: {
  rows: ModelRow[];
  provenance: "simulated" | "measured" | "estimated";
  /** Replaces the default "why $0" sentence, e.g. to add the infrastructure figure. */
  why?: string;
  /** The host already says why, higher up. */
  hideWhy?: boolean;
}) {
  const used = rows.filter((r) => r.tokens > 0 || r.costUsd > 0);
  const anyCost = used.some((r) => r.costUsd > 0);
  const title = t(anyCost ? TOK.costByModel : TOK.tokensByModel);
  const value = (r: ModelRow) => (anyCost ? r.costUsd : r.tokens);
  const format = anyCost ? costUsd : fmt.tokens;
  const total = used.reduce((a, r) => a + value(r), 0);
  return (
    <div data-testid="token-model-breakdown" className="space-y-2">
      {used.length === 1 && <Metric label={title} value={format(total)} hint={used[0].label} provenance={provenance} />}
      {used.length > 1 && <Donut title={title} slices={used.map((r) => ({ id: r.id, label: r.label, value: value(r) }))} format={format} hero={{ value: format(total), label: t(anyCost ? TOK.llmCost : TOK.tokensLabel) }} size={150} provenance={provenance} testId="chart-cost-by-model" />}
      {used.length > 0 && !anyCost && !hideWhy && <p data-testid="zero-cost-why" className="rounded-r-lg border-l-2 border-status-info bg-status-info-bg px-2.5 py-1.5 text-xs leading-snug text-ink">{why ?? t(CHART.selfHostedWhy)}</p>}
    </div>
  );
}
