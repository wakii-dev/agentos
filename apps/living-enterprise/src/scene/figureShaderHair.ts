/**
 * Where a head of hair ends, once for both of its forms: the hair's own mesh near by (figureLook.ts `hairShell`) and the
 * hair painted on the scalp further off (figureShader.ts `hairMask`, a little inside the mesh's edge so the mesh covers
 * it). The edge is an angle down from the crown, by how far round the head from the forehead (phi 0) to the nape (±π).
 *
 * Not a ruler-straight bowl (review 2026-11-08): the temples recede a little unless a fringe covers them, short hair
 * has sideburns, a fringe is swept towards the parting and ends in uneven locks, and the whole edge wanders at three
 * scales, so it breaks up into strands rather than reading as the rim of a helmet.
 */
import type { HairStyle } from "./figureShader";

/** The plain hairline: [phi, angle from the crown], both in radians, eased between. */
const HAIRLINE: readonly (readonly [number, number])[] = [[0, 0.88], [0.5, 0.86], [0.95, 1.0], [1.3, 1.36], [1.62, 1.4], [2.05, 1.72], [2.6, 2.02], [Math.PI, 2.1]];
/** How far the edge wanders (rad) at each scale, and its frequency round the head. */
const WANDER: readonly (readonly [amp: number, freq: number, partShift: number])[] = [[0.03, 3, 1], [0.018, 7, 1.3], [0.012, 17, 2.1]];
/** A fringe's length (rad down from the hairline), its sweep towards the parting, and its uneven locks. */
const FRINGE = { length: 0.36, sweep: 0.2, locks: 0.13, lockFreq: 13 } as const;
/** The temples' recession where no fringe covers them: depth (rad), centre and width round the head. */
const TEMPLE = { depth: 0.07, at: 0.72, width: 0.2 } as const;
/** Short sideburns in front of the ears on short hair: how far they come down (rad), where round the head, how wide. */
const SIDEBURN = { depth: 0.16, at: 1.36, width: 0.08 } as const;

const smooth = (a: number, b: number, v: number) => { const u = Math.min(1, Math.max(0, (v - a) / (b - a))); return u * u * (3 - 2 * u); };

function hairlineAt(a: number): number {
  for (let i = 1; i < HAIRLINE.length; i++) {
    const [p0, t0] = HAIRLINE[i - 1];
    const [p1, t1] = HAIRLINE[i];
    if (a <= p1) { const u = (a - p0) / (p1 - p0); return t0 + (t1 - t0) * u * u * (3 - 2 * u); }
  }
  return HAIRLINE[HAIRLINE.length - 1][1];
}

/** PURE: the hair's edge (rad from the crown) at `phi` round the head, for a style; the same curve the shader draws. */
export function hairEdge(phi: number, style: HairStyle): number {
  const [long, part, , fringe] = style;
  const a = Math.abs(phi);
  const front = 1 - smooth(0.35, 1.1, a);
  let line = hairlineAt(a) + part * 0.2 * Math.sin(phi) * (1 - smooth(0.5, 1.6, a)) + long * 0.26 * smooth(1.1, 2.0, a);
  line += fringe * (FRINGE.length + FRINGE.sweep * part * Math.sin(phi) + FRINGE.locks * Math.sin(phi * FRINGE.lockFreq + 2 * part)) * front;
  line -= (1 - fringe) * TEMPLE.depth * Math.exp(-(((a - TEMPLE.at) / TEMPLE.width) ** 2));
  line += (1 - long) * SIDEBURN.depth * Math.exp(-(((a - SIDEBURN.at) / SIDEBURN.width) ** 2));
  for (const [amp, freq, shift] of WANDER) line += amp * Math.sin(phi * freq + shift * part);
  return line;
}

const f = (v: number) => (Number.isInteger(v) ? v.toFixed(1) : String(v));

/** `hairEdge(phi)` in GLSL, for the style in `uHairStyle` (x long, y part, z volume, w fringe). */
export const HAIR_EDGE_GLSL = /* glsl */ `
const float HAIR_P[${HAIRLINE.length}] = float[](${HAIRLINE.map(([p]) => f(p)).join(", ")});
const float HAIR_T[${HAIRLINE.length}] = float[](${HAIRLINE.map(([, t]) => f(t)).join(", ")});
float hairlineAt(float a) {
  for (int i = 1; i < ${HAIRLINE.length}; i++) {
    if (a <= HAIR_P[i]) { float u = (a - HAIR_P[i - 1]) / (HAIR_P[i] - HAIR_P[i - 1]); return mix(HAIR_T[i - 1], HAIR_T[i], u * u * (3.0 - 2.0 * u)); }
  }
  return HAIR_T[${HAIRLINE.length - 1}];
}
float hairEdge(float phi) {
  float a = abs(phi);
  float part = uHairStyle.y;
  float front = 1.0 - smoothstep(0.35, 1.1, a);
  float line = hairlineAt(a) + part * 0.2 * sin(phi) * (1.0 - smoothstep(0.5, 1.6, a)) + uHairStyle.x * 0.26 * smoothstep(1.1, 2.0, a);
  line += uHairStyle.w * (${f(FRINGE.length)} + ${f(FRINGE.sweep)} * part * sin(phi) + ${f(FRINGE.locks)} * sin(phi * ${f(FRINGE.lockFreq)} + 2.0 * part)) * front;
  float t = (a - ${f(TEMPLE.at)}) / ${f(TEMPLE.width)};
  line -= (1.0 - uHairStyle.w) * ${f(TEMPLE.depth)} * exp(-t * t);
  float sb = (a - ${f(SIDEBURN.at)}) / ${f(SIDEBURN.width)};
  line += (1.0 - uHairStyle.x) * ${f(SIDEBURN.depth)} * exp(-sb * sb);
  ${WANDER.map(([amp, freq, shift]) => `line += ${f(amp)} * sin(phi * ${f(freq)} + ${f(shift)} * part);`).join("\n  ")}
  return line;
}
`;
