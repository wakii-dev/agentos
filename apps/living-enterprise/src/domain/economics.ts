/**
 * Digital Workforce Economy — pure, tested formulas (meta-prompt §11–§12).
 *
 * Every ratio returns `null` for "N/A" instead of Infinity/NaN (no division by zero), and callers
 * render `null` as N/A. Estimates and measured values stay separate at the type level
 * (`Provenance`). Savings and revenue are never merged into one "value" without the split.
 */
import { ZERO_TOKENS, type Mission, type MissionSnapshot, type TokenUsage, type Worker } from "./types";
import { addTokens, totalTokens } from "./pricing";

export type Provenance = "simulated" | "measured" | "estimated";

export interface Metric {
  value: number | null;
  provenance: Provenance;
}

export const metric = (value: number | null, provenance: Provenance): Metric => ({ value, provenance });

/** Business value generated / (total tokens / 1000). N/A when there are no tokens. */
export function valuePer1kTokens(valueUsd: number, tokens: number): number | null {
  if (tokens <= 0) return null;
  return valueUsd / (tokens / 1000);
}

/** Total attributed cost / completed tasks. N/A when nothing completed. */
export function costPerTask(totalCostUsd: number, completedTasks: number): number | null {
  if (completedTasks <= 0) return null;
  return totalCostUsd / completedTasks;
}

export function valuePerTask(valueUsd: number, completedTasks: number): number | null {
  if (completedTasks <= 0) return null;
  return valueUsd / completedTasks;
}

/** (value − cost) / cost × 100. N/A when cost is 0 (ROI is undefined, not infinite). */
export function roiPercent(valueUsd: number, totalCostUsd: number): number | null {
  if (totalCostUsd <= 0) return null;
  return ((valueUsd - totalCostUsd) / totalCostUsd) * 100;
}

/** Estimated manual effort − actual human effort (hours). Never negative-by-accident: clamp at 0. */
export function timeSavedHours(manualEffortHours: number, actualHumanHours: number): number {
  return Math.max(0, manualEffortHours - actualHumanHours);
}

export function successRate(completed: number, failed: number): number | null {
  const n = completed + failed;
  if (n <= 0) return null;
  return completed / n;
}

/** Share of tasks where a human had to step in (approval decisions, retries, manual fixes). */
export function humanInterventionRate(interventions: number, tasks: number): number | null {
  if (tasks <= 0) return null;
  return interventions / tasks;
}

export function approvalCompliance(compliant: number, requested: number): number | null {
  if (requested <= 0) return null;
  return compliant / requested;
}

// ── Worker-level economy (reporting period) ────────────────────────────────────────────────

export interface WorkerEconomy {
  /** Digital salary — every operating cost of the worker over the period. */
  llmCostUsd: number;
  infraCostUsd: number;
  toolCostUsd: number;
  platformCostUsd: number;
  totalCostUsd: number;
  tokens: TokenUsage;
  totalTokens: number;
  tasksCompleted: number;
  successRate: number | null;
  failureRate: number | null;
  costPerTask: number | null;
  valuePerTask: number | null;
  valuePer1kTokens: number | null;
  roiPercent: number | null;
  humanHoursSaved: number;
  interventionRate: number | null;
  approvalCompliance: number | null;
  businessValueUsd: number;
  provenance: Provenance;
}

/** `llmCostUsd` is computed by the caller from the worker's token usage + pricing (keeps this pure). */
export function workerEconomy(w: Worker, llmCostUsd: number): WorkerEconomy {
  const s = w.stats;
  const totalCostUsd = llmCostUsd + s.infraCostUsd + s.toolCostUsd + s.platformCostUsd;
  const tokens = w.kind === "automation" ? ZERO_TOKENS : s.tokens;
  const tt = totalTokens(tokens);
  const tasks = s.tasksCompleted + s.tasksFailed;
  return {
    llmCostUsd: w.kind === "automation" ? 0 : llmCostUsd,
    infraCostUsd: s.infraCostUsd,
    toolCostUsd: s.toolCostUsd,
    platformCostUsd: s.platformCostUsd,
    totalCostUsd: w.kind === "automation" ? totalCostUsd - llmCostUsd : totalCostUsd,
    tokens,
    totalTokens: tt,
    tasksCompleted: s.tasksCompleted,
    successRate: successRate(s.tasksCompleted, s.tasksFailed),
    failureRate: tasks > 0 ? s.tasksFailed / tasks : null,
    costPerTask: costPerTask(w.kind === "automation" ? totalCostUsd - llmCostUsd : totalCostUsd, s.tasksCompleted),
    valuePerTask: valuePerTask(s.businessValueUsd, s.tasksCompleted),
    valuePer1kTokens: w.kind === "automation" ? null : valuePer1kTokens(s.businessValueUsd, tt),
    roiPercent: roiPercent(s.businessValueUsd, w.kind === "automation" ? totalCostUsd - llmCostUsd : totalCostUsd),
    humanHoursSaved: s.humanHoursSaved,
    interventionRate: humanInterventionRate(s.humanInterventions, tasks),
    approvalCompliance: approvalCompliance(s.approvalsCompliant, s.approvalsRequested),
    businessValueUsd: s.businessValueUsd,
    provenance: s.provenance,
  };
}

