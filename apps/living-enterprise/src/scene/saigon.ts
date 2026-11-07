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
