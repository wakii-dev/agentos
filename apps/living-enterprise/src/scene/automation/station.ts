/**
 * An automation worker keeps to its seat. It is drawn as a person on its chair in the DW uniform, like every
 * digital worker (owner design sheet 2026-11-08; this replaced the machine station of KINDS), and what sets it
 * apart is behaviour, pure:
 *
 *   staysAtStation(p)            it never leaves its desk: no walk, meeting, visit or standing wait
 *   stepSpans(mission)           when each worker's own steps run (mission ms)
 *   runProgress(spans, id, tMs)  how far through its own current step it is, 0..1 (null: no step of its own runs)
 *
 * The schedule (encounters.ts) asks `staysAtStation`, so work moves to and from it as packets. How far a digital
 * worker's work has come is the bar over its head (progressBar/), filled from `runProgress`.
 */
import type { Mission } from "@/domain/types";

/** Does this seat's kind ever leave it? Automation workers never do; AI workers and people do. */
export function staysAtStation(p: object): boolean {
  return "kind" in p && p.kind === "automation";
}

export type Spans = ReadonlyMap<string, readonly (readonly [number, number])[]>;

const spansMemo = new WeakMap<Mission, Spans>();

/** Every worker's own steps, start to end (a step never closed runs to the mission's end). Memoised per mission. */
export function stepSpans(mission: Mission): Spans {
  const hit = spansMemo.get(mission);
  if (hit) return hit;
  const owner = new Map(mission.steps.map((s) => [s.id, s.workerId]));
  const open = new Map<string, number>();
  const out = new Map<string, [number, number][]>();
  const close = (stepId: string, t: number) => {
    const w = owner.get(stepId);
    const a = open.get(stepId);
    if (!w || a === undefined) return;
    const list = out.get(w) ?? [];
    list.push([a, t]);
    out.set(w, list);
    open.delete(stepId);
  };
  for (const e of mission.events) {
    if (e.type === "step.started" || e.type === "step.retried") open.set(e.stepId, e.t);
    if (e.type === "step.completed" || e.type === "step.failed") close(e.stepId, e.t);
  }
  for (const stepId of [...open.keys()]) close(stepId, mission.durationMs);
  spansMemo.set(mission, out);
  return out;
}

/**
 * How far through its own step a worker is at `tMs`: the share of that step's span done. Null when no step of its
 * own runs then (it may still be at work, on the office's background work, engine/ambient.ts, whose length is not a
 * step of the mission): nothing is made up for it, the bar then says "working" without a share.
 */
export function runProgress(spans: Spans, id: string, tMs: number): number | null {
  for (const [a, b] of spans.get(id) ?? []) if (tMs >= a && tMs < b) return b > a ? (tMs - a) / (b - a) : 1;
  return null;
}
