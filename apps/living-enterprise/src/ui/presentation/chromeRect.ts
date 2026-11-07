/**
 * Free rectangle for the presentation chrome. Pure, so it holds for any shell layout: a stage in a
 * grid cell, or a full-viewport stage with the KPI strip, timeline, nav and panel floating over it.
 * Each obstacle overlapping the rectangle removes the side that keeps the most area.
 */
export interface Box { left: number; top: number; right: number; bottom: number }

const area = (b: Box) => Math.max(0, b.right - b.left) * Math.max(0, b.bottom - b.top);

export function freeRect(start: Box, obstacles: readonly Box[]): Box {
  let r = start;
  for (const o of obstacles) {
    if (o.right <= o.left || o.bottom <= o.top) continue; // hidden or collapsed
    if (o.left >= r.right || o.right <= r.left || o.top >= r.bottom || o.bottom <= r.top) continue;
    const cuts: Box[] = [
      { ...r, top: o.bottom }, { ...r, bottom: o.top }, { ...r, left: o.right }, { ...r, right: o.left },
    ];
    r = cuts.reduce((best, c) => (area(c) > area(best) ? c : best));
  }
  return r;
}
