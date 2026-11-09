/**
 * A small progress bar over a digital worker's head while it processes (owner 2026-11-08: "khi DW làm việc có 1 thanh
 * process nhỏ trên đầu để biết DW đó đang xử lý"). Pure rules; drawn by ProgressBars.tsx, shaded by progressBarMaterial.ts.
 *
 *   barWanted(p, state)       only a digital worker, only while it processes (WORKING, COLLABORATING); people have none
 *   barFill(mode, spans, …)   the share of its own step on the mission clock (automation/station.ts), so it pauses and
 *                             scrubs with the mission. Null when that is not known: always in Live Mode (no run reports
 *                             a share, and none is invented), and in Demo for work outside a step of its own. Null is
 *                             drawn as a slow sweep that says "working" without claiming a share.
 *   barSize(mpp, dpr)         a thin rounded bar: its world size, held between BAR_MIN_* and BAR_MAX_* screen px (so
 *                             never under 3 device pixels, never a sub-pixel line, and never a big strip up close),
 *                             floating a small gap over the top of the head, under the name tag; far away, where it
 *                             would outgrow its owner or no longer fit under the tag, it fades out instead of shrinking
 *                             into a shimmer
 *   pickBars(candidates, n)   at most n at once: the people the visitor or the story is on, then mission work, then the
 *                             nearest; a bar already up keeps its place against a slightly nearer one (no swapping);
 *                             none overlaps another on the stage
 *   underTag(rect, tags)      a bar under any name tag steps aside: the tag is what the visitor asked to read
 *   overMonitor(rect, rects)  a bar over a monitor in front of its owner reads as a mark on that screen, not on a head: it rises a
 *   raiseClear(…)             little to clear it (still over the head; over its owner's tag if that is in the way), or else steps aside
 *   barRaise(…)               one behind its owner it also clears if a small rise will do; it stays where it is if not: that one is only background
 *   barInRange(alpha, up)     a bar is up only where it shows solid: never parked half transparent at the edge of its range
 *   behindSlab(cam, floor)    from inside the building only the camera's own storey has bars
 *   behindOwnMonitor(…)       nor does someone whose own monitor hides their head from a camera across the desk
 *
 * Its place (`lift`, over the head's centre) is always clear of the top of the head (0.15 m) by BAR_GAP_M, held
 * between BAR_GAP_PX and BAR_GAP_MAX_PX on the screen, and under the foot of the name tag (0.32 m, PLATE_LIFT).
 */
import type { WorkerState } from "@/domain/types";
import { FLOOR_COUNT, FLOOR_HEIGHT } from "@/engine/levels";
import { OFFICE } from "@/engine/presets";
import { WORKSTATION } from "../anchors";
import { overlaps, type Rect } from "../nameplateLayout";
import { isHuman, type Person } from "../people";
import { runProgress, type Spans } from "../automation/station";

/**
 * Close up: 38 cm by 4 cm, a slim bar, not a game's health bar. Review r3-2 ("a dash or a blue pill", 45 × 8 px with no visible
 * fill): 26 × 2.6 cm → 38 × 4 cm, so at mid range it stays a bar with room to show its fill.
 */
export const BAR_W_M = 0.38;
export const BAR_H_M = 0.04;
/**
 * Further off it holds this many screen (CSS) pixels: readable on any screen, never a line a pixel row can catch. final-look
 * review ("nearly invisible and detached from the head"): 34 × 5 → 42 × 6.5 px, up to 64 × 8 close by, and the gap over the
 * hair 2–10 → 1–8 px (2 cm), so at mid and far range it sits on the head. Review r3-2: 42 × 6.5 → 61 × 10 px, up to 84 × 12: a
 * fill needs a few rows of its own inside the track's edge to read at all.
 */
