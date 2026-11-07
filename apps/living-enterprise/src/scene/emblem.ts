/**
 * The size and place of the LED hologram over a digital worker's head (R6-3), as a function of the
 * camera's distance: about 0.18 m and about a quarter metre over the head close up, growing slowly
 * with distance so it still reads from the executive overview, never looming. A faint thread of light
 * joins it to the head. Shared by the emblems themselves (KindBadges.tsx) and the name tags
 * (NameplateProjector.tsx), which sit above the emblem rather than through it.
 */

/** World size per metre of distance (about 16 px at 30 m on a 900 px tall, 48° view), within bounds. */
const PER_METRE = 0.012;
/** Close up: a small hologram, about 0.18 m across. */
const MIN_M = 0.18;
const MAX_M = 0.5;
/** Top of the head above its centre, where the thread starts. */
export const HEAD_TOP_M = 0.12;
/** Gap from the top of the head to the emblem's lower edge: about 0.16 m close up, a little more far away. */
const GAP_PER_METRE = 0.005;
const GAP_MIN_M = 0.16;

export function emblemSize(distance: number): number {
  return Math.min(MAX_M, Math.max(MIN_M, distance * PER_METRE));
}

export function stemLength(distance: number): number {
  return Math.max(GAP_MIN_M, distance * GAP_PER_METRE);
}

/** Height of the emblem's top edge above the head's centre, for a camera this far away. */
export function emblemTop(distance: number, scale = 1): number {
  return HEAD_TOP_M + stemLength(distance) + emblemSize(distance) * scale;
}
