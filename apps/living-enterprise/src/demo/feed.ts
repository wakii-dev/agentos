/**
 * Demo Mode's WorkFeed (spec R-28, T-12): built from the snapshot of the running mission, the office's
 * background work, the lobby and the scripted day's queues. Every number in Demo is scripted and carries
 * provenance "simulated"; `assumptions` is always null (the scripted inputs live in demo/backlog.ts).
 *
 *   demoFeedAt(snapshot) → WorkFeed, at the script's clock = mission start + snapshot.tMs
 *
 * Items, in order:
 *   mission steps   id "<missionId>:<stepId>", the step's worker and department; from the first handoff to the
 *                   step (or its start): queued → running → waiting_approval (since the request, approver by
 *                   role) → done, or failed (at the failure). A step not handed over yet is nobody's work.
 *   background      `ambient: true` (pulse and work in progress only, never money): each ambient handoff
 *                   on the floor (id = its stepId, both workers) and each worker at ambient desk work
 *   lobby           `ambient: true`: each visitor on the floor (demo/lobby.ts), the worker who takes it over
 *   queues          demo/backlog.ts `flowItemsAt(clock)`: queued, running, waiting, the last 30 min of done
 * Nothing is missing in Demo, and the history read is always the last `DEMO_HISTORY_MS`.
 * Keep the signature: engine/feed.ts memoises on the snapshot it is given.
 */
import type { DepartmentId, Mission, MissionSnapshot, StepSnapshot, WorkFeed, WorkItem, WorkStatus } from "@/domain/types";
import type { FeedField } from "@/domain/types";
import { AMBIENT_LINK_MS } from "@/engine/ambient";
import { DEMO_MISSION_BY_ID } from "./missions";
import { DEMO_WORKER_BY_ID } from "./workers";
import { DEMO_HUMAN_BY_ID } from "./humans";
import { DEMO_HISTORY_MS, flowItemsAt } from "./backlog";
import { lobbyVisitsOf } from "./lobby";

/** Demo reads every field from the script: none is missing. */
const NOTHING_MISSING: ReadonlySet<FeedField> = Object.freeze(new Set<FeedField>());

const groupOf = (workerId: string): DepartmentId | null => DEMO_WORKER_BY_ID[workerId]?.department ?? null;

const STEP_STATUS: Record<StepSnapshot["status"], WorkStatus> = {
  pending: "queued", running: "running", awaiting_approval: "waiting_approval", succeeded: "done", failed: "failed",
};

/** When each step last failed, in mission ms (the snapshot keeps no failure time of its own). */
function failedAt(snapshot: MissionSnapshot): Map<string, number> {
  const out = new Map<string, number>();
  for (const ev of snapshot.passed) if (ev.type === "step.failed") out.set(ev.stepId, ev.t);
  return out;
}

const arrivalMemo = new WeakMap<Mission, ReadonlyMap<string, number>>();
/**
 * When each step's work reaches its department, in mission ms: the first handoff to it or its start,
 * whichever comes first. A step that has not been handed over yet is not anyone's work yet.
 */
function arrivalsOf(m: Mission): ReadonlyMap<string, number> {
  const hit = arrivalMemo.get(m);
  if (hit) return hit;
  const out = new Map<string, number>();
  for (const ev of m.events) if ((ev.type === "handoff" || ev.type === "step.started") && !out.has(ev.stepId)) out.set(ev.stepId, ev.t);
  arrivalMemo.set(m, out);
  return out;
}

function stepItems(m: Mission, snapshot: MissionSnapshot, t0: number): WorkItem[] {
  if (snapshot.status === "idle") return [];
  const failures = failedAt(snapshot);
  const arrived = arrivalsOf(m);
  const out: WorkItem[] = [];
  for (const step of m.steps) {
    const tArrive = arrived.get(step.id);
    if (tArrive === undefined || tArrive > snapshot.tMs) continue;
    const st = snapshot.steps[step.id];
    const status = STEP_STATUS[st?.status ?? "pending"];
    const approval = status === "waiting_approval" ? st?.approval : undefined;
    const approver = approval?.approverId ? DEMO_HUMAN_BY_ID[approval.approverId] : undefined;
    const failT = failures.get(step.id);
    out.push({
      id: `${m.id}:${step.id}`, groupId: groupOf(step.workerId), workerIds: [step.workerId], status,
      createdAt: t0 + tArrive, startedAt: st?.startedAt !== undefined ? t0 + st.startedAt : null,
      finishedAt: status === "done" && st?.finishedAt !== undefined ? t0 + st.finishedAt : status === "failed" && failT !== undefined ? t0 + failT : null,
      waitingSince: approval ? t0 + approval.requestedAt : null,
      workflowId: m.id,
      ...(approval ? { approverId: approval.approverId, approverRole: approver?.role ?? null } : {}),
    });
  }
  return out;
}

function ambientItems(snapshot: MissionSnapshot, clock: number): WorkItem[] {
  const out: WorkItem[] = [];
  const linked = new Set<string>();
  for (const l of snapshot.links) {
    if (!l.ambient) continue;
    linked.add(l.from); linked.add(l.to);
    const since = clock - l.progress * AMBIENT_LINK_MS;
    out.push({ id: l.stepId, groupId: groupOf(l.from), workerIds: [l.from, l.to], status: "running", createdAt: since, startedAt: since, finishedAt: null, waitingSince: null, ambient: true });
  }
  for (const id of snapshot.ambientWorkerIds ?? []) {
    if (linked.has(id) || snapshot.workerStates[id] !== "WORKING") continue;
    // The desk-work cycle's start is internal to engine/ambient.ts: unknown here, so null (never a guess).
    out.push({ id: `ambient:desk:${id}`, groupId: groupOf(id), workerIds: [id], status: "running", createdAt: null, startedAt: null, finishedAt: null, waitingSince: null, ambient: true });
  }
  return out;
}

function lobbyItems(m: Mission, tMs: number, t0: number): WorkItem[] {
  const out: WorkItem[] = [];
  for (const v of lobbyVisitsOf(m)) {
    if (tMs < v.tEnter || v.tOut < tMs - DEMO_HISTORY_MS) continue;
    const done = tMs >= v.tOut;
    out.push({ id: v.id, groupId: v.groupId, workerIds: [v.workerId], status: done ? "done" : "running", createdAt: t0 + v.tEnter, startedAt: t0 + v.tEnter, finishedAt: done ? t0 + v.tOut : null, waitingSince: null, ambient: true });
  }
  return out;
}

export function demoFeedAt(snapshot: MissionSnapshot): WorkFeed {
  const m = DEMO_MISSION_BY_ID[snapshot.missionId];
  if (!m) return { mode: "demo", asOf: 0, items: [], missing: NOTHING_MISSING, historyFrom: null, assumptions: null };
  const t0 = Date.parse(m.startedAt);
  const clock = t0 + snapshot.tMs;
  const items = [...stepItems(m, snapshot, t0), ...ambientItems(snapshot, clock), ...lobbyItems(m, snapshot.tMs, t0)];
  const queues = flowItemsAt(clock);
  for (let i = 0; i < queues.length; i++) items.push(queues[i]);
  return { mode: "demo", asOf: clock, items, missing: NOTHING_MISSING, historyFrom: clock - DEMO_HISTORY_MS, assumptions: null };
}
