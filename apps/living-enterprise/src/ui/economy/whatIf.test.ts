import { describe, expect, it } from "vitest";
import { capacityBase, WHAT_IF_MAX_PCT, whatIf, type CapacityBase } from "./whatIf";
import type { WorkerRow } from "./useWorkforceEconomy";

const base: CapacityBase = { tasks: 200, hoursSaved: 100, valueUsd: 4000, variableCostUsd: 80, fixedCostUsd: 60 };

describe("whatIf", () => {
  it("scales tasks, hours, value and variable cost linearly; the platform fee stays flat", () => {
    expect(whatIf(base, 25)).toEqual({ pct: 25, capped: false, addedTasks: 50, addedHours: 25, addedValueUsd: 1000, addedCostUsd: 20, valuePerAddedUsd: 50 });
  });
  it("caps the capacity it will extrapolate and says so", () => {
    const r = whatIf(base, 400);
    expect(r?.pct).toBe(WHAT_IF_MAX_PCT);
    expect(r?.capped).toBe(true);
    expect(r?.addedValueUsd).toBe(2000);
  });
  it("returns N/A instead of dividing by zero", () => {
    expect(whatIf({ ...base, tasks: 0 }, 25)).toBeNull();
    expect(whatIf({ ...base, variableCostUsd: 0 }, 25)?.valuePerAddedUsd).toBeNull();
    expect(whatIf(base, 0)?.valuePerAddedUsd).toBeNull();
  });
  it("treats nonsense input as no added capacity", () => {
    for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, -10]) expect(whatIf(base, bad)?.pct).toBe(0);
  });
  it("sums a worker or a department into one base", () => {
    const row = (tasks: number, llm: number): WorkerRow => ({ econ: { tasksCompleted: tasks, humanHoursSaved: 10, businessValueUsd: 100, llmCostUsd: llm, infraCostUsd: 5, toolCostUsd: 1, platformCostUsd: 60 } } as unknown as WorkerRow);
    expect(capacityBase([row(1, 0), row(2, 4)])).toEqual({ tasks: 3, hoursSaved: 20, valueUsd: 200, variableCostUsd: 16, fixedCostUsd: 120 });
  });
});
