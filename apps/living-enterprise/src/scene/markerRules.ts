/**
 * Where a marker may be drawn (round 3, S9): a ring, a pool or a spotlight marks a person, so it is
 * drawn either at the person's live position (liveAnchor) or at their desk while they are actually
 * sitting there. Never on an empty chair. Pure, so the rule is tested over every mission
 * (markerRules.test.ts) instead of judged from screenshots.
 */
import type { AppState } from "@/engine/store";
import { isAway } from "./cameraShots";
import { poseNow, type WorkerPose } from "./encounters";
import { liveAnchor } from "./liveAnchor";
import type { P2 } from "./floorplan";
import type { Person } from "./people";
import { inStream, landingAt } from "./streams";

/** No marker may sit further than this from the live position of the person it marks. */
export const MARKER_MAX_OFFSET_M = 0.6;

/** A desk-anchored marker (floor ring, light pool) shows only while its owner is at the desk. */
export function deskMarkerShown(p: Person, pose: WorkerPose | null): boolean {
  return pose === null || !isAway(p, pose);
}

/** The same rule, read from the store. */
export function occupantAway(s: AppState, p: Person): boolean {
  return !deskMarkerShown(p, poseNow(s, p.id));
}

/** Where a person-following floor marker goes this frame: under the figure, wherever it is. */
export function markerFeet(s: AppState, p: Person): P2 {
  return liveAnchor(s, p).feet;
}

/**
 * Is this person in focus or in the story right now: hovered, selected, followed by the camera, in a
 * work stream, or receiving a handoff? Only they carry a floor ring (Gate 6B blind review: a ring
 * under every desk read as clutter). The kind halo (KindBadges) and the lead's ring (PodMarkers) both read it.
 */
export function inFocus(s: AppState, id: string, followedId: string | null): boolean {
  return id === s.hoveredWorkerId || id === s.selectedWorkerId || id === followedId || inStream(s, id) || landingAt(s, id) > 0;
}
