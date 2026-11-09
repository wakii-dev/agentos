/**
 * How sharp the office is drawn and how much it draws, per quality (crisp slice, owner 2026-11-08 on an Apple M2
 * Retina: "hình bị bể … không mượt và nét"). Pure; Office3D measures and applies.
 *
 * Resolution comes from the screen and the machine, never from a machine's name:
 *   - the screen: the scene starts at the screen's real pixel ratio (`nativeDpr`, capped at 2), so a Retina screen
 *     is drawn with its own pixels and not scaled up from a quarter of them;
 *   - the machine: "auto", Smooth and High then measure the frame rate once (`settleStep`: a short warm-up, then the
 *     median frame of a window) and settle the pixel ratio that frame rate allows (`settle`). That is the one change;
 *     nothing ever climbs back or flips again until the visitor picks another quality. High settles its resolution
 *     only, never its look (final-fix, the full gate on the M2 Retina: High at the screen's 2× ran 35–40 fps in most
 *     views, its AO alone about 8 ms of the frame; at 2× nothing lighter keeps the picture, so it draws a little under 2×,
 *     as "auto" does, with AO, bloom and reflections all kept). Never under HIGH_MIN_DPR.
 *
 * Why not drei's PerformanceMonitor: it declined and inclined around fixed bounds, and each decline switched the
 * resolution, AO, bloom and reflections off and the incline back on, so a machine near the bound (the M2 at the
 * Retina's full pixel count runs ~40 fps) saw the whole picture pop several times in a view.
 */
import type { Quality } from "@/engine/store";

/** WebGL renderers with no GPU behind them (ANGLE SwiftShader, Mesa, Windows RDP / VMs). */
const SOFTWARE_RENDERER = /swiftshader|llvmpipe|softpipe|software|basic render/i;

export function isSoftwareRenderer(renderer: string | null): boolean {
  return !!renderer && SOFTWARE_RENDERER.test(renderer);
}

/** Beyond 2 device pixels per CSS pixel nobody sees the difference, and the fill cost keeps growing. */
export const MAX_DPR = 2;

/** The screen's own pixel ratio, as the scene uses it: 1 … MAX_DPR. */
export function nativeDpr(devicePixelRatio: number | undefined): number {
  return Math.min(MAX_DPR, Math.max(1, devicePixelRatio && devicePixelRatio > 0 ? devicePixelRatio : 1));
}

/** Settle at the pixel ratio expected to run at this frame rate or better. */
export const SETTLE_GOAL_FPS = 55;
/**
 * Share of a frame's time that scales with the pixel count. 0.7 was measured on the Intel UHD 630 (R3-1 perf
 * handoff: the scene pass is fill-bound); the rest (shadow maps, figures, draw calls) does not shrink with the pixels.
 */
export const FILL_SHARE = 0.7;
/** "auto" never draws under 1 pixel per CSS pixel: below that it takes the cheaper path instead. */
export const AUTO_MIN_DPR = 1;
/**
 * Smooth ("Mượt", owner 2026-11-08) never draws under this share of the CSS pixels: what the Intel UHD 630 needs for
 * 45 fps (R3-1 perf). Names, tags and the HUD are DOM and stay sharp. A machine that can do better settles higher.
 */
export const SMOOTH_MIN_DPR = 0.75;
/** High never draws under 1 pixel per CSS pixel, and never takes the cheaper path: it is the visitor's choice of look. */
export const HIGH_MIN_DPR = 1;
/** "auto" takes the cheaper path (no AO, bloom or reflections) only when even AUTO_MIN_DPR is expected under this. */
export const DEGRADE_BELOW_FPS = 40;
/** A ratio within this share of the start is kept as it is: no change for nothing. */
const KEEP_WITHIN = 0.95;
const STEP = 0.05;

/** Frame rate expected at pixel ratio `dpr` from `fps` measured at `atDpr` (FILL_SHARE of the frame scales with pixels). */
export function fpsAt(fps: number, atDpr: number, dpr: number): number {
  return fps / (1 - FILL_SHARE + FILL_SHARE * (dpr / atDpr) ** 2);
}

/** The highest pixel ratio expected to reach `goal` fps, from `fps` measured at `atDpr`; 0 when no ratio can. */
export function dprForFps(fps: number, atDpr: number, goal = SETTLE_GOAL_FPS): number {
  if (fps >= goal) return atDpr;
  const share = (fps / goal - (1 - FILL_SHARE)) / FILL_SHARE;
  return share <= 0 ? 0 : atDpr * Math.sqrt(share);
}

/** What a quality settled at. */
export interface Settled {
  dpr: number;
  /** "auto" only: the cheaper path (data-render-tier "degraded"). */
  degraded: boolean;
}

/**
 * Settled before measuring: a software renderer (one full-path frame takes ~5 s on SwiftShader, so it starts on the
 * base path and stays there). null: measure.
 */
export function initialSettled(quality: Quality, renderer: string | null): Settled | null {
  return isSoftwareRenderer(renderer) ? { dpr: quality === "smooth" ? SMOOTH_MIN_DPR : 1, degraded: true } : null;
}

