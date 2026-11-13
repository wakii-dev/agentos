/**
 * The AI Coordinator's mobilisation, as data: who is called, in what order, and how fast each beat of
 * the sequence runs. Pure, so the roll call and the timing are testable and the components only play
 * them. Real-time pacing lives here; mission time stays the script's business (planReveal.ts).
 */
import type { Mission, Worker } from "@/domain/types";
import type { CommissionPhase } from "@/engine/store";
import { revealedSteps } from "./planReveal";

/** How long the executive's words stand alone before the coordinator starts splitting them. */
export const BRIEFING_MS = 1400;
/** Plan lines appear at least this fast, so the decomposition reads briskly at any playback speed. */
export const PLAN_LINE_MS = 650;
/** The whole plan stands for a beat before the roll call. */
export const PLAN_HOLD_MS = 700;
/** 400–600 ms between two names in the roll call (owner's brief). */
export const ROLL_CALL_GAP_MS = 500;
/** The full team stands for a beat before the office runs. */
export const ROLL_CALL_HOLD_MS = 1000;

export interface RollCallEntry {
  workerId: string;
  /** The first step this worker owns (1-based) and its name. */
  stepIndex: number;
  stepId: string;
}

/**
 * Who the coordinator calls: every digital worker on the mission except the caller (the worker of step
 * 1), once each, in the order they first appear in the plan.
 */
export function rollCallOrder(mission: Pick<Mission, "steps">): RollCallEntry[] {
  const caller = mission.steps[0]?.workerId;
  const seen = new Set<string>();
  const out: RollCallEntry[] = [];
  mission.steps.forEach((step, i) => {
    if (step.workerId === caller || seen.has(step.workerId)) return;
    seen.add(step.workerId);
    out.push({ workerId: step.workerId, stepIndex: i + 1, stepId: step.id });
  });
  return out;
}

/** The step-1 worker: the "Điều phối viên AI" of this mission. */
export function coordinatorOf(mission: Pick<Mission, "steps">, workers: readonly Worker[]): Worker | undefined {
  const id = mission.steps[0]?.workerId;
  return workers.find((w) => w.id === id);
}

/**
 * How many plan lines show: the script's own reveal (step 1 running) or a brisk real-time cadence,
 * whichever is further along. Never fewer than one, never more than the plan.
 */
export function visiblePlanLines(mission: Mission, tMs: number, elapsedMs: number): number {
  const total = mission.steps.length;
  if (total === 0) return 0;
  const timed = 1 + Math.floor(Math.max(0, elapsedMs) / PLAN_LINE_MS);
  return Math.min(total, Math.max(revealedSteps(mission, tMs), timed));
}

/** Real-time length of the planning phase for a plan of `lines` lines. */
export function planningDurationMs(lines: number): number {
  return Math.max(0, lines - 1) * PLAN_LINE_MS + PLAN_HOLD_MS;
}

/** When (ms after the roll call starts) the i-th name is called. */
export function summonAtMs(i: number): number {
  return i * ROLL_CALL_GAP_MS;
}

/** Real-time length of the roll call for `n` names. */
export function rollCallDurationMs(n: number): number {
  return Math.max(0, n - 1) * ROLL_CALL_GAP_MS + ROLL_CALL_HOLD_MS;
}

/** The phases the stage sequence plays itself; `running` and `done` are the office's. */
export const SEQUENCE_PHASES: readonly CommissionPhase[] = ["briefing", "planning", "mobilizing"];

export function isSequencePhase(phase: CommissionPhase): boolean {
  return SEQUENCE_PHASES.includes(phase);
}
