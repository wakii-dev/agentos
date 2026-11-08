/**
 * The size and place of the LED hologram over a digital worker's head (R6-3), as a function of the
 * camera's distance: about 6 cm and a hand's width over the head close up, growing slowly
 * with distance so it still reads from the executive overview, never looming. A faint thread of light
 * joins it to the head. Shared by the emblems themselves (KindBadges.tsx) and the name tags
 * (NameplateProjector.tsx), which sit above the emblem rather than through it.
 */

/** World size per metre of distance (about 16 px at 30 m on a 900 px tall, 48° view), within bounds. */
const PER_METRE = 0.012;
/**
 * Close up: a small hologram, about 6 cm across (Stage 6B r2: in first person the visitor stands
 * 1.6 m from a head, where 0.18 m filled an eighth of the screen). Constant up to 5 m, then it grows.
 */
const MIN_M = 0.06;
const MAX_M = 0.5;
/** Top of the head above its centre, where the thread starts. */
export const HEAD_TOP_M = 0.12;
/** Gap from the top of the head to the emblem's lower edge: about 7 cm close up, a little more far away. */
const GAP_PER_METRE = 0.005;
const GAP_MIN_M = 0.07;

export function emblemSize(distance: number): number {
  return Math.min(MAX_M, Math.max(MIN_M, distance * PER_METRE));
}

/**
 * Calm by default (owner 2026-11-07: a wall of repeated icons over the desks looked cluttered): the
 * hologram shows on the people near the camera and on whoever the visitor or the story is on
 * (hovered, selected, followed, handing work over). Further away the floor halo says who is digital.
 */
export const EMBLEM_NEAR_M = 7;
export function emblemShown(distance: number, wanted: boolean): boolean {
  return wanted || distance <= EMBLEM_NEAR_M;
}

export function stemLength(distance: number): number {
  return Math.max(GAP_MIN_M, distance * GAP_PER_METRE);
}

/**
 * The kind halo at the feet marks only the person the visitor or the story is on (hovered, selected,
 * followed, handing work over, or a handoff landing on them). Gate 6B blind review: a ring under every
 * desk read as clutter; who is digital reads from the figure and its emblem.
 */
export function haloShown(wanted: boolean, landing: boolean): boolean {
  return wanted || landing;
}

/** Height of the emblem's top edge above the head's centre, for a camera this far away. */
export function emblemTop(distance: number, scale = 1): number {
  return HEAD_TOP_M + stemLength(distance) + emblemSize(distance) * scale;
}
