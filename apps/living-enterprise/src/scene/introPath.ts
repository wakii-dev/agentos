/**
 * Cinematic intro camera path (~18 s): wide city → approach the HQ tower and its lit office floors
 * (the signs read in the closing frames of the approach) → through the ground floor's glass
 * (~11.7 s) → low sweep across the ground floor → up the atrium past floor 1 → the executive overview.
 * The building's slabs, stair and lift are drawn, so the path keeps clear of all of them (tested).
 *
 * Smoothness: the path is a centripetal Catmull-Rom through the keyframes, travelled by ARC LENGTH,
 * and the distance covered over time is a monotone cubic (PCHIP) through the keyframes' times with
 * zero speed at both ends. So the camera passes each key at its time, never jumps in speed at a key
 * (the old version split the curve into equal parameter spans, so speed changed abruptly wherever
 * two segments of different length met), starts from rest and settles into the overview at rest,
 * where the orbit rig takes over without a jolt.
 */
import * as THREE from "three";
import type { Vec3 } from "@/domain/types";
import { PRESET_POSE } from "@/engine/presets";
import { ATRIUM, FLIGHTS, FLIGHT_W, LIFT } from "./building/plan";

export const INTRO_DURATION = 18;

/** Half-width of the gap in the front facade's fins the camera flies through (IntroExterior leaves it free). */
export const ENTRY_CLEAR = 4;

interface Key { t: number; pos: Vec3; tgt: Vec3 }

const OVERVIEW = PRESET_POSE["executive-overview"];

/**
 * The column the camera rises through: inside the atrium (open through floors 1 and 2), between the
 * stair's upper flight and the atrium's far edge (the glass lift stands beside it). Floor 1's slab
 * is drawn, so any other way up would cut through it.
 */
const STAIR_EDGE = Math.max(...FLIGHTS.map((f) => f.x + FLIGHT_W / 2));
export const RISE_X = (STAIR_EDGE + Math.min(ATRIUM.maxX, LIFT.minX)) / 2;
export const RISE_Z = (ATRIUM.minZ + ATRIUM.maxZ) / 2;

export const INTRO_KEYS: readonly Key[] = [
  // Opens wide over the city on the river, Landmark 81 and Bitexco in shot, then closes on the HQ.
  { t: 0, pos: [-560, 112, 1000], tgt: [240, 70, -1500] },
  { t: 6, pos: [-130, 92, 300], tgt: [0, 40, 0] },
  // The office band and its signs fill the frame before the camera dives to the entrance.
  { t: 9.2, pos: [3, 12.5, 66], tgt: [0, 11, 0] },
  { t: 11.7, pos: [0, 2.4, 13], tgt: [0, 1.5, -8] },
  // Low sweep across the ground floor on the side away from the stair, behind the lift.
  { t: 13.9, pos: [8, 3.0, 0], tgt: [-8, 1.1, -7] },
  // Into the atrium from behind, then straight up it past floor 1, looking back over each floor.
  { t: 15.2, pos: [RISE_X, 3.0, RISE_Z - 3.2], tgt: [-2, 3.2, -8] },
  { t: 16.3, pos: [RISE_X, 6.9, RISE_Z - 0.9], tgt: [-1, 6.6, -6] },
  { t: 17.1, pos: [RISE_X - 0.4, 10.4, RISE_Z + 0.9], tgt: [0, 9.8, -4] },
  { t: INTRO_DURATION, pos: OVERVIEW.position, tgt: OVERVIEW.target },
];

const DIVISIONS = 4000;

/** A curve through `points`, plus the arc-length fraction at each point. */
function arcCurve(points: THREE.Vector3[]): { curve: THREE.CatmullRomCurve3; at: number[] } {
  const curve = new THREE.CatmullRomCurve3(points, false, "centripetal", 0.5);
  curve.arcLengthDivisions = DIVISIONS;
  const lengths = curve.getLengths(DIVISIONS);
  const total = lengths[DIVISIONS] || 1;
  const n = points.length - 1;
  return { curve, at: points.map((_, i) => lengths[Math.round((i / n) * DIVISIONS)] / total) };
}

/**
 * Monotone cubic (Fritsch–Carlson) through (xs[i], ys[i]) with zero slope at both ends; ys must
 * be non-decreasing. Returns y(x), clamped to the ends.
 */
export function pchip(xs: readonly number[], ys: readonly number[]): (x: number) => number {
  const n = xs.length;
  const h = xs.slice(1).map((x, i) => x - xs[i]);
  const d = h.map((hi, i) => (ys[i + 1] - ys[i]) / hi);
  const m = new Array<number>(n).fill(0);
  for (let i = 1; i < n - 1; i++) {
    if (d[i - 1] * d[i] <= 0) continue;
    const w1 = 2 * h[i] + h[i - 1];
    const w2 = h[i] + 2 * h[i - 1];
    m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i]);
  }
  return (x: number) => {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[n - 1]) return ys[n - 1];
    let i = 0;
    while (i < n - 2 && x >= xs[i + 1]) i++;
    const t = (x - xs[i]) / h[i];
    const t2 = t * t;
    const t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * ys[i] + (t3 - 2 * t2 + t) * h[i] * m[i] + (-2 * t3 + 3 * t2) * ys[i + 1] + (t3 - t2) * h[i] * m[i + 1];
  };
}

const pos = arcCurve(INTRO_KEYS.map((k) => new THREE.Vector3(...k.pos)));
const tgt = arcCurve(INTRO_KEYS.map((k) => new THREE.Vector3(...k.tgt)));
const times = INTRO_KEYS.map((k) => k.t);
const posAt = pchip(times, pos.at);
const tgtAt = pchip(times, tgt.at);

/** Camera position + look-at target at `t` seconds. */
export function samplePath(t: number, outPos: THREE.Vector3, outTgt: THREE.Vector3): void {
  const tc = Math.min(INTRO_DURATION, Math.max(0, t));
  pos.curve.getPointAt(Math.min(1, Math.max(0, posAt(tc))), outPos);
  tgt.curve.getPointAt(Math.min(1, Math.max(0, tgtAt(tc))), outTgt);
}
