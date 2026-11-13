/**
 * Where the Mission HUD may sit. Nameplates are projected from the camera and clamped to the
 * viewport edges, so no fixed corner is guaranteed free: the HUD has a few candidate slots and
 * moves away whenever a slot would cover an active worker. Pure, so the rule is testable.
 */
import { MARGIN, PODS_BAND_H, RAIL_W, TOP_BAND_BOTTOM } from "./layout";

export interface Rect { left: number; top: number; right: number; bottom: number }
export interface Size { width: number; height: number }

export type HudSlot = "bottom-left" | "bottom-right" | "top-right" | "top-left";
/** Left corners first: with a panel open, the right-hand slots land in the middle of the stage. */
export const SLOT_ORDER: readonly HudSlot[] = ["bottom-left", "top-left", "top-right", "bottom-right"];

/** Space a worker occupies below the plate anchored over their head (px, at overview distance). */
const BODY_BELOW_PLATE_MIN = 180;
const BODY_PLATE_RATIO = 4.5;
const BODY_SIDE_PAD = 24;
const BODY_TOP_PAD = 8;

/** A worker on screen: their nameplate plus the seated figure below it. */
export function workerObstacle(plate: Rect): Rect {
  const height = plate.bottom - plate.top;
  return {
    left: plate.left - BODY_SIDE_PAD,
    right: plate.right + BODY_SIDE_PAD,
    top: plate.top - BODY_TOP_PAD,
    bottom: plate.bottom + Math.max(BODY_BELOW_PLATE_MIN, height * BODY_PLATE_RATIO),
  };
}

export function slotRects(viewport: Size, hud: Size, insets: { right: number; bottom: number }): Record<HudSlot, Rect> {
  const leftX = MARGIN + RAIL_W + MARGIN;
  const rightX = viewport.width - insets.right - hud.width;
  const topY = TOP_BAND_BOTTOM + PODS_BAND_H + MARGIN;
  const bottomY = viewport.height - insets.bottom - hud.height;
  const at = (left: number, top: number): Rect => ({ left, top, right: left + hud.width, bottom: top + hud.height });
  return {
    "bottom-left": at(leftX, bottomY),
    "bottom-right": at(rightX, bottomY),
    "top-right": at(rightX, topY),
    "top-left": at(leftX, topY),
  };
}

export function overlapArea(a: Rect, b: Rect): number {
  const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
  const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
  return w > 0 && h > 0 ? w * h : 0;
}

function coveredArea(slot: Rect, obstacles: readonly Rect[]): number {
  return obstacles.reduce((sum, o) => sum + overlapArea(slot, o), 0);
}

/**
 * Keep the current slot while it is free (the HUD must not wander); otherwise take the first free
 * slot in preference order; if every slot is covered, take the one that covers the least.
 */
export function pickHudSlot(current: HudSlot, slots: Record<HudSlot, Rect>, obstacles: readonly Rect[]): HudSlot {
  if (coveredArea(slots[current], obstacles) === 0) return current;
  let best = current;
  let bestArea = Infinity;
  for (const slot of SLOT_ORDER) {
    const area = coveredArea(slots[slot], obstacles);
    if (area === 0) return slot;
    if (area < bestArea) { best = slot; bestArea = area; }
  }
  return best;
}
