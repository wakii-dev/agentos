/**
 * Who the walker is looking at, pure: of the colleagues on the walker's floor within reach (4 m), the
 * one nearest the centre of view (the reticle), inside a narrow cone; a nearer person wins a close
 * call. Head positions are world metres; the eye's heading and pitch are the camera's.
 */
export const REACH_M = 4;
/** Half-angle of the cone round the reticle, horizontally and vertically. */
export const CONE_RAD = (16 * Math.PI) / 180;
const CONE_V_RAD = (24 * Math.PI) / 180;
/** Metres of distance worth one radian of offset in the score. */
const DIST_WEIGHT = 0.06;

export interface Candidate { id: string; head: readonly [number, number, number]; floor: number }

/** Score bonus (radians) for the colleague one has just walked up to: E then talks to them, not their neighbour. */
const PREFER_RAD = (10 * Math.PI) / 180;

/** How a colleague sits relative to the reticle: heading and pitch offsets (radians) and plan distance (m). */
export interface Offset { id: string; h: number; v: number; plan: number }

/** The offsets of the `n` nearest colleagues on the floor (DEV report for the browser lane). */
export function offsetsOf(eye: readonly [number, number, number], yaw: number, pitch: number, floor: number, people: readonly Candidate[], n = 3): Offset[] {
  const out: Offset[] = [];
  for (const p of people) {
    if (p.floor !== floor) continue;
    const dx = p.head[0] - eye[0];
    const dz = p.head[2] - eye[2];
    const plan = Math.hypot(dx, dz);
    const bearing = Math.atan2(dx, dz);
    const h = Math.atan2(Math.sin(bearing - yaw), Math.cos(bearing - yaw));
    out.push({ id: p.id, h, v: Math.atan2(p.head[1] - eye[1], plan) - pitch, plan });
  }
  return out.sort((a, b) => a.plan - b.plan).slice(0, n);
}

export function pickTarget(eye: readonly [number, number, number], yaw: number, pitch: number, floor: number, people: readonly Candidate[], prefer: string | null = null): string | null {
  let best: string | null = null;
  let bestScore = Infinity;
  for (const p of people) {
    if (p.floor !== floor) continue;
    const dx = p.head[0] - eye[0];
    const dz = p.head[2] - eye[2];
    const plan = Math.hypot(dx, dz);
    if (plan > REACH_M || plan < 0.15) continue;
    const bearing = Math.atan2(dx, dz);
    const h = Math.abs(Math.atan2(Math.sin(bearing - yaw), Math.cos(bearing - yaw)));
    if (h > CONE_RAD) continue;
    const v = Math.abs(Math.atan2(p.head[1] - eye[1], plan) - pitch);
    if (v > CONE_V_RAD) continue;
    const score = h + v * 0.5 + plan * DIST_WEIGHT - (p.id === prefer ? PREFER_RAD : 0);
    if (score < bestScore) { bestScore = score; best = p.id; }
  }
  return best;
}
