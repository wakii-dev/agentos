/**
 * Where each nameplate goes, as pure geometry so its promises can be tested: plates never overlap
 * each other or the floating UI, and an active worker's plate is never dropped. Rects are in stage
 * pixels. Active plates are moved the shortest distance that clears them; idle plates simply give
 * way (the caller hides them) rather than scattering across the stage.
 */
export interface Rect { l: number; t: number; r: number; b: number }

export interface PlateInput { id: string; rect: Rect; active: boolean }

const GAP = 6;

/**
 * How stale the measured floating UI (header, KPI strip, panels…) may get before the tags and banners
 * re-measure it: wall-clock, not frames. Counted in frames (every 15th) a software renderer at ~1 fps
 * kept the rects of 15 s ago, so a banner could sit on a header that had appeared since (Stage 6A).
 */
export const CHROME_REFRESH_MS = 250;

/** Is it time to re-measure the floating UI? */
export function chromeDue(lastMs: number, nowMs: number): boolean {
  return nowMs - lastMs >= CHROME_REFRESH_MS;
}

export function overlaps(a: Rect, b: Rect): boolean {
  return a.l < b.r && a.r > b.l && a.t < b.b && a.b > b.t;
}

function clampInto(a: Rect, bounds: Rect): Rect {
  const dx = a.l < bounds.l ? bounds.l - a.l : a.r > bounds.r ? bounds.r - a.r : 0;
  const dy = a.t < bounds.t ? bounds.t - a.t : a.b > bounds.b ? bounds.b - a.b : 0;
  return { l: a.l + dx, r: a.r + dx, t: a.t + dy, b: a.b + dy };
}

const fits = (a: Rect, bounds: Rect) => a.l >= bounds.l && a.r <= bounds.r && a.t >= bounds.t && a.b <= bounds.b;

/** Nudge `rect` out of every obstacle by the smallest move that stays in bounds; null if it cannot. */
export function resolve(rect: Rect, obstacles: Rect[], bounds: Rect, passes = 14): Rect | null {
  let cur = clampInto(rect, bounds);
  for (let i = 0; i < passes; i++) {
    const hit = obstacles.find((o) => overlaps(cur, o));
    if (!hit) return cur;
    const moves: [number, number][] = [
      [hit.l - cur.r - GAP, 0],
      [hit.r - cur.l + GAP, 0],
      [0, hit.t - cur.b - GAP],
      [0, hit.b - cur.t + GAP],
    ];
    const options = moves
      .map(([dx, dy]) => ({ cost: Math.abs(dx) + Math.abs(dy), rect: { l: cur.l + dx, r: cur.r + dx, t: cur.t + dy, b: cur.b + dy } }))
      .filter((o) => fits(o.rect, bounds))
      .sort((a, b) => a.cost - b.cost);
    if (options.length === 0) return search(rect, obstacles, bounds);
    cur = options[0].rect;
  }
  return obstacles.some((o) => overlaps(cur, o)) ? search(rect, obstacles, bounds) : cur;
}

/** Local moves can bounce between neighbours: then look further out, nearest free place first. */
function search(rect: Rect, obstacles: Rect[], bounds: Rect): Rect | null {
  for (let d = 24; d <= 480; d += 24) {
    for (let a = 0; a < 12; a++) {
      const dx = Math.cos((a / 12) * Math.PI * 2) * d;
      const dy = Math.sin((a / 12) * Math.PI * 2) * d;
      const moved = { l: rect.l + dx, r: rect.r + dx, t: rect.t + dy, b: rect.b + dy };
      if (fits(moved, bounds) && !obstacles.some((o) => overlaps(moved, o))) return moved;
    }
  }
  return null;
}

/** How far a nudged rect's centre moved from where it was asked for, in px. */
const shift = (a: Rect, b: Rect) => Math.hypot((b.l + b.r - a.l - a.r) / 2, (b.t + b.b - a.t - a.b) / 2);

/**
 * Plates must arrive nearest-first. Returns the final rect by id; a missing id means "hide it". A
 * plate that would have to move further than `maxShift` from its anchor is hidden instead: a name
 * tag far from its head labels the wrong person. `strict`: a plate that cannot be placed clear of
 * everything is hidden rather than clamped on top of something (the pod banners: two banners on
 * top of each other, or one under the mission card, name neither pod).
 */
export function layoutPlates(plates: PlateInput[], chrome: Rect[], bounds: Rect, maxShift = Infinity, strict = false): Map<string, Rect> {
  const out = new Map<string, Rect>();
  const taken: Rect[] = [];
  for (const p of plates.filter((x) => x.active)) {
    const placed = resolve(p.rect, [...chrome, ...taken], bounds) ?? (strict ? null : clampInto(p.rect, bounds));
    if (!placed) continue;
    if (shift(p.rect, placed) > maxShift) continue;
    out.set(p.id, placed);
    taken.push(placed);
  }
  for (const p of plates.filter((x) => !x.active)) {
    const placed = clampInto(p.rect, bounds);
    if ([...chrome, ...taken].some((o) => overlaps(placed, o))) continue;
    out.set(p.id, placed);
    taken.push(placed);
  }
  return out;
}