// ── Mission-level economy (from a snapshot) ────────────────────────────────────────────────

export interface MissionEconomy {
  llmCostUsd: number;
  infraCostUsd: number;
  totalCostUsd: number;
  tokens: TokenUsage;
  totalTokens: number;
  completedSteps: number;
  totalSteps: number;
  progress: number;
  /** Realised only when the mission finished with every step succeeded; otherwise 0 (not pro-rated). */
  valueUsd: number;
  savingsUsd: number;
  revenueUsd: number;
  valuePer1kTokens: number | null;
  costPerTask: number | null;
  roiPercent: number | null;
  timeSavedHours: number;
  /** Value attributed per worker, proportional to the steps they completed; sums to `valueUsd`. */
  valueByWorker: Record<string, number>;
  provenance: Provenance;
}

export function missionEconomy(m: Mission, snap: MissionSnapshot): MissionEconomy {
  const tokens = Object.values(snap.tokensByWorker).reduce(addTokens, ZERO_TOKENS);
  const tt = totalTokens(tokens);
  const finished = snap.status === "finished";
  // A run that stopped delivered nothing: value, hours and value/1K are all-or-nothing. Cost still counts.
  const realised = finished && m.steps.length > 0 && snap.completedSteps === m.steps.length;
  const valueUsd = realised ? m.estimatedValueUsd : 0;
  const progress = m.steps.length ? snap.completedSteps / m.steps.length : 0;
  // Infra cost accrues with the steps that ran (automation runtime is metered by time): linear and
  // bounded. Once finished, a step that failed did run; one that never started is not billed.
  const ranShare = finished && m.steps.length ? (snap.completedSteps + snap.failedSteps) / m.steps.length : progress;
  const infraCostUsd = m.infraCostUsd * ranShare;
  const totalCostUsd = snap.llmCostUsd + infraCostUsd;

  const valueByWorker: Record<string, number> = {};
  if (realised) {
    const per = valueUsd / snap.completedSteps;
    for (const step of m.steps) {
      if (snap.steps[step.id]?.status === "succeeded") {
        valueByWorker[step.workerId] = (valueByWorker[step.workerId] ?? 0) + per;
      }
    }
  }

  return {
    llmCostUsd: snap.llmCostUsd,
    infraCostUsd,
    totalCostUsd,
    tokens,
    totalTokens: tt,
    completedSteps: snap.completedSteps,
    totalSteps: m.steps.length,
    progress,
    valueUsd,
    savingsUsd: valueUsd * m.valueSplit.savings,
    revenueUsd: valueUsd * m.valueSplit.revenue,
    valuePer1kTokens: realised ? valuePer1kTokens(valueUsd, tt) : null,
    costPerTask: costPerTask(totalCostUsd, snap.completedSteps),
    roiPercent: finished ? roiPercent(valueUsd, totalCostUsd) : null,
    timeSavedHours: realised ? timeSavedHours(m.manualEffortHours, m.humanEffortHours) : 0,
    valueByWorker,
    provenance: "simulated",
  };
}

// ── Workforce-level aggregate (executive KPI cards) ────────────────────────────────────────

export interface WorkforceKpis {
  totalWorkers: number;
  activeWorkers: number;
  tasksCompleted: number;
  humanHoursSaved: number;
  llmCostUsd: number;
  totalCostUsd: number;
  businessValueUsd: number;
  costPerTask: number | null;
  valuePer1kTokens: number | null;
  successRate: number | null;
  totalTokens: number;
  roiPercent: number | null;
  provenance: Provenance;
}

export function workforceKpis(economies: WorkerEconomy[], activeWorkers: number): WorkforceKpis {
  const sum = (f: (e: WorkerEconomy) => number) => economies.reduce((acc, e) => acc + f(e), 0);
  const tasksCompleted = sum((e) => e.tasksCompleted);
  const failed = economies.reduce((acc, e) => acc + (e.failureRate !== null && e.successRate !== null ? Math.round(e.tasksCompleted * (e.failureRate / Math.max(e.successRate, 1e-9))) : 0), 0);
  const llmCostUsd = sum((e) => e.llmCostUsd);
  const totalCostUsd = sum((e) => e.totalCostUsd);
  const businessValueUsd = sum((e) => e.businessValueUsd);
  const tt = sum((e) => e.totalTokens);
  return {
    totalWorkers: economies.length,
    activeWorkers,
    tasksCompleted,
    humanHoursSaved: sum((e) => e.humanHoursSaved),
    llmCostUsd,
    totalCostUsd,
    businessValueUsd,
    costPerTask: costPerTask(totalCostUsd, tasksCompleted),
    valuePer1kTokens: valuePer1kTokens(businessValueUsd, tt),
    successRate: successRate(tasksCompleted, failed),
    totalTokens: tt,
    roiPercent: roiPercent(businessValueUsd, totalCostUsd),
    provenance: economies.every((e) => e.provenance === "measured") ? "measured" : "simulated",
  };
}
