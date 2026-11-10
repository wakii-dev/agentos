/**
 * What the event script says about a run, computed from its timings (pure, tested): where it got
 * stuck and why it failed. A step that fails and is later retried or completed recovered; only a
 * step whose last word is `step.failed` failed the mission.
 */
import type { Message } from "@/i18n";
import type { Mission } from "@/domain/types";

export interface Bottleneck {
  kind: "approval" | "retry" | "step";
  stepId: string;
  workerId: string;
  startT: number;
  durationMs: number;
}

export interface FailureCause {
  stepId: string;
  workerId: string;
  at: number;
  error: Message;
  /** Steps left unfinished because of it. */
  pending: { stepId: string; workerId: string }[];
}

interface Timing { started?: number; finished?: number; waits: { kind: "approval" | "retry"; from: number; to?: number }[]; failedAt?: number; error?: Message }

function timings(mission: Mission): Map<string, Timing> {
  const m = new Map<string, Timing>(mission.steps.map((s) => [s.id, { waits: [] }]));
  for (const ev of mission.events) {
    if (!("stepId" in ev)) continue;
    const st = m.get(ev.stepId);
    if (!st) continue;
    const open = (kind: "approval" | "retry") => [...st.waits].reverse().find((w) => w.kind === kind && w.to === undefined);
    if (ev.type === "step.started" && st.started === undefined) st.started = ev.t;
    else if (ev.type === "approval.requested") st.waits.push({ kind: "approval", from: ev.t });
    else if (ev.type === "approval.decided") { const w = open("approval"); if (w) w.to = ev.t; }
    else if (ev.type === "step.failed") { st.waits.push({ kind: "retry", from: ev.t }); st.failedAt = ev.t; st.error = ev.error; }
    else if (ev.type === "step.retried") { const w = open("retry"); if (w) w.to = ev.t; st.failedAt = undefined; st.error = undefined; }
    else if (ev.type === "step.completed") { st.finished = ev.t; st.failedAt = undefined; st.error = undefined; }
  }
  return m;
}

/** The longest single delay of the run: an approval wait, a failure before its retry, or a step's own work. */
export function findBottleneck(mission: Mission): Bottleneck | null {
  const all = timings(mission);
  let best: Bottleneck | null = null;
  const consider = (b: Bottleneck) => { if (b.durationMs > 0 && (!best || b.durationMs > best.durationMs)) best = b; };
  for (const step of mission.steps) {
    const st = all.get(step.id);
    if (!st || st.started === undefined) continue;
    let waited = 0;
    for (const w of st.waits) {
      if (w.to === undefined) continue; // a wait that never ended is the failure, reported separately
      waited += w.to - w.from;
      consider({ kind: w.kind, stepId: step.id, workerId: step.workerId, startT: w.from, durationMs: w.to - w.from });
    }
    const end = st.finished ?? st.failedAt;
    if (end !== undefined) consider({ kind: "step", stepId: step.id, workerId: step.workerId, startT: st.started, durationMs: end - st.started - waited });
  }
  return best;
}

export function findFailure(mission: Mission): FailureCause | null {
  const all = timings(mission);
  const failed = mission.steps.find((s) => all.get(s.id)?.failedAt !== undefined);
  if (!failed) return null;
  const st = all.get(failed.id);
  if (!st || st.failedAt === undefined || !st.error) return null;
  return {
    stepId: failed.id, workerId: failed.workerId, at: st.failedAt, error: st.error,
    pending: mission.steps.filter((s) => s.id !== failed.id && all.get(s.id)?.finished === undefined).map((s) => ({ stepId: s.id, workerId: s.workerId })),
  };
}

export const missionFailed = (mission: Mission): boolean => findFailure(mission) !== null;

/** The next or previous distinct moment with an event; null at the ends. Events can share a timestamp. */
export function eventJump(mission: Mission, tMs: number, dir: -1 | 1): number | null {
  if (dir > 0) return mission.events.find((e) => e.t > tMs)?.t ?? null;
  for (let i = mission.events.length - 1; i >= 0; i--) if (mission.events[i].t < tMs) return mission.events[i].t;
  return null;
}
