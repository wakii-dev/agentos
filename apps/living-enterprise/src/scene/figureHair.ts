/**
 * The hair the rig builds for a person (figureLook.ts `detailsOf`): a shell shrink-wrapped to the head's own surface,
 * one shared geometry per style, coloured per person. Split out of figureLook.ts for its size budget (G5).
 */
import * as THREE from "three";
import type { BaseMesh } from "./figureLook";
import { hairEdge } from "./figureShaderHair";

export interface HairShape { long: boolean; part: number; volume: number; /** A fringe over the forehead: the hairline comes down at the front. */ fringe: number }

const smooth = (a: number, b: number, v: number) => { const u = Math.max(0, Math.min(1, (v - a) / (b - a))); return u * u * (3 - 2 * u); };

/** Strand clusters round the head, and how deep the groove between two clusters is (m, by volume). */
const CLUMPS = 13;
const CLUMP_DEPTH_M = 0.007;

/**
 * Hair shrink-wrapped to the head it sits on: rings from the crown down to its edge (figureShaderHair.ts `hairEdge`:
 * broken, swept, never a bowl), each point lifted off that direction's actual skin, tucked back under at the edge. No
 * scalp can show. The strands gather into clusters round the head: each a little raised, the groove between two of
 * them a little lower and darker, with a sheen across the crown that breaks over them, so it reads as hair and not as
 * a helmet.
 */
function hairShell(base: BaseMesh, style: HairShape): { position: Float32Array; shade: Float32Array; strand: Float32Array; index: number[] } {
  const RINGS = 16;
  const SEGS = 64;
  const { x: cx, y: cy, z: cz } = base.head;
  const position = new Float32Array((RINGS + 1) * SEGS * 3);
  const shade = new Float32Array((RINGS + 1) * SEGS);
  // Round the head (rad), down from the crown (0..1), 1: this is hair (figureShader.ts `withCameraFill` strands).
  const strand = new Float32Array((RINGS + 1) * SEGS * 3);
  let seed = style.long ? 11 : 5;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const streak = Array.from({ length: SEGS }, () => 0.86 + rnd() * 0.28);
  const hs = [style.long ? 1 : 0, style.part, style.volume, style.fringe] as const;
  const edge = Array.from({ length: SEGS }, (_, s) => hairEdge(-Math.PI + (s / SEGS) * Math.PI * 2, hs));
  const { rx, ry, rz } = base.head;
  for (let r = 0; r <= RINGS; r++) {
    const t = r / RINGS;
    for (let s = 0; s < SEGS; s++) {
      const phi = -Math.PI + (s / SEGS) * Math.PI * 2;
      const aphi = Math.abs(phi);
      const hang = style.long ? smooth(1.1, 2.0, aphi) : 0;
      // Clusters wind a little round the head as they fall (0 groove … 1 top of a cluster).
      const clump = 0.5 + 0.5 * Math.cos(phi * CLUMPS + 0.8 * Math.sin(phi * 3 + style.part) + t * 1.2 * style.part);
      const theta = t * edge[s];
      const dx = Math.sin(theta) * Math.sin(phi);
      const dy = Math.cos(theta);
      const dz = Math.sin(theta) * Math.cos(phi);
      // Full over the crown, thinning gradually towards the edge: no shelf where it tucks in (a helmet's rim).
      const body = 1 - smooth(0.45, 1, t);
      const lift = style.volume * (0.009 + 0.008 * Math.max(0, dy) + 0.005 * (1 - smooth(0.2, 0.9, aphi)) * smooth(0.4, 0.8, t)) * body
        + style.volume * CLUMP_DEPTH_M * (clump - 0.5) * smooth(0.15, 0.5, t) * (1 - smooth(0.9, 1, t)) - 0.002 * smooth(0.88, 1, t);
      // The neck's vertices count as head for skinning: cap the radius, or the hair bulges into a knot at the nape.
      const shape = 1 / Math.hypot(dx / rx, dy / ry, dz / rz);
      const skin = Math.min(base.headRadius(dx, dy, dz), shape * 1.04) + lift;
      const drop = hang * smooth(0.55, 1, t) * 0.055;
      const i = (r * SEGS + s) * 3;
      position[i] = cx + dx * skin * (1 + hang * smooth(0.6, 1, t) * 0.08);
      position[i + 1] = cy + dy * skin - drop;
      position[i + 2] = cz + dz * skin - hang * smooth(0.6, 1, t) * 0.012;
      // Strands by segment, darker in the grooves; a sheen across the crown that breaks over the clusters; darker into the edge.
      const sheen = 0.3 * Math.exp(-(((t - 0.38) / 0.16) ** 2)) * (0.35 + 0.65 * clump);
      shade[r * SEGS + s] = streak[s] * (0.68 + 0.45 * clump * smooth(0.1, 0.4, t)) * (1 + sheen) * (1 - 0.28 * smooth(0.8, 1, t));
      strand.set([phi, t, 1], (r * SEGS + s) * 3);
    }
  }
  const index: number[] = [];
  for (let r = 0; r < RINGS; r++) {
    for (let s = 0; s < SEGS; s++) {
      const a = r * SEGS + s;
      const b = r * SEGS + (s + 1) % SEGS;
      const c = a + SEGS;
      const d = b + SEGS;
      index.push(a, c, b, b, c, d);
    }
  }
  return { position, shade, strand, index };
}

const hairCache = new WeakMap<BaseMesh, Map<string, THREE.BufferGeometry>>();
function hairGeometry(base: BaseMesh, style: HairShape): THREE.BufferGeometry {
  const byStyle = hairCache.get(base) ?? new Map<string, THREE.BufferGeometry>();
  hairCache.set(base, byStyle);
  const key = `${style.long}|${style.part}|${style.volume}|${style.fringe}`;
  const hit = byStyle.get(key);
  if (hit) return hit;
  const { position, shade, strand, index } = hairShell(base, style);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(position, 3));
  g.setAttribute("shade", new THREE.BufferAttribute(shade, 1));
  g.setAttribute("hairStrand", new THREE.BufferAttribute(strand, 3));
  g.setIndex(index);
  g.computeVertexNormals();
  byStyle.set(key, g);
  return g;
}

export function hairColored(base: BaseMesh, style: HairShape, hex: string): THREE.BufferGeometry {
  const shared = hairGeometry(base, style);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", shared.getAttribute("position"));
  g.setAttribute("normal", shared.getAttribute("normal"));
  g.setAttribute("hairStrand", shared.getAttribute("hairStrand"));
  g.setIndex(shared.getIndex());
  const shade = shared.getAttribute("shade");
  const c = new THREE.Color(hex);
  const rgb = new Float32Array(shade.count * 3);
  for (let i = 0; i < shade.count; i++) { const k = shade.getX(i); rgb.set([c.r * k, c.g * k, c.b * k], i * 3); }
  g.setAttribute("color", new THREE.BufferAttribute(rgb, 3));
  return g;
}
