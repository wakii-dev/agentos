/**
 * Every result figure traced back to the events behind it, from `snapshot.passed` (pure, tested).
 * The rows reconcile with the figure on the tile: same source as missionEconomy, summed differently.
 */
import type { Mission, MissionSnapshot } from "@/domain/types";
import { missionEconomy } from "@/domain/economics";
import { tokenCostUsd, totalTokens } from "@/domain/pricing";

export type TraceKind = "value" | "hours" | "tokens" | "cost";

export interface TraceRow {
  t: number;
  stepId: string;
  workerId: string;
  tokens?: number;
  costUsd?: number;
  valueUsd?: number;
  /** Hours trace: the person who decided. */
  approver?: { approverId?: string; by?: string };
}

export interface MissionTrace {
  kind: TraceKind;
  rows: TraceRow[];
  /** The figure on the tile. */
  total: number;
  /** Not tied to one event: mission-level infrastructure cost. */
  infraCostUsd: number;
  manualHours: number;
  humanHours: number;
}

export function traceMetric(kind: TraceKind, mission: Mission, snapshot: MissionSnapshot): MissionTrace {
  const econ = missionEconomy(mission, snapshot);
  const workerOf = new Map(mission.steps.map((s) => [s.id, s.workerId]));
  const worker = (stepId: string) => workerOf.get(stepId) ?? stepId;
  const base = { kind, infraCostUsd: 0, manualHours: 0, humanHours: 0 };
  // A mission with a failed step realises no value, whatever the steps before it did.
  const failed = snapshot.failedSteps > 0;

  if (kind === "tokens" || kind === "cost") {
    const rows: TraceRow[] = [];
    for (const ev of snapshot.passed) {
      if (ev.type === "tokens") rows.push({ t: ev.t, stepId: ev.stepId, workerId: worker(ev.stepId), tokens: totalTokens(ev.usage), costUsd: tokenCostUsd(ev.model, ev.usage) });
    }
    return kind === "tokens"
      ? { ...base, rows, total: rows.reduce((a, r) => a + (r.tokens ?? 0), 0) }
      : { ...base, rows, infraCostUsd: econ.infraCostUsd, total: econ.totalCostUsd };
  }
  if (kind === "value") {
    if (failed || econ.valueUsd <= 0 || snapshot.completedSteps === 0) return { ...base, rows: [], total: 0 };
    const share = econ.valueUsd / snapshot.completedSteps;
    const rows: TraceRow[] = [];
    for (const ev of snapshot.passed) {
      if (ev.type === "step.completed") rows.push({ t: ev.t, stepId: ev.stepId, workerId: worker(ev.stepId), valueUsd: share });
    }
    return { ...base, rows, total: econ.valueUsd };
  }
  // Hours saved is a formula, not a sum: the events show where people did spend time (approvals).
  const rows: TraceRow[] = [];
  for (const ev of snapshot.passed) {
    if (ev.type === "approval.decided") rows.push({ t: ev.t, stepId: ev.stepId, workerId: worker(ev.stepId), approver: { approverId: snapshot.steps[ev.stepId]?.approval?.approverId, by: ev.by } });
  }
  return { ...base, rows, total: failed ? 0 : econ.timeSavedHours, manualHours: mission.manualEffortHours, humanHours: mission.humanEffortHours };
}
