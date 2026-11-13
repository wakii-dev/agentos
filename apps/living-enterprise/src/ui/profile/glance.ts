/** What someone is on now, or did last, and with whom, derived from the mission snapshot. Pure. */
import type { Message } from "@/i18n";
import type { Mission, MissionSnapshot, MissionStep, StepStatus } from "@/domain/types";

const BUSY: readonly StepStatus[] = ["running", "awaiting_approval", "failed"];

/** now: on it · last: finished it most recently · next: it is still to come · none: not in this mission. */
export type WorkWhen = "now" | "last" | "next" | "none";

export interface WorkNow {
  when: WorkWhen;
  step: MissionStep | null;
  status: StepStatus | null;
  /** Colleague ids: open handoffs first, then whoever feeds or receives that step. */
  partners: string[];
}

function focusOf(mission: Mission, snapshot: MissionSnapshot, workerId: string): { when: WorkWhen; step: MissionStep | null } {
  const mine = mission.steps.filter((s) => s.workerId === workerId);
  const busy = mine.find((s) => BUSY.includes(snapshot.steps[s.id]?.status ?? "pending"));
  if (busy) return { when: "now", step: busy };
  const done = mine.filter((s) => snapshot.steps[s.id]?.status === "succeeded");
  if (done.length > 0) {
    const last = done.reduce((a, b) => ((snapshot.steps[b.id].finishedAt ?? 0) >= (snapshot.steps[a.id].finishedAt ?? 0) ? b : a));
    return { when: "last", step: last };
  }
  if (mine.length > 0) return { when: "next", step: mine[0] };
  return { when: "none", step: null };
}

export function workNowOf(mission: Mission, snapshot: MissionSnapshot, workerId: string): WorkNow {
  const { when, step } = focusOf(mission, snapshot, workerId);
  const partners = new Set<string>();
  // Ambient background traffic is not part of the mission: it never names a mission partner.
  for (const l of snapshot.links) {
    if (l.ambient) continue;
    if (l.from === workerId) partners.add(l.to);
    else if (l.to === workerId) partners.add(l.from);
  }
  if (step) {
    for (const other of mission.steps) {
      if (other.workerId === workerId) continue;
      if (step.inputs.includes(other.id) || other.inputs.includes(step.id)) partners.add(other.workerId);
    }
  }
  partners.delete(workerId);
  return { when, step, status: step ? snapshot.steps[step.id].status : null, partners: [...partners] };
}

/**
 * Digital workers a human colleague works with in this mission: open handoffs, the worker waiting on
 * their decision, then earlier handoffs, newest first. Callers keep only ids that are digital workers.
 */
export function humanPartnersOf(mission: Mission, snapshot: MissionSnapshot, humanId: string): string[] {
  const partners = new Set<string>();
  const touch = (from: string, to: string) => {
    if (from === humanId) partners.add(to);
    else if (to === humanId) partners.add(from);
  };
  for (const l of snapshot.links) if (!l.ambient) touch(l.from, l.to);
  for (const s of mission.steps) {
    const st = snapshot.steps[s.id];
    if (st?.approval?.approverId === humanId && st.status === "awaiting_approval") partners.add(s.workerId);
  }
  for (let i = snapshot.passed.length - 1; i >= 0; i--) {
    const ev = snapshot.passed[i];
    if (ev.type === "handoff") touch(ev.from, ev.to);
    else if (ev.type === "approval.requested" && ev.approverId === humanId) {
      const asker = mission.steps.find((s) => s.id === ev.stepId)?.workerId;
      if (asker) partners.add(asker);
    }
  }
  partners.delete(humanId);
  return [...partners];
}

export type HumanAction =
  | { kind: "waiting"; t: number; title: Message }
  | { kind: "approved" | "rejected"; t: number; title: Message }
  | { kind: "handed"; t: number; to: string; label: Message };

/** What this person decided or handed over in this mission so far, newest first. Facts only: no figures. */
export function humanActionsOf(mission: Mission, snapshot: MissionSnapshot, humanId: string): HumanAction[] {
  const out: HumanAction[] = [];
  for (const s of mission.steps) {
    const a = snapshot.steps[s.id]?.approval;
    if (a?.approverId !== humanId) continue;
    if (a.decision) out.push({ kind: a.decision, t: a.decidedAt ?? a.requestedAt, title: a.title });
    else out.push({ kind: "waiting", t: a.requestedAt, title: a.title });
  }
  for (const ev of snapshot.passed) {
    if (ev.type === "handoff" && ev.from === humanId) out.push({ kind: "handed", t: ev.t, to: ev.to, label: ev.label });
  }
  return out.sort((a, b) => b.t - a.t);
}
