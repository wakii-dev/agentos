/**
 * Team pods: one person and the digital workers they lead, derived from `Worker.supervisorId`. The
 * desks are laid out so a pod reads as one team (src/demo/pods.test.ts); this module only names the
 * pod, so the scene (marker, banner) and the UI never recompute who leads whom.
 *
 * Demo Mode only. A roster without `supervisorId` (Live Mode) has no pods: `podOf` answers `null`.
 */
import type { HumanColleague, Worker } from "@/domain/types";
import { DEMO_HUMANS } from "./humans";
import { DEMO_WORKERS } from "./workers";

export interface Pod {
  readonly headId: string;
  /** The digital workers the head leads, in roster order. */
  readonly memberIds: readonly string[];
  /** Mean of the head's and the members' desks: `[x, z]` in scene metres. Where a marker belongs. */
  readonly centre: readonly [number, number];
}

type PodWorker = Pick<Worker, "id" | "supervisorId" | "workstation">;
type PodHead = Pick<HumanColleague, "id" | "workstation">;

/** Pods of a roster, in the order of its people. A person who leads nobody has no pod. */
export function buildPods(workers: readonly PodWorker[], people: readonly PodHead[]): Pod[] {
  // No people on the floor (Live Mode, or the moment the mode switches before the live roster lands)
  // means no pods — a demo `supervisorId` left on a worker is not a data error then.
  if (people.length === 0) return [];
  const known = new Set(people.map((p) => p.id));
  for (const w of workers) {
    if (w.supervisorId !== undefined && !known.has(w.supervisorId)) {
      throw new Error(`pods: worker "${w.id}" is supervised by "${w.supervisorId}", who is not on the floor`);
    }
  }
  const pods: Pod[] = [];
  for (const head of people) {
    const members = workers.filter((w) => w.supervisorId === head.id);
    if (members.length === 0) continue;
    const desks = [head, ...members].map((p) => p.workstation.position);
    pods.push({
      headId: head.id,
      memberIds: members.map((w) => w.id),
      centre: [desks.reduce((a, d) => a + d[0], 0) / desks.length, desks.reduce((a, d) => a + d[2], 0) / desks.length],
    });
  }
  return pods;
}

/**
 * A digital worker's desk sits at most this far (plan metres) from the desk of the person it follows:
 * the farthest seat of the formation (src/demo/layout.ts, pod of 8, second row outer seat) is 5.7 m.
 * The one value: the scene's pod footprint (src/scene/pods.ts) reads it from here.
 */
export const POD_REACH_M = 6;

export const DEMO_PODS: readonly Pod[] = buildPods(DEMO_WORKERS, DEMO_HUMANS);

/** The pod a person belongs to, as its head or as one of its members; `null` when they are in none. */
export function podOf(id: string, pods: readonly Pod[] = DEMO_PODS): Pod | null {
  return pods.find((p) => p.headId === id || p.memberIds.includes(id)) ?? null;
}
