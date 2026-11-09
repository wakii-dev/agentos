/**
 * Where a person's head and feet are RIGHT NOW: at the desk, rising, walking, standing to talk. One
 * answer for every marker that must stay on its owner (name tag, speech bubble, progress bar, follow
 * pool), so none of them can disagree with the figure. Pure over the store state.
 */
import type { AppState } from "@/engine/store";
import { floorOf, floorY, type FloorIndex } from "@/engine/levels";
import { HEAD_Y } from "./anchors";
import { currentFloorView, keepsZ, type FloorView } from "./building/floorView";
import { pelvisY } from "./avatarRig";
import { poseNow, type WorkerPose } from "./encounters";
import { seatedHeadZ } from "./figureProfile";
import { seatLift } from "./humanRigStanding";
import type { P2 } from "./floorplan";
import type { Person } from "./people";

export interface LiveAnchor {
  /** Head centre, world. */
  head: [number, number, number];
  /** Where the figure stands or sits, plan view. */
  feet: P2;
  /** The floor the figure is on, and the height of its walking surface: what a floor-level marker (the follow pool) stands on. */
  floor: FloorIndex;
  floorY: number;
  pose: WorkerPose | null;
}

/**
 * A person's floor and its walking-surface height: ONE answer for the figure's floor tag, every marker
 * that follows it (tag, bubble, bar, pool) and the floor-hiding rule, so none can sit or show on
 * another floor ("tầng nào ra tầng đó"). A desk's height is its floor's (levels.ts).
 */
export function personFloor(p: Pick<Person, "workstation">): { floor: FloorIndex; floorY: number } {
  const floor = floorOf(p.workstation.position[1] ?? 0);
  return { floor, floorY: floorY(floor) };
}

export function liveAnchor(s: AppState, p: Person): LiveAnchor {
  const pose = poseNow(s, p.id);
  const fx = pose ? pose.x : p.workstation.position[0];
  const fz = pose ? pose.z : p.workstation.position[2];
  const yaw = pose ? pose.yaw : p.workstation.rotationY;
  // Seated, the head leans forward of the chair (as far as the drawn figure's does); standing, it is over the feet and higher.
  const lean = seatedHeadZ() * (1 - (pose?.stand ?? 0));
  // Standing rises by the procedural figure's measure; sitting on a stool, by the stool's height over a desk chair's.
  const rise = (pose ? pelvisY(pose.stand) - pelvisY(0) : 0) + seatLift(pose) + (pose?.plinthY ?? 0);
  const { floor, floorY: y0 } = personFloor(p);
  return { head: [fx + Math.sin(yaw) * lean, y0 + HEAD_Y[p.look.build] + rise, fz + Math.cos(yaw) * lean], feet: [fx, fz], floor, floorY: y0, pose };
}

/**
 * Whether a person's floor is out of view, so nothing of theirs (tag, bubble, bar, card) may be drawn.
 * The same rule that seats the figure (Workstation.tsx): only a floor drawn in full has people on
 * show, and on a floor cut back along the section line only the desks behind it. A shell floor below
 * the one in view, or a floor lifted off above it, has no figure to mark, and a DOM tag is not
 * hidden by a slab. The floor in view comes from the building's one rule (`currentFloorView`), not
 * from the walk store alone: outside walk mode its `viewFloor` is null and the camera preset decides.
 */
export function floorHidden(p: Person, view: FloorView = currentFloorView()): boolean {
  const { floor } = personFloor(p);
  return view.show[floor] !== "full" || !keepsZ(view, floor, p.workstation.position[2]);
}

/**
 * People whose markers stay up even when a column stands in the way: the user asked for them, a
 * stream runs to or from them, the camera follows them, or they are on their feet (the columns
 * then fade for them: occluders.ts). Everyone else's markers hide with the figure.
 */
export function markerExempt(s: Pick<AppState, "selectedWorkerId" | "hoveredWorkerId">, id: string, pose: WorkerPose | null, streamed: boolean, subject: string | null): boolean {
  return id === s.selectedWorkerId || id === s.hoveredWorkerId || id === subject || streamed || (pose !== null && pose.activity !== "desk");
}