/** Which qualities measure and settle; the others are the visitor's explicit choice and stay as chosen. */
export function settles(quality: Quality): boolean {
  return quality === "auto" || quality === "smooth" || quality === "high";
}

/** Where a quality settles after measuring `fps` at `startDpr`. Pure, one decision. */
export function settle(quality: Quality, startDpr: number, fps: number): Settled {
  if (!settles(quality) || !(fps > 0)) return { dpr: startDpr, degraded: false };
  const floor = Math.min(startDpr, quality === "smooth" ? SMOOTH_MIN_DPR : quality === "high" ? HIGH_MIN_DPR : AUTO_MIN_DPR);
  const want = dprForFps(fps, startDpr);
  const dpr = want >= startDpr * KEEP_WITHIN ? startDpr : Math.max(floor, Math.floor(want / STEP) * STEP);
  const degraded = quality === "auto" && fpsAt(fps, startDpr, dpr) < DEGRADE_BELOW_FPS;
  return { dpr: +dpr.toFixed(2), degraded };
}

/** Frames skipped after a quality starts (shader compiles, a floor being built), then the frames measured. */
export const SETTLE_WARMUP_MS = 1500;
export const SETTLE_WINDOW_MS = 2000;

export interface SettleRun {
  startedAt: number;
  frames: number[];
  /** The run has given its one frame rate. */
  done: boolean;
}

export function startSettle(nowMs: number): SettleRun {
  return { startedAt: nowMs, frames: [], done: false };
}

/**
 * One frame of the measurement: the run with this frame counted, and the median frame rate on the one frame the
 * window fills (null on every other frame, before and after). The median, so a hitch (a floor being built) does not
 * move it. Pure: `nowMs` is the frame's time, `frameMs` the time since the last frame.
 */
export function settleStep(run: SettleRun, nowMs: number, frameMs: number): { run: SettleRun; fps: number | null } {
  const age = nowMs - run.startedAt;
  if (run.done || age < SETTLE_WARMUP_MS || !(frameMs > 0)) return { run, fps: null };
  const frames = [...run.frames, frameMs];
  if (age < SETTLE_WARMUP_MS + SETTLE_WINDOW_MS) return { run: { ...run, frames }, fps: null };
  const sorted = frames.sort((x, y) => x - y);
  return { run: { ...run, frames: [], done: true }, fps: 1000 / sorted[sorted.length >> 1] };
}

/** What one quality draws (Office3D, Workstations, links). Pure. */
export interface RenderProfile {
  /** "auto" settled on the cheaper path (data-render-tier). */
  degraded: boolean;
  /** Smooth: a fixed light profile; only its resolution is settled, once. */
  smooth: boolean;
  /** Canvas pixel ratio: a number, or [min, max] clamped to the screen's. */
  dpr: number | [number, number];
  /** Figures without body shadows, one blob under each person instead (Workstations). */
  liteFigures: boolean;
  /** Shorter work-flow trails, fewer ambient packets. */
  liteLinks: boolean;
  /** Soft contact shadows baked once per floor in view. */
  contactShadows: boolean;
  /**
   * How many of the nearest people on screen are driven every frame and how many frames the rest hold a
   * pose (PersonFigure); null keeps the figures' own rule. The selected, followed and story figures are
   * always driven every frame.
   */
  figureDrive: { near: number; hold: number } | null;
}

/** Smooth's figure drive: the 6 nearest every frame, the rest re-posed every 12th frame (CPU-bound views: tower in section). */
export const SMOOTH_FIGURE_DRIVE = { near: 6, hold: 12 } as const;

/**
 * `native` is the screen's ratio (nativeDpr); `settled` what "auto" or Smooth settled at, null while they still
 * measure (they draw at `native` meanwhile). In DEV a probe may pin Smooth's ratio via localStorage `le.smoothDpr`.
 */
export function renderProfile(quality: Quality, settled: Settled | null, native: number, smoothPin: number | null = smoothDprPin()): RenderProfile {
  if (quality === "smooth") {
    const dpr = smoothPin ?? settled?.dpr ?? native;
    return { degraded: false, smooth: true, dpr, liteFigures: true, liteLinks: true, contactShadows: true, figureDrive: SMOOTH_FIGURE_DRIVE };
  }
  const degraded = quality === "auto" && !!settled?.degraded;
  const cheap = quality === "low" || degraded;
  const dpr: RenderProfile["dpr"] = quality === "auto" ? (degraded ? 1 : settled?.dpr ?? native) : quality === "high" ? settled?.dpr ?? native : quality === "low" ? 1 : quality === "balanced" ? [1, 1.5] : [1, MAX_DPR];
  return { degraded, smooth: false, dpr, liteFigures: cheap, liteLinks: cheap, contactShadows: quality !== "low", figureDrive: null };
}

function smoothDprPin(): number | null {
  if (!import.meta.env.DEV || typeof localStorage === "undefined") return null;
  const v = Number(localStorage.getItem("le.smoothDpr"));
  return v > 0.3 && v <= 2 ? v : null;
}
