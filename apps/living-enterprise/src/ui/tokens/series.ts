/** Deterministic token series + aggregations for Token Intelligence (pure). */
import type { Mission, MissionEvent, TokenUsage, Worker } from "@/domain/types";
import { ZERO_TOKENS } from "@/domain/types";
import { addTokens, MODEL_PRICING, tokenCostUsd, totalTokens, type ModelPricing } from "@/domain/pricing";
import { fmt } from "@/i18n";
import { dayLabels, mondayIndex, seededSeries } from "@/ui/economy/seeded";

export interface DailySeries { labels: string[]; input: number[]; output: number[] }

/** Period totals spread over the days of the period (seeded per worker, weekend dip). DEMO. */
export function dailyTokenSeries(workers: readonly Worker[], period: { from: string; to: string }): DailySeries {
  const labels = dayLabels(period.from, period.to);
  const n = labels.length;
  const input = new Array<number>(n).fill(0);
  const output = new Array<number>(n).fill(0);
  const weekStart = mondayIndex(period.from);
  for (const w of workers) {
    if (w.kind !== "ai") continue;
    const i = seededSeries(`tokens:in:${w.id}`, n, w.stats.tokens.input, { noise: 0.35, trend: 0.15, weekendDip: { weekStart, factor: 0.25 } });
    const o = seededSeries(`tokens:out:${w.id}`, n, w.stats.tokens.output, { noise: 0.35, trend: 0.15, weekendDip: { weekStart, factor: 0.25 } });
    for (let d = 0; d < n; d++) { input[d] += i[d]; output[d] += o[d]; }
  }
  return { labels, input: input.map(Math.round), output: output.map(Math.round) };
}

export interface ModelCost { model: string; pricing: ModelPricing; tokens: TokenUsage; costUsd: number; infraUsd: number; workers: number }

/** Period cost by model across AI workers (self-hosted: $0 tokens, infra summed separately). */
export function costByModel(workers: readonly Worker[]): ModelCost[] {
  const m = new Map<string, ModelCost>();
  for (const w of workers) {
    if (w.kind !== "ai" || !w.model) continue;
    const pricing = MODEL_PRICING[w.model];
    if (!pricing) throw new Error(`costByModel: unknown model ${w.model}`);
    const cur = m.get(w.model) ?? { model: w.model, pricing, tokens: ZERO_TOKENS, costUsd: 0, infraUsd: 0, workers: 0 };
    cur.tokens = addTokens(cur.tokens, w.stats.tokens);
    cur.costUsd += tokenCostUsd(w.model, w.stats.tokens);
    cur.infraUsd += w.stats.infraCostUsd;
    cur.workers += 1;
    m.set(w.model, cur);
  }
  return [...m.values()];
}

export interface CumulativeCost { labels: string[]; values: number[]; tokens: number[] }

/** Cumulative LLM cost + tokens at each passed `tokens` event (clock labels). */
export function cumulativeCostFromEvents(mission: Mission, passed: readonly MissionEvent[]): CumulativeCost {
  const labels: string[] = [];
  const values: number[] = [];
  const tokens: number[] = [];
  let cost = 0;
  let tk = 0;
  for (const ev of passed) {
    if (ev.type !== "tokens") continue;
    cost += tokenCostUsd(ev.model, ev.usage);
    tk += totalTokens(ev.usage);
    labels.push(fmt.clock(mission.startedAt, ev.t));
    values.push(cost);
    tokens.push(tk);
  }
  return { labels, values, tokens };
}

/** Sum of a token-usage record map. */
export function sumUsage(map: Record<string, TokenUsage>): TokenUsage {
  return Object.values(map).reduce(addTokens, ZERO_TOKENS);
}