/** How wide a figure reads for its height on screen. */
const BODY_ASPECT = 0.42;

/** A person's body (head top to feet) and head rects on screen, from the projected head centre, head top and feet. */
export function personRects(head: { x: number; y: number }, top: { x: number; y: number }, feet: { x: number; y: number }, headBoxPx: number): { body: Rect; head: Rect } {
  const h = Math.max(4, feet.y - top.y);
  const half = Math.max(4, (h * BODY_ASPECT) / 2);
  const hb = Math.max(4, headBoxPx / 2);
  return {
    body: { l: head.x - half, r: head.x + half, t: top.y, b: Math.max(feet.y, top.y + 4) },
    head: { l: head.x - hb, r: head.x + hb, t: top.y, b: top.y + hb * 2 },
  };
}

/**
 * Speech bubbles, laid out before anything else (Gate 6B blind review: a bubble over the floor-2 team
 * in the tower section): clear of the floating UI, the signs and every person on screen; one that
 * cannot clear whole figures within `maxShift` keeps at least off every face and off every speaker
 * (never sat on the person talking); one that cannot do that either is not drawn (strict), since a
 * bubble over someone hides the people the story is about. Bubble ids are the speakers' ids.
 */
export function layoutBubbles(bubbles: PlateInput[], obstacles: Rect[], bodies: (Rect & { id: string })[], heads: Rect[], bounds: Rect, maxShift: number): Map<string, Rect> {
  const clear = layoutPlates(bubbles, [...obstacles, ...bodies], bounds, maxShift, true);
  const rest = bubbles.filter((b) => !clear.has(b.id));
  if (rest.length === 0) return clear;
  const speakers = new Set(bubbles.map((b) => b.id));
  const faces = layoutPlates(rest, [...obstacles, ...heads, ...bodies.filter((b) => speakers.has(b.id)), ...clear.values()], bounds, maxShift, true);
  for (const [id, r] of faces) clear.set(id, r);
  return clear;
}

/**
 * What a person gets over their head (display.names, owner 2026-11-07: "bảng tên quá to, khi nào đưa
 * chuột vào mới hiển thị thông tin"): a speech bubble whenever they speak, whatever the mode; nothing
 * while the pointer is on them (the LED card is their label then); in "hover" a compact tag only for
 * whoever the visitor or the story is on (selected, followed by the camera, handing work over right
 * now); in "always" a compact tag for everyone; in "off" bubbles only.
 */
export type TagKind = "bubble" | "tag" | "none";

export interface TagFlags { speech: boolean; hovered: boolean; selected: boolean; subject: boolean; streamed: boolean; landing: boolean }

export function tagKind(mode: "off" | "hover" | "always", f: TagFlags): TagKind {
  if (f.speech) return "bubble";
  if (mode === "off" || f.hovered) return "none";
  if (mode === "always") return "tag";
  return f.selected || f.subject || f.streamed || f.landing ? "tag" : "none";
}

/** Gap between the head and the info card, px. */
const CARD_GAP = 26;

export interface CardPlacement { rect: Rect; /** Where the leader line meets the card. */ joint: { x: number; y: number } }

/**
 * Where the LED info card goes for a head at (x, y): beside it, upper right first, then upper left,
 * then below either side, the first spot clear of the floating UI; nudged the least if none is; always
 * inside the stage. The leader line runs from the head to the nearest point of the card.
 */
export function placeCard(head: { x: number; y: number }, w: number, h: number, obstacles: Rect[], bounds: Rect): CardPlacement {
  const tries: Rect[] = [
    { l: head.x + CARD_GAP, r: head.x + CARD_GAP + w, t: head.y - CARD_GAP - h, b: head.y - CARD_GAP },
    { l: head.x - CARD_GAP - w, r: head.x - CARD_GAP, t: head.y - CARD_GAP - h, b: head.y - CARD_GAP },
    { l: head.x + CARD_GAP, r: head.x + CARD_GAP + w, t: head.y + CARD_GAP, b: head.y + CARD_GAP + h },
    { l: head.x - CARD_GAP - w, r: head.x - CARD_GAP, t: head.y + CARD_GAP, b: head.y + CARD_GAP + h },
  ];
  let rect = tries.find((r) => fits(r, bounds) && !obstacles.some((o) => overlaps(r, o)));
  rect ??= resolve(tries[0], obstacles, bounds) ?? clampInto(tries[0], bounds);
  const joint = { x: Math.max(rect.l, Math.min(rect.r, head.x)), y: Math.max(rect.t, Math.min(rect.b, head.y)) };
  return { rect, joint };
}
