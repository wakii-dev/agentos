/**
 * Deterministic projection of a scripted mission onto a point in time.
 *
 *   projectMission(mission, workers, tMs) → MissionSnapshot
 *
 * Pure function of (mission, tMs): replaying, scrubbing or resetting to the same `t` always
 * yields the identical snapshot (meta-prompt §13/§16). The discrete part (states, steps, tokens)
 * depends only on the index of the last passed event and is memoised per mission so a 60 Hz
 * clock does not re-reduce 60 times a second; only the continuous part (link progress) is
 * recomputed each call.
 */
import type {
  Actor, ActiveLink, Mission, MissionEvent, MissionSnapshot, StepSnapshot, TokenUsage, WorkerState,
} from "@/domain/types";
import { ZERO_TOKENS } from "@/domain/types";
import { addTokens, tokenCostUsd } from "@/domain/pricing";
import { ambientAt, AMBIENT_SEED } from "./ambient";
import { awayAt } from "./ambientAway";

/** Mission-time ms (events are wall-clock; default playback runs 4×): how long a handoff beam stays
 * visible and how long a COMPLETED glow holds before IDLE. */
export const LINK_DURATION_MS = 20_000;
export const COMPLETED_HOLD_MS = 32_000;

type Discrete = Omit<MissionSnapshot, "tMs" | "links">;

const cache = new WeakMap<Mission, Map<number, Discrete>>();

