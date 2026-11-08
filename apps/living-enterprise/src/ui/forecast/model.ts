/**
 * What the What-If and the two futures show for a forecast (spec R-25, R-26), from domain/forecast.ts only:
 * the starting change, the slider ranges, today's SLA outlook of each side and the assumption list. Pure.
 */
import type { Provenance, WhatIfChange } from "@/domain/types";
import {
  CAPACITY_MAX, CAPACITY_MIN, MAX_WORKERS_FACTOR, WORK_HOURS_PER_DAY, WORK_HOURS_PER_MONTH, forecastTeam, vnDeadlineMs,
  type ForecastInput, type ForecastSide,
} from "@/domain/forecast";
import { inputProvenance, type ForecastContext } from "./base";

const MS_PER_HOUR = 3_600_000;
/** The budget slider moves in steps of this many USD a month. */
export const BUDGET_STEP_USD = 100;
/** Budget slider ceiling when the cost per worker is N/A: the slider still moves, the cost stays N/A. */
const BUDGET_FALLBACK_USD = 10_000;

const ceilStep = (usd: number) => Math.ceil(usd / BUDGET_STEP_USD) * BUDGET_STEP_USD;

/** Ranges of the three sliders (the What-If limits of domain/forecast.ts). */
export function limitsOf(ctx: ForecastContext): { workersMax: number; capacityMin: number; capacityMax: number; budgetMax: number } {
  const workersMax = MAX_WORKERS_FACTOR * Math.max(ctx.base.n0, 1);
  const top = forecastTeam(ctx.base, { workers: workersMax, capacity: CAPACITY_MAX, budgetUsd: 0 }).next.costUsdPerMonth;
  return { workersMax, capacityMin: CAPACITY_MIN, capacityMax: CAPACITY_MAX, budgetMax: top === null || top <= 0 ? BUDGET_FALLBACK_USD : ceilStep(top) };
}

/** The team as it is (n0, ×1) with a budget that just covers it: the What-If before anyone touches it. */
export function startChange(ctx: ForecastContext): WhatIfChange {
  const now = forecastTeam(ctx.base, { workers: ctx.base.n0, capacity: 1, budgetUsd: 0 }).now.costUsdPerMonth;
  return { groupId: ctx.groupId, workers: ctx.base.n0, capacity: 1, budgetUsd: now === null ? 0 : ceilStep(now) };
}

export type SlaOutlook =
  | { status: "no-target" }
  | { status: "na"; target: string }
  | { status: "never"; target: string; deadlineMs: number }
  | { status: "on-time" | "late"; target: string; deadlineMs: number; doneAt: number };

/** Today's SLA for one side: done by the deadline, late (and when it would be done), never, or N/A. */
export function slaOutlook(ctx: Pick<ForecastContext, "slaTarget" | "now">, side: Pick<ForecastSide, "clears" | "clearHours">): SlaOutlook {
  const target = ctx.slaTarget;
  if (!target) return { status: "no-target" };
  const deadlineMs = vnDeadlineMs(ctx.now, target);
  if (deadlineMs === null || side.clears === null) return { status: "na", target };
  if (side.clears === false || side.clearHours === null) return { status: "never", target, deadlineMs };
  const doneAt = ctx.now + side.clearHours * MS_PER_HOUR;
  return { status: doneAt <= deadlineMs ? "on-time" : "late", target, deadlineMs, doneAt };
}

export type AssumptionId = ForecastInput | "H" | "h" | "sla";

export interface AssumptionRow {
  id: AssumptionId;
  /** The number, or the "HH:mm" target; null = N/A. */
  value: number | string | null;
  /** null for the two constants (H, h): fixed, from no source. */
  provenance: Provenance | null;
}

/** Every input on screen, each with its value and where it came from (R-25: at least four rows). */
export function assumptionRows(ctx: ForecastContext): AssumptionRow[] {
  const b = ctx.base;
  const input = (id: ForecastInput, value: number | null): AssumptionRow => ({ id, value, provenance: inputProvenance(b, id) });
  return [
    input("c0", b.c0), input("lambda", b.lambda), input("B", b.B), input("k", b.k), input("v", b.v),
    input("q", b.q), input("A", b.A), input("S", b.S),
    { id: "sla", value: ctx.slaTarget, provenance: ctx.slaTarget ? ctx.slaProvenance : null },
    { id: "H", value: WORK_HOURS_PER_MONTH, provenance: null },
    { id: "h", value: WORK_HOURS_PER_DAY, provenance: null },
  ];
}