export const BAR_MIN_W_PX = 61;
export const BAR_MIN_H_PX = 10;
/** Close up it is never bigger than this on the screen: a small mark, not a strip across a face. */
export const BAR_MAX_W_PX = 84;
export const BAR_MAX_H_PX = 12;
/** Never under this many device pixels tall, whatever the screen. */
export const BAR_MIN_DEVICE_PX = 3;
/**
 * It fades out between these growths of its width (held in pixels, the bar would outgrow its owner). final-fix review:
 * further off (2.6–3.3×, out to about 20 m) a 42 px bar over a head a dozen px wide read pale, with no fill to see, and
 * floated off its owner over the desks: now it shows in full to about 9 m (1.5×) and is gone by about 13 m (2.1×).
 */
export const BAR_FADE_FROM = 1.5;
export const BAR_FADE_TO = 2.1;
/** The gap from the top of the head to the bar: this many metres, held between these many screen px (close up, a
 *  few cm would be a hand's width on the screen and the bar would float off its owner). */
export const BAR_GAP_M = 0.02;
export const BAR_GAP_PX = 1;
export const BAR_GAP_MAX_PX = 8;
/** The top of the head and the foot of the name tag, over the head's centre (NameplateProjector BODY_TOP_M, PLATE_LIFT). */
export const HEAD_TOP_M = 0.15;
export const TAG_FOOT_M = 0.32;
/** Bars drawn at once at most: a few to read, never a wall of them over the desks. */
export const MAX_BARS = 6;
/** A bar already up keeps its place unless another is this much nearer (a share of its distance). */
export const KEEP_SHARE = 0.8;
/** The sweep that says "working, share unknown": one pass every this many seconds. Slow: far from 3 a second. */
export const SWEEP_S = 2.8;

const PROCESSING: ReadonlySet<WorkerState> = new Set<WorkerState>(["WORKING", "COLLABORATING"]);

export function barWanted(p: Person, state: WorkerState): boolean {
  return !isHuman(p) && PROCESSING.has(state);
}

/**
 * The share of the worker's own step done at `tMs`, or null when it is not known. Live Mode is always null: the
 * runs it reads carry no share of their work, and the bar never invents one (it shows the sweep).
 */
export function barFill(mode: "demo" | "live", spans: Spans, id: string, tMs: number): number | null {
  if (mode !== "demo") return null;
  return runProgress(spans, id, tMs);
}

export interface BarSize {
  /** World width and height, metres. */
  w: number;
  h: number;
  /** Height of its centre over the head's centre, metres. */
  lift: number;
  /** 0 … 1: faded out far away. */
  alpha: number;
}

const smooth = (a: number, b: number, x: number) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

/**
 * `metresPerCssPx`: the size of one screen (CSS) pixel at the bar's distance (figureShaderLed.cameraPixel × distance ×
 * the pixel ratio); `dpr`: device pixels per CSS pixel, as drawn.
 */
export function barSize(metresPerCssPx: number, dpr = 1): BarSize {
  const px = metresPerCssPx;
  const minH = Math.max(BAR_MIN_H_PX, BAR_MIN_DEVICE_PX / Math.max(1e-3, dpr));
  const clamp = (m: number, lo: number, hi: number) => Math.min(Math.max(m, lo * px), Math.max(hi, lo) * px);
  const w = clamp(BAR_W_M, BAR_MIN_W_PX, BAR_MAX_W_PX);
  const h = clamp(BAR_H_M, minH, BAR_MAX_H_PX);
  const gap = clamp(BAR_GAP_M, BAR_GAP_PX, BAR_GAP_MAX_PX);
  // Room left under the name tag, in screen px: the bar fades out as it runs out, never drawn into the tag.
  const room = (TAG_FOOT_M - HEAD_TOP_M - gap - h) / px;
  const alpha = (1 - smooth(BAR_FADE_FROM, BAR_FADE_TO, w / BAR_W_M)) * smooth(0, BAR_GAP_PX, room);
  return { w, h, lift: HEAD_TOP_M + gap + h / 2, alpha };
}

/**
 * 0 = the visitor or the story is on them (hovered, selected, followed); 1 = mission work (a step of its own, or a
 * packet to or from it); 2 = anyone else at work.
 */
