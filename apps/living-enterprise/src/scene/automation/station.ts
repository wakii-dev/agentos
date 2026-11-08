/**
 * An automation worker is a machine at its desk, not a person (KINDS, owner 2026-11-08: "chưa nhìn rõ sự
 * khác biệt giữa AI Worker, Automation Worker và Human"). This is the kind's behaviour, pure:
 *
 *   staysAtStation(p)            it never leaves its desk: no walk, meeting, visit or standing wait
 *   stepSpans(mission)           when each worker's own steps run (mission ms), for its progress ring
 *   runProgress(spans, id, tMs)  how far through its current run it is, 0..1 (null: nothing running)
 *   stationCycle(phase)          the stamp/scan/sort loop of its arm at a phase of the cycle
 *
 * The station's look is AutomationStations.tsx; the schedule (encounters.ts) asks `staysAtStation`
 * so work moves to and from it as packets.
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

/** The background work cycle an automation worker runs when no mission step is its own (engine/ambient.ts). */
export const RUN_CYCLE_MS = 24_000;

/**
 * How far through its run a worker is at `tMs`: its own step's share done, or, working outside any step
 * (the office's background work), the share of the current work cycle. Null when it is not running.
 */
export function runProgress(spans: Spans, id: string, tMs: number, working: boolean): number | null {
  for (const [a, b] of spans.get(id) ?? []) if (tMs >= a && tMs < b) return b > a ? (tMs - a) / (b - a) : 1;
  if (!working) return null;
  return (((tMs % RUN_CYCLE_MS) + RUN_CYCLE_MS) % RUN_CYCLE_MS) / RUN_CYCLE_MS;
}

/** One stamp/scan/sort cycle, in real seconds at the default playback: the arm's rhythm. */
export const CYCLE_S = 1.6;

export interface ArmPose {
  /** Arm pitch down from level, radians: raised to scan, down to stamp. */
  pitch: number;
  /** Arm swing, radians: to the in-tray side, then to the out-tray side (sort). */
  yaw: number;
  /** 0..1: the stamp is pressed (its light flashes). */
  press: number;
}

const ease = (u: number) => { const x = Math.max(0, Math.min(1, u)); return x * x * (3 - 2 * x); };
/** Raised: the stamp clears the desk by ~15 cm. Down: it lands on the page at the desk's front edge (stationGeometry.ts). */
export const ARM_UP = 0.15;
export const ARM_DOWN = 0.875;
export const ARM_SWING = 0.42;

/**
 * PURE: the arm at `phase` (cycles, any real number): pick up on the in-tray side, scan on the way over,
 * stamp in the middle, sort to the out-tray side, then back. The same phase always gives the same pose.
 */
export function stationCycle(phase: number): ArmPose {
  const u = ((phase % 1) + 1) % 1;
  if (u < 0.25) return { pitch: ARM_UP, yaw: -ARM_SWING + ease(u / 0.25) * ARM_SWING, press: 0 };
  if (u < 0.4) { const k = ease((u - 0.25) / 0.15); return { pitch: ARM_UP + (ARM_DOWN - ARM_UP) * k, yaw: 0, press: k > 0.9 ? 1 : 0 }; }
  if (u < 0.55) { const k = ease((u - 0.4) / 0.15); return { pitch: ARM_DOWN - (ARM_DOWN - ARM_UP) * k, yaw: 0, press: k < 0.2 ? 1 : 0 }; }
  if (u < 0.8) return { pitch: ARM_UP, yaw: ease((u - 0.55) / 0.25) * ARM_SWING, press: 0 };
  return { pitch: ARM_UP, yaw: ARM_SWING - ease((u - 0.8) / 0.2) * 2 * ARM_SWING, press: 0 };
}

/** Parked: arm folded up and centred, as a machine at rest. */
export const ARM_PARKED: ArmPose = { pitch: -0.25, yaw: 0, press: 0 };
