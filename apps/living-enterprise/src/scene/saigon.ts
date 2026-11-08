/**
 * The geography outside the glass: a fictional high floor in Ho Chi Minh City at dusk. Pure data
 * and helpers (no canvas). Landmark 81 and the Bitexco Financial Tower are public landmarks, drawn
 * for silhouette, not surveyed; the bridge is deliberately generic and unnamed; the HQ tower around
 * the office is fictional. Positions are placed so that both towers show through the office glass
 * from the default camera, in the gaps between the hanging signs: from inside, the ceiling cuts the
 * view at about 6° above the horizon, which is why they stand kilometres out at their true heights.
 */
export type XZ = [number, number];

/** The Saigon River as a polyline with a large bend in view (stylised, not a map). */
export const RIVER: XZ[] = [[-6500, -900], [-3200, -1500], [-1200, -1150], [300, -1450], [1250, -1180], [2050, -1480], [2600, -2300], [2350, -3100], [1800, -3650], [2300, -4400], [3900, -4900], [6500, -5100]];
export const RIVER_HALF_WIDTH = 150;

function segDistance(p: XZ, a: XZ, b: XZ): number {
  const dx = b[0] - a[0];
  const dz = b[1] - a[1];
  const u = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / (dx * dx + dz * dz)));
  return Math.hypot(p[0] - (a[0] + dx * u), p[1] - (a[1] + dz * u));
}

export function riverDistance(x: number, z: number): number {
  let best = Infinity;
  for (let i = 1; i < RIVER.length; i++) best = Math.min(best, segDistance([x, z], RIVER[i - 1], RIVER[i]));
  return best;
}

/** Heights in metres above the street (true published heights); widths slightly generous so the silhouette reads from far away. */
export const LANDMARK_81 = { x: 2918, z: -3021, height: 461 };
export const BITEXCO = { x: 1324, z: -704, height: 262 };

/** Bridge across the river's near reach, on the river's own line. Generic: no specific bridge. */
export const BRIDGE = { x: 775, z: -1315, length: 760, deckHeight: 34, pylonHeight: 128 };

/** Stepped plan of the bundled shafts, tallest at the centre: [column, row, height]. */
export const LANDMARK_SHAFTS: [number, number, number][] = [
  [-1, -1, 262], [0, -1, 348], [1, -1, 300],
  [-1, 0, 338], [0, 0, 461], [1, 0, 392],
  [-1, 1, 226], [0, 1, 312], [1, 1, 276],
];

/** A deterministic random stream (mulberry32), so the city is the same on every load. */
export function seeded(seed: number): () => number {
  let s = seed >>> 0;
  return () => { s = (s + 0x6d2b79f5) >>> 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t ^= t + Math.imul(t ^ (t >>> 7), 61 | t); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

/** A ring of city blocks around the HQ: how many, how far (m), how tall and wide. */
export interface Ring { count: number; rMin: number; rMax: number; hMin: number; hMax: number; wMin: number; wMax: number; seed: number }

/** What a box is: the block itself, a narrower tower set back on top of it, or a plant room on the roof. */
export type BlockKind = 0 | 1 | 2;

/**
 * One box of the skyline, centre and size in metres, turned `rot` about y. `style` is the facade
 * (0 glass curtain wall .. 1 punched concrete), `lit` how busy it is (0.5..1.5 × the ring's share).
 */
export interface CityBlock { x: number; y: number; z: number; w: number; h: number; d: number; rot: number; style: number; lit: number; kind: BlockKind }

const SETBACK_SHARE = 0.55;
const PLANT_SHARE = 0.6;

/**
 * The ring's blocks. Every block is a box on the ground; over half of them carry a narrower tower
 * set back on top (podium and tower, as the city builds), and most roofs a small plant room, so the
 * skyline has steps and a broken roofline instead of one box per lot. All of it stays one instanced
 * draw per ring. Nothing is built in the river.
 */
export function cityBlocks(ring: Ring, groundY: number): CityBlock[] {
  const rnd = seeded(ring.seed);
  const out: CityBlock[] = [];
  for (let i = 0; i < ring.count; i++) {
    let a = rnd() * Math.PI * 2;
    let r = ring.rMin + Math.sqrt(rnd()) * (ring.rMax - ring.rMin);
    for (let tries = 0; tries < 12 && riverDistance(Math.cos(a) * r, Math.sin(a) * r) < RIVER_HALF_WIDTH + 45; tries++) {
      a = rnd() * Math.PI * 2;
      r = ring.rMin + Math.sqrt(rnd()) * (ring.rMax - ring.rMin);
    }
    const x = Math.cos(a) * r;
    const z = Math.sin(a) * r;
    const w = ring.wMin + rnd() * (ring.wMax - ring.wMin);
    const d = ring.wMin + rnd() * (ring.wMax - ring.wMin);
    const h = ring.hMin + rnd() * rnd() * (ring.hMax - ring.hMin);
    // Blocks are mostly grid-aligned (city plan), a few rotated a little.
    const rot = rnd() < 0.8 ? 0 : rnd() * 0.5 - 0.25;
    const style = rnd() < 0.35 ? 0.6 + 0.4 * rnd() : 0.25 * rnd();
    const lit = 0.5 + rnd();
    const setback = rnd() < SETBACK_SHARE && h > 16;
    const sw = w * (0.45 + 0.3 * rnd());
    const sd = d * (0.45 + 0.3 * rnd());
    const sh = h * (0.25 + 0.6 * rnd());
    const ox = (w - sw) * 0.5 * (rnd() * 1.2 - 0.6);
    const oz = (d - sd) * 0.5 * (rnd() * 1.2 - 0.6);
    const plant = rnd() < PLANT_SHARE;
    const pw = 0.2 + 0.2 * rnd();
    const ph = 2.5 + 2.5 * rnd();
    if (riverDistance(x, z) < RIVER_HALF_WIDTH + 45) continue;
    out.push({ x, y: groundY + h / 2, z, w, h, d, rot, style, lit, kind: 0 });
    let top = { x, z, w, d, y: groundY + h };
    if (setback) {
      // The offset is in the block's own axes: turn it with the block.
      const tx = x + ox * Math.cos(rot) + oz * Math.sin(rot);
      const tz = z - ox * Math.sin(rot) + oz * Math.cos(rot);
      out.push({ x: tx, y: top.y + sh / 2, z: tz, w: sw, h: sh, d: sd, rot, style, lit, kind: 1 });
      top = { x: tx, z: tz, w: sw, d: sd, y: top.y + sh };
    }
    if (plant) out.push({ x: top.x, y: top.y + ph / 2, z: top.z, w: top.w * pw * 1.6, h: ph, d: top.d * pw, rot, style: 1, lit: 0, kind: 2 });
  }
  return out;
}