export type BarTier = 0 | 1 | 2;

export interface BarCandidate { id: string; tier: BarTier; dist: number; up: boolean; rect?: Rect }

/**
 * Who gets a bar this frame, at most `max`, in order of tier, then distance (a bar already up keeps its place against a
 * slightly nearer one). One that would overlap a bar already picked on the stage is passed over: never a stack of bars
 * where people sit one behind another, never a wall. Pure and stable: the same input picks the same set.
 */
export function pickBars(cands: readonly BarCandidate[], max = MAX_BARS): Set<string> {
  const key = (c: BarCandidate) => c.dist * (c.up ? KEEP_SHARE : 1);
  const order = [...cands].sort((a, b) => a.tier - b.tier || key(a) - key(b) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  const out = new Set<string>();
  const taken: Rect[] = [];
  for (const c of order) {
    if (out.size >= Math.max(0, max)) break;
    if (c.rect && taken.some((r) => overlaps(r, c.rect!))) continue;
    out.add(c.id);
    if (c.rect) taken.push(c.rect);
  }
  return out;
}

/**
 * Is a seated person's head hidden behind their own monitor from a camera across the desk? Their bar would float over
 * the screen with nobody under it. The monitor is a panel WORKSTATION.screen (plus its frame) facing the chair; the
 * line from the camera to the head is tested against it in the seat's own frame. Pure.
 */
export function behindOwnMonitor(cam: readonly [number, number, number], head: readonly [number, number, number], seat: { position: readonly number[]; rotationY: number }): boolean {
  const [px, py = 0, pz] = seat.position;
  const c = Math.cos(seat.rotationY);
  const s = Math.sin(seat.rotationY);
  // World → seat-local (anchors.toWorld inverted): +z forward, towards the desk and the monitor.
  const local = (p: readonly [number, number, number]) => { const dx = p[0] - px; const dz = p[2] - pz; return [dx * c - dz * s, p[1] - py, dx * s + dz * c] as const; };
  const a = local(cam);
  const b = local(head);
  const z = WORKSTATION.screen.z;
  if (a[2] <= z || b[2] >= z) return false;
  const t = (z - a[2]) / (b[2] - a[2]);
  const x = a[0] + (b[0] - a[0]) * t;
  const y = a[1] + (b[1] - a[1]) * t;
  const half = (WORKSTATION.screen.w + 0.05) / 2;
  const hh = (WORKSTATION.screen.h + 0.05) / 2;
  return Math.abs(x) <= half && Math.abs(y - WORKSTATION.screen.y) <= hh;
}

/**
 * Is a bar on `floor` behind a slab from a camera at `cam`? Inside the building (its footprint, under its roof), the
 * camera sees only the storey it is in: a bar on another one would be drawn under a slab, unseen, and take the place
 * of one that shows. From outside (the tower in section, the street) every storey can show. Pure.
 */
export function behindSlab(cam: readonly [number, number, number], floor: number, building: { width: number; depth: number; height: number } = OFFICE): boolean {
  const inside = Math.abs(cam[0]) < building.width / 2 && Math.abs(cam[2]) < building.depth / 2 && cam[1] < building.height;
  const storey = Math.max(0, Math.min(FLOOR_COUNT - 1, Math.floor(cam[1] / FLOOR_HEIGHT)));
  return inside && storey !== floor;
}

/** Room kept round a bar, stage px, when it is tested against the name tags. */
export const TAG_CLEAR_PX = 1;

/** A bar's rectangle on the stage (CSS px): its projected centre and its size, at `metresPerCssPx` there. */
export function barRect(cx: number, cy: number, size: Pick<BarSize, "w" | "h">, metresPerCssPx: number): Rect {
  const hw = size.w / 2 / metresPerCssPx + TAG_CLEAR_PX;
  const hh = size.h / 2 / metresPerCssPx + TAG_CLEAR_PX;
  return { l: cx - hw, r: cx + hw, t: cy - hh, b: cy + hh };
}

/**
 * A bar steps aside for any name tag over it, its owner's or anyone's: the tag is what the visitor asked to read, the
 * bar only says "at work", and a bar half under a card reads as a glitch. Pure.
 */
export function underTag(bar: Rect, tags: readonly Rect[]): boolean {
  return tags.some((t) => overlaps(bar, t));
}

/**
 * Does a bar lie over any of these monitors? One in front of its owner would make it read as a mark on that screen, belonging to
 * nobody (review r3-2); ProgressBars.tsx passes those. Pure.
 */
export function overMonitor(bar: Rect, monitors: readonly Rect[]): boolean {
  return monitors.some((m) => overlaps(bar, m));
}

/** A bar may rise this far over its place to clear a monitor (stage px): it stays over its owner's head, a little higher. */
export const CLEAR_RAISE_MAX_PX = 16;

/**
 * How far up (stage px) the bar must rise to lie over none of these (the monitors, its owner's own tag), or null when that is further
 * than `maxPx`: then it steps aside. Zero for a bar already clear. Rising is the one way out that stays over the head: to the side it
 * would no longer be over its owner.
 */
export function raiseClear(bar: Rect, obstacles: readonly Rect[], maxPx = CLEAR_RAISE_MAX_PX): number | null {
  let raise = 0;
  for (let guard = 0; guard <= obstacles.length; guard++) {
    const at = { l: bar.l, r: bar.r, t: bar.t - raise, b: bar.b - raise };
    const hit = obstacles.find((m) => overlaps(at, m));
    if (!hit) return raise;
    raise = bar.b - hit.t;
    if (raise > maxPx) return null;
  }
  return null;
}

/**
 * How far a bar rises, or null when it must step aside. A monitor in front of its owner and the owner's tag have to be cleared (`must`,
 * up to `reach`). Any other monitor (`rather`) is background to a solid bar, so it does not cost the bar its place, but a bar lying on a
 * screen is harder to read (review r3-2): a small rise that clears those as well is taken, and only that.
 */
export function barRaise(bar: Rect, must: readonly Rect[], rather: readonly Rect[], reach: number): number | null {
  const needed = raiseClear(bar, must, reach);
  if (needed === null) return null;
  const better = raiseClear(bar, [...must, ...rather], CLEAR_RAISE_MAX_PX);
  return better !== null && better >= needed ? better : needed;
}

/** Share of the bar's range fade under which a bar not yet up does not come up (`up`: drawn this moment). */
export const IN_RANGE_NEW = 0.99;
/** …and under which one that is up goes: the gap keeps a camera drifting by the edge from flipping it on and off. */
export const IN_RANGE_UP = 0.5;

/**
 * Whether a bar may be up at this point of its range fade (`BarSize.alpha`). The fade itself is what says where the range ends; the
 * bar never rests inside it (review r3-2, "pale and semi-transparent": at 9–13 m a still bar held at a share of its opacity): it is
 * solid or it fades out over time, like any bar that is no longer picked.
 */
export function barInRange(alpha: number, up: boolean): boolean {
  return alpha >= (up ? IN_RANGE_UP : IN_RANGE_NEW);
}

/** The four corners of a seat's monitor (with its frame) in world space, in the seat's own frame (anchors.toWorld). */
export function monitorCorners(seat: { position: readonly number[]; rotationY: number }): [number, number, number][] {
  const { w, h, y, z } = WORKSTATION.screen;
  const [px, py = 0, pz] = seat.position;
  const c = Math.cos(seat.rotationY);
  const s = Math.sin(seat.rotationY);
  const hw = (w + 0.05) / 2;
  const hh = (h + 0.05) / 2;
  return [[-hw, -hh], [hw, -hh], [-hw, hh], [hw, hh]].map(([x, dy]): [number, number, number] => [px + x * c + z * s, py + y + dy, pz - x * s + z * c]);
}