/** Index of the last event with t <= tMs (binary search; events are sorted by t). */
export function eventIndexAt(events: readonly MissionEvent[], tMs: number): number {
  let lo = 0;
  let hi = events.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (events[mid].t <= tMs) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

function emptyStep(): StepSnapshot {
  return { status: "pending", tokens: ZERO_TOKENS, llmCostUsd: 0, outputs: [], retries: 0 };
}

function reduce(mission: Mission, workers: readonly Actor[], upTo: number): Discrete {
  const workerStates: Record<string, WorkerState> = {};
  for (const w of workers) workerStates[w.id] = w.baseState;
  const steps: Record<string, StepSnapshot> = {};
  for (const s of mission.steps) steps[s.id] = emptyStep();
  const stepWorker = new Map(mission.steps.map((s) => [s.id, s.workerId] as const));
  const tokensByWorker: Record<string, TokenUsage> = {};
  const tokensByModel: Record<string, TokenUsage> = {};
  const llmCostByWorker: Record<string, number> = {};
  let llmCostUsd = 0;
  let status: MissionSnapshot["status"] = "idle";
  let currentStepId: string | null = null;
  let pendingApprovalStepId: string | null = null;
  /** Time at which a worker's COMPLETED glow expires → IDLE (resolved after the loop). */
  const completedUntil = new Map<string, number>();
  const passed: MissionEvent[] = [];

  const setState = (workerId: string, st: WorkerState) => {
    if (workerStates[workerId] === "OFFLINE") return; // an offline colleague never animates
    workerStates[workerId] = st;
  };
  const workerOf = (stepId: string): string => {
    const id = stepWorker.get(stepId);
    if (!id) throw new Error(`projection: event references unknown step "${stepId}" in mission ${mission.id}`);
    return id;
  };

  for (let i = 0; i <= upTo; i++) {
    const ev = mission.events[i];
    passed.push(ev);
    switch (ev.type) {
      case "mission.started":
        status = "running";
        break;
      case "step.started": {
        const w = workerOf(ev.stepId);
        steps[ev.stepId] = { ...steps[ev.stepId], status: "running", startedAt: ev.t };
        setState(w, "WORKING");
        completedUntil.delete(w);
        currentStepId = ev.stepId;
        break;
      }
      case "handoff":
        setState(ev.from, "COLLABORATING");
        setState(ev.to, "COLLABORATING");
        break;
      case "tokens": {
        const w = workerOf(ev.stepId);
        const cost = tokenCostUsd(ev.model, ev.usage);
        const st = steps[ev.stepId];
        steps[ev.stepId] = { ...st, tokens: addTokens(st.tokens, ev.usage), llmCostUsd: st.llmCostUsd + cost };
        tokensByWorker[w] = addTokens(tokensByWorker[w] ?? ZERO_TOKENS, ev.usage);
        tokensByModel[ev.model] = addTokens(tokensByModel[ev.model] ?? ZERO_TOKENS, ev.usage);
        llmCostByWorker[w] = (llmCostByWorker[w] ?? 0) + cost;
        llmCostUsd += cost;
        break;
      }
      case "output": {
        const st = steps[ev.stepId];
        steps[ev.stepId] = { ...st, outputs: [...st.outputs, ev.text] };
        break;
      }
      case "approval.requested": {
        const w = workerOf(ev.stepId);
        steps[ev.stepId] = { ...steps[ev.stepId], status: "awaiting_approval", approval: { title: ev.title, risk: ev.risk, approverId: ev.approverId, requestedAt: ev.t } };
        setState(w, "WAITING_APPROVAL");
        pendingApprovalStepId = ev.stepId;
        // The human approver is reviewing while the worker waits on them.
        if (ev.approverId) setState(ev.approverId, "WORKING");
        break;
      }
      case "approval.decided": {
        const w = workerOf(ev.stepId);
        const st = steps[ev.stepId];
        if (!st.approval) throw new Error(`projection: approval.decided before approval.requested for step ${ev.stepId}`);
        steps[ev.stepId] = { ...st, status: "running", approval: { ...st.approval, decision: ev.decision, by: ev.by, decidedAt: ev.t } };
        setState(w, "WORKING");
        if (pendingApprovalStepId === ev.stepId) pendingApprovalStepId = null;
        if (st.approval.approverId) setState(st.approval.approverId, "IDLE");
        break;
      }
      case "step.failed": {
        const w = workerOf(ev.stepId);
        steps[ev.stepId] = { ...steps[ev.stepId], status: "failed", error: ev.error };
        setState(w, "FAILED");
        break;
      }
      case "step.retried": {
        const w = workerOf(ev.stepId);
        const st = steps[ev.stepId];
        steps[ev.stepId] = { ...st, status: "running", error: undefined, retries: st.retries + 1 };
        setState(w, "WORKING");
        break;
      }
      case "step.completed": {
        const w = workerOf(ev.stepId);
        steps[ev.stepId] = { ...steps[ev.stepId], status: "succeeded", finishedAt: ev.t };
        setState(w, "COMPLETED");
        completedUntil.set(w, ev.t + COMPLETED_HOLD_MS);
        if (currentStepId === ev.stepId) currentStepId = null;
        break;
      }
      case "mission.completed":
        status = "finished";
        currentStepId = null;
        break;
      default: {
        const never: never = ev;
        throw new Error(`projection: unhandled event ${JSON.stringify(never)}`);
      }
    }
  }

  // A COLLABORATING flag set by a handoff is transient: once its link has expired the worker
  // returns to its step-driven state. Steps are authoritative; recompute from them.
  const tNow = upTo >= 0 ? mission.events[upTo].t : -Infinity;
  for (const s of mission.steps) {
    const st = steps[s.id];
    const w = s.workerId;
    if (workerStates[w] === "OFFLINE") continue;
    if (st.status === "running") workerStates[w] = "WORKING";
    else if (st.status === "awaiting_approval") workerStates[w] = "WAITING_APPROVAL";
    else if (st.status === "failed") workerStates[w] = "FAILED";
  }
  for (const w of workers) {
    if (workerStates[w.id] === "COMPLETED") {
      const until = completedUntil.get(w.id) ?? 0;
      const stillBusy = mission.steps.some((s) => s.workerId === w.id && ["running", "awaiting_approval", "failed"].includes(steps[s.id].status));
      if (!stillBusy && until <= tNow) workerStates[w.id] = "IDLE";
    }
  }
  // Collaboration overlay for links still alive at the last event time (continuous part refines this).
  for (let i = upTo; i >= 0; i--) {
    const ev = mission.events[i];
    if (ev.t + LINK_DURATION_MS < tNow) break;
    if (ev.type === "handoff") {
      for (const w of [ev.from, ev.to]) if (workerStates[w] === "IDLE" || workerStates[w] === "WORKING") workerStates[w] = "COLLABORATING";
    }
  }

  let completedSteps = 0;
  let failedSteps = 0;
  for (const s of Object.values(steps)) {
    if (s.status === "succeeded") completedSteps++;
    if (s.status === "failed") failedSteps++;
  }

  return {
    missionId: mission.id, eventIndex: upTo, status, workerStates, steps, currentStepId, pendingApprovalStepId,
    tokensByWorker, tokensByModel, llmCostByWorker, llmCostUsd, completedSteps, failedSteps, passed,
  };
}

function discreteAt(mission: Mission, workers: readonly Actor[], idx: number): Discrete {
  let m = cache.get(mission);
  if (!m) { m = new Map(); cache.set(mission, m); }
  const hit = m.get(idx);
  if (hit) return hit;
  const d = reduce(mission, workers, idx);
  m.set(idx, d);
  return d;
}

/** Handoff beams alive at `tMs`, with animation progress. */
export function activeLinks(mission: Mission, tMs: number, idx: number): ActiveLink[] {
  const links: ActiveLink[] = [];
  for (let i = idx; i >= 0; i--) {
    const ev = mission.events[i];
    if (ev.t + LINK_DURATION_MS < tMs) break;
    if (ev.type === "handoff") links.push({ from: ev.from, to: ev.to, stepId: ev.stepId, progress: Math.min(1, (tMs - ev.t) / LINK_DURATION_MS), label: ev.label });
  }
  return links.reverse();
}

const missionActorMemo = new WeakMap<Mission, ReadonlySet<string>>();

/** Everyone a mission references (step owners, both ends of a handoff, approvers): the office's background work never touches them. */
export function missionActorIds(mission: Mission): ReadonlySet<string> {
  const hit = missionActorMemo.get(mission);
  if (hit) return hit;
  const ids = new Set<string>(mission.steps.map((s) => s.workerId));
  for (const ev of mission.events) {
    if (ev.type === "handoff") { ids.add(ev.from); ids.add(ev.to); }
    if (ev.type === "approval.requested" && ev.approverId) ids.add(ev.approverId);
  }
  missionActorMemo.set(mission, ids);
  return ids;
}

export interface ProjectOptions {
  /**
   * Overlay the office's background work (src/engine/ambient.ts). Demo Mode only: the store never sets it in Live Mode.
   * Nobody away from their desk on office life (engine/ambientAway.ts) picks any up.
   */
  ambient?: boolean;
}

export function projectMission(mission: Mission, workers: readonly Actor[], tMs: number, opts: ProjectOptions = {}): MissionSnapshot {
  const snap = projectMissionOnly(mission, workers, tMs);
  if (!opts.ambient) return snap;
  const amb = ambientAt(tMs, workers, missionActorIds(mission), AMBIENT_SEED, false, awayAt(mission, tMs));
  const ids = Object.keys(amb.states);
  if (ids.length === 0 && amb.links.length === 0) return { ...snap, ambientWorkerIds: [] };
  const workerStates = { ...snap.workerStates };
  const touched: string[] = [];
  for (const id of ids) {
    // Only a colleague at rest picks up background work; mission states always win.
    if (workerStates[id] !== "IDLE") continue;
    workerStates[id] = amb.states[id];
    touched.push(id);
  }
  return { ...snap, workerStates, links: [...snap.links, ...amb.links], ambientWorkerIds: touched };
}

function projectMissionOnly(mission: Mission, workers: readonly Actor[], tMs: number): MissionSnapshot {
  const idx = eventIndexAt(mission.events, tMs);
  const d = discreteAt(mission, workers, idx);
  const links = activeLinks(mission, tMs, idx);
  // Time-based transitions that are not event-driven: COMPLETED → IDLE after the hold, and
  // COLLABORATING only while a link is alive. Done on a shallow copy so the memoised object is intact.
  let workerStates = d.workerStates;
  const linked = new Set<string>();
  for (const l of links) { linked.add(l.from); linked.add(l.to); }
  const next: Record<string, WorkerState> = { ...workerStates };
  let changed = false;
  for (const w of workers) {
    const cur = next[w.id];
    if (cur === "COLLABORATING" && !linked.has(w.id)) {
      next[w.id] = stepDrivenState(mission, d, w.id) ?? "IDLE";
      changed = true;
    } else if (cur === "COMPLETED") {
      const last = lastCompletedAt(mission, d, w.id);
      if (last !== null && tMs >= last + COMPLETED_HOLD_MS) { next[w.id] = "IDLE"; changed = true; }
    } else if ((cur === "IDLE" || cur === "WORKING") && linked.has(w.id)) {
      next[w.id] = "COLLABORATING";
      changed = true;
    }
  }
  if (changed) workerStates = next;
  return { ...d, workerStates, tMs, links };
}

function stepDrivenState(mission: Mission, d: Discrete, workerId: string): WorkerState | null {
  for (const s of mission.steps) {
    if (s.workerId !== workerId) continue;
    const st = d.steps[s.id].status;
    if (st === "running") return "WORKING";
    if (st === "awaiting_approval") return "WAITING_APPROVAL";
    if (st === "failed") return "FAILED";
  }
  return null;
}

function lastCompletedAt(mission: Mission, d: Discrete, workerId: string): number | null {
  let last: number | null = null;
  for (const s of mission.steps) {
    if (s.workerId !== workerId) continue;
    const f = d.steps[s.id].finishedAt;
    if (f !== undefined && (last === null || f > last)) last = f;
  }
  return last;
}

/** Validate a mission script once at load: sorted events, known steps, approvals paired. Fail-loud. */
export function validateMission(mission: Mission, workers: readonly Actor[]): void {
  const ids = new Set(workers.map((w) => w.id));
  const stepIds = new Set<string>();
  for (const s of mission.steps) {
    if (stepIds.has(s.id)) throw new Error(`mission ${mission.id}: duplicate step id ${s.id}`);
    stepIds.add(s.id);
    if (!ids.has(s.workerId)) throw new Error(`mission ${mission.id}: step ${s.id} → unknown worker ${s.workerId}`);
    for (const dep of s.inputs) if (!mission.steps.some((x) => x.id === dep)) throw new Error(`mission ${mission.id}: step ${s.id} input ${dep} missing`);
  }
  let prev = -1;
  const requested = new Set<string>();
  for (const ev of mission.events) {
    if (ev.t < prev) throw new Error(`mission ${mission.id}: events not sorted at t=${ev.t}`);
    prev = ev.t;
    if ("stepId" in ev && !stepIds.has(ev.stepId)) throw new Error(`mission ${mission.id}: event ${ev.type} → unknown step ${ev.stepId}`);
    if (ev.type === "handoff" && (!ids.has(ev.from) || !ids.has(ev.to))) throw new Error(`mission ${mission.id}: handoff with unknown worker`);
    if (ev.type === "approval.requested") {
      requested.add(ev.stepId);
      if (ev.approverId && !ids.has(ev.approverId)) throw new Error(`mission ${mission.id}: unknown approver ${ev.approverId}`);
    }
    if (ev.type === "approval.decided" && !requested.has(ev.stepId)) throw new Error(`mission ${mission.id}: approval.decided without request (${ev.stepId})`);
    if (ev.type === "tokens") tokenCostUsd(ev.model, ev.usage); // throws on unknown model / cached > input
  }
  const last = mission.events[mission.events.length - 1];
  if (!last || last.type !== "mission.completed") throw new Error(`mission ${mission.id}: must end with mission.completed`);
  if (last.t > mission.durationMs) throw new Error(`mission ${mission.id}: durationMs < last event`);
}
