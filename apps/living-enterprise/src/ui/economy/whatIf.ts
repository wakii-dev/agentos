/**
 * "What if we invest more?" A deliberately simple linear estimate over simulated rates (pure, tested):
 * added capacity scales tasks, hours, value and variable cost by the same share; the allocated
 * platform fee stays flat. Capped, because linear scaling stops being defensible quickly. An
 * illustration of the arithmetic, never a forecast of real results.
 */
import type { WorkerRow } from "./useWorkforceEconomy";

export const WHAT_IF_MAX_PCT = 50;

export interface CapacityBase {
  tasks: number;
  hoursSaved: number;
  valueUsd: number;
  /** LLM + infra + tools: scale with capacity. */
  variableCostUsd: number;
  /** Allocated platform fee: does not scale. */
  fixedCostUsd: number;
}

export interface WhatIfResult {
  /** The share actually applied, after the cap. */
  pct: number;
  capped: boolean;
  addedTasks: number;
  addedHours: number;
  addedValueUsd: number;
  addedCostUsd: number;
  /** Added value per added dollar; null (N/A) when capacity adds no cost. */
  valuePerAddedUsd: number | null;
}

export function capacityBase(rows: readonly WorkerRow[]): CapacityBase {
  const sum = (f: (r: WorkerRow) => number) => rows.reduce((a, r) => a + f(r), 0);
  return {
    tasks: sum((r) => r.econ.tasksCompleted),
    hoursSaved: sum((r) => r.econ.humanHoursSaved),
    valueUsd: sum((r) => r.econ.businessValueUsd),
    variableCostUsd: sum((r) => r.econ.llmCostUsd + r.econ.infraCostUsd + r.econ.toolCostUsd),
    fixedCostUsd: sum((r) => r.econ.platformCostUsd),
  };
}

/** Null (N/A) when there is no activity to scale. */
export function whatIf(base: CapacityBase, requestedPct: number): WhatIfResult | null {
  if (base.tasks <= 0) return null;
  const requested = Number.isFinite(requestedPct) ? Math.max(0, requestedPct) : 0;
  const pct = Math.min(WHAT_IF_MAX_PCT, requested);
  const share = pct / 100;
  const addedCostUsd = base.variableCostUsd * share;
  const addedValueUsd = base.valueUsd * share;
  return {
    pct,
    capped: requested > WHAT_IF_MAX_PCT,
    addedTasks: base.tasks * share,
    addedHours: base.hoursSaved * share,
    addedValueUsd,
    addedCostUsd,
    valuePerAddedUsd: addedCostUsd > 0 ? addedValueUsd / addedCostUsd : null,
  };
}
