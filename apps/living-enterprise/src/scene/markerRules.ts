/**
 * Where a marker may be drawn (round 3, S9): a pool of light or a progress bar marks a person, so it is
 * drawn either at the person's live position (liveAnchor) or at their desk while they are actually
 * sitting there. Never on an empty chair. No ring is drawn on any floor (owner 2026-11-08). Pure, so the
 * rule is tested over every mission (markerRules.test.ts) instead of judged from screenshots.
 */
import type { AppState } from "@/engine/store";
import { isAway } from "./cameraShots";
import { poseNow, type WorkerPose } from "./encounters";
import { liveAnchor } from "./liveAnchor";
import type { P2 } from "./floorplan";
import type { Person } from "./people";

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
