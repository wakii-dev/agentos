/**
 * Where a person's head and feet are RIGHT NOW: at the desk, rising, walking, standing to talk. One
 * answer for every marker that must stay on its owner (kind emblem, foot halo, name tag, speech
 * bubble, follow marker), so none of them can disagree with the figure. Pure over the store state.
 */
import type { AppState } from "@/engine/store";
import { floorOf, type FloorIndex } from "@/engine/levels";
import { useWalk, type ViewMode } from "@/engine/walkStore";
import { HEAD_Y } from "./anchors";
import { pelvisY } from "./avatarRig";
import { poseNow, type WorkerPose } from "./encounters";
import { seatedHeadZ } from "./figureProfile";
import type { P2 } from "./floorplan";
import type { Person } from "./people";

export interface LiveAnchor {
  /** Head centre, world. */
  head: [number, number, number];
  /** Where the figure stands or sits, plan view. */
  feet: P2;
  pose: WorkerPose | null;
}

export function liveAnchor(s: AppState, p: Person): LiveAnchor {
  const pose = poseNow(s, p.id);
  const fx = pose ? pose.x : p.workstation.position[0];
  const fz = pose ? pose.z : p.workstation.position[2];
  const yaw = pose ? pose.yaw : p.workstation.rotationY;
  // Seated, the head leans forward of the chair (as far as the drawn figure's does); standing, it is over the feet and higher.
  const lean = seatedHeadZ() * (1 - (pose?.stand ?? 0));
  const rise = pose ? pelvisY(pose.stand) - pelvisY(0) : 0;
  // A desk's height is its floor's (levels.ts): the head is that far up as well.
  const floor = p.workstation.position[1] ?? 0;
  return { head: [fx + Math.sin(yaw) * lean, floor + HEAD_Y[p.look.build] + rise, fz + Math.cos(yaw) * lean], feet: [fx, fz], pose };
}

/**
 * Whether a person's floor is out of view, so nothing of theirs (tag, emblem, card) may be drawn:
 * a floor above the one in focus is cut away; walking, only the visitor's own floor is in sight
 * (the slabs hide the others from the 3D view, and a DOM tag is not hidden by a slab).
 */
export function floorHidden(p: Person, view: { mode: ViewMode; viewFloor: FloorIndex | null } = useWalk.getState()): boolean {
  if (view.viewFloor === null) return false;
  const floor = floorOf(p.workstation.position[1] ?? 0);
  return view.mode === "walk" ? floor !== view.viewFloor : floor > view.viewFloor;
}

/**
 * People whose markers stay up even when a column stands in the way: the user asked for them, a
 * stream runs to or from them, the camera follows them, or they are on their feet (the columns
 * then fade for them: occluders.ts). Everyone else's markers hide with the figure.
 */
export function markerExempt(s: Pick<AppState, "selectedWorkerId" | "hoveredWorkerId">, id: string, pose: WorkerPose | null, streamed: boolean, subject: string | null): boolean {
  return id === s.selectedWorkerId || id === s.hoveredWorkerId || id === subject || streamed || (pose !== null && pose.activity !== "desk");
}
