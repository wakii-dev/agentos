/**
 * Team pods: one person at the head of a group of digital workers. The pod is read from the data
 * (`supervisorId` on each digital worker) and its footprint from where the desks actually are, so a
 * re-laid floor changes the pods with it. Pure: no three.js scene, no store beyond the selector.
 *
 * A pod's marker covers the lead and the members seated near the lead (`POD_REACH_M`). A member
 * seated elsewhere still counts for the banner and still belongs to the lead; it just does not
 * stretch the rug across the floor.
 */
import { useMemo } from "react";
import type { Department, HumanColleague, Worker } from "@/domain/types";
import { useStore, type AppState } from "@/engine/store";
import { fromSeat, type P2, type Seated } from "./floorplan";
import { buildPods as groupPods, POD_REACH_M } from "@/demo/pods";
import { isHuman, peopleOf, usePeople, type Person } from "./people";

/** Members seated further than this from their lead do not stretch the pod's footprint. One value for the
 * roster and the scene (src/demo/pods.ts, which the layout is tested against). */
export { POD_REACH_M };
/** Rug margin around the outermost desk. */
export const POD_PAD_M = 0.7;
/** Banner height: just over the team's heads and their progress bars (round 3: at 3.35 m it floated in the sky from a high camera). */
export const BANNER_Y = 2.75;
const FALLBACK_COLOR = "#94a3b8";

export interface PodRect { x: number; z: number; w: number; d: number }

export interface Pod {
  /** The lead's id. */
  id: string;
  lead: HumanColleague;
  /** Every digital worker who reports to the lead, wherever they sit. */
  members: Worker[];
  /** The lead's department colour. */
  color: string;
  rect: PodRect;
  /** The lead's seat. */
  head: P2;
  /** World height of the pod's floor (the lead's walking surface). */
  floorY: number;
  /** Where the banner hangs: over the middle of the rug, over the team's heads on their floor. */
  banner: [number, number, number];
}

/** A desk and its chair, seat-local: x across, z ahead (the screen stands at 0.965, the desk ends near 1.15). */
const DESK_FOOTPRINT: P2[] = [[-0.8, -0.5], [0.8, -0.5], [0.8, 1.25], [-0.8, 1.25]];

function footprint(p: Seated): P2[] {
  return DESK_FOOTPRINT.map(([x, z]) => fromSeat(p, x, z));
}

/** The scene's pods: the roster's grouping (src/demo/pods.ts) plus where each sits and how it is drawn. */
export function buildPods(people: Person[], departments: Department[]): Pod[] {
  const colors = new Map(departments.map((d) => [d.id, d.color]));
  const workers = people.filter((p): p is Worker => !isHuman(p));
  const humans = people.filter(isHuman);
  const byId = new Map(people.map((p) => [p.id, p]));
  return groupPods(workers, humans).flatMap((g) => {
    const lead = byId.get(g.headId);
    if (!lead || !isHuman(lead)) return [];
    const members = g.memberIds.map((id) => byId.get(id)).filter((p): p is Worker => !!p && !isHuman(p));
    const head: P2 = [lead.workstation.position[0], lead.workstation.position[2]];
    const near = members.filter((m) => Math.hypot(m.workstation.position[0] - head[0], m.workstation.position[2] - head[1]) <= POD_REACH_M);
    const corners = [lead, ...near].flatMap(footprint);
    const minX = Math.min(...corners.map((c) => c[0])) - POD_PAD_M;
    const maxX = Math.max(...corners.map((c) => c[0])) + POD_PAD_M;
    const minZ = Math.min(...corners.map((c) => c[1])) - POD_PAD_M;
    const maxZ = Math.max(...corners.map((c) => c[1])) + POD_PAD_M;
    const rect: PodRect = { x: (minX + maxX) / 2, z: (minZ + maxZ) / 2, w: maxX - minX, d: maxZ - minZ };
    // Over the team's heads on the team's own floor (Stage 6B: three floors).
    const y0 = lead.workstation.position[1] ?? 0;
    return [{ id: lead.id, lead, members, color: colors.get(lead.department) ?? FALLBACK_COLOR, rect, head, floorY: y0, banner: [rect.x, y0 + BANNER_Y, rect.z] as [number, number, number] }];
  });
}

export function rectsOverlap(a: PodRect, b: PodRect, gap = 0): boolean {
  return Math.abs(a.x - b.x) < (a.w + b.w) / 2 + gap && Math.abs(a.z - b.z) < (a.d + b.d) / 2 + gap;
}

const memo = new WeakMap<Person[], { departments: Department[]; pods: Pod[] }>();

/** Pods for the current roster, the same array while the roster is unchanged. */
export function podsOf(s: Pick<AppState, "workers" | "humans" | "departments">): Pod[] {
  const people = peopleOf(s);
  const hit = memo.get(people);
  if (hit && hit.departments === s.departments) return hit.pods;
  const pods = buildPods(people, s.departments);
  memo.set(people, { departments: s.departments, pods });
  return pods;
}

export function usePods(): Pod[] {
  const people = usePeople();
  const departments = useStore((s) => s.departments);
  return useMemo(() => buildPods(people, departments), [people, departments]);
}
