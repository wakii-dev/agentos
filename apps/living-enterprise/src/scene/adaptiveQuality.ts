/**
 * Adaptive render tier for quality "auto" — a pure state machine fed by drei's PerformanceMonitor.
 *
 * Do NOT use the monitor's `flipflops` / `onFallback` for this: its `flipped` counter counts EVERY
 * incline and decline event, not real changes of direction, and an incline fires every 2.5 s on a
 * machine holding its frame rate. A healthy GPU therefore hit "fallback" about 10 s after mount —
 * so treating fallback as "degrade" switched bloom, AO and reflections off on exactly the machines
 * that run them best, before the 18 s intro had even finished. Real oscillation is guarded here.
 */
import type { Quality } from "@/engine/store";

/** [decline below, incline at or above], FPS. Fixed so 60 Hz and 120 Hz displays behave alike. */
export const FPS_BOUNDS: [number, number] = [40, 55];

/** Recover after one decline (a transient OS hiccup must not cost the whole demo); stay down after the second. */
export const MAX_DECLINES = 2;

export interface AdaptiveState {
  degraded: boolean;
  declines: number;
}

export type AdaptiveEvent = "decline" | "incline";

export const INITIAL_ADAPTIVE: AdaptiveState = { degraded: false, declines: 0 };

/** WebGL renderers with no GPU behind them (ANGLE SwiftShader, Mesa, Windows RDP / VMs). */
const SOFTWARE_RENDERER = /swiftshader|llvmpipe|softpipe|software|basic render/i;

/**
 * Start state. A software renderer begins on the base path and stays there: one full-path frame
 * takes ~5 s on SwiftShader, so waiting for the monitor to notice froze the page for its first
 * 10–20 s. An unknown renderer (null: the debug extension is unavailable) starts normally and is
 * left to the monitor.
 */
export function initialAdaptive(renderer: string | null): AdaptiveState {
  return isSoftwareRenderer(renderer) ? { degraded: true, declines: MAX_DECLINES } : INITIAL_ADAPTIVE;
}

export function isSoftwareRenderer(renderer: string | null): boolean {
  return !!renderer && SOFTWARE_RENDERER.test(renderer);
}

/** Same object back when nothing changes, so React skips the re-render on routine inclines. */
export function nextAdaptive(state: AdaptiveState, event: AdaptiveEvent): AdaptiveState {
  if (event === "decline") return state.degraded ? state : { degraded: true, declines: state.declines + 1 };
  if (!state.degraded || state.declines >= MAX_DECLINES) return state;
  return { ...state, degraded: false };
}

/**
 * Smooth ("Mượt", owner 2026-11-08): the scene is drawn at this share of the screen's CSS pixels and
 * scaled up by the browser. The scene pass is fill-bound on an integrated GPU (Intel UHD 630, R3-1 perf
 * handoff: ~70 % of its time scales with the pixel count), so this is the lever that buys the frame
 * rate; names, tags and the HUD are DOM and stay sharp. In DEV a probe may try another scale via
 * localStorage `le.smoothDpr`.
 */
export const SMOOTH_DPR = 0.75;

function smoothDpr(): number {
  if (!import.meta.env.DEV || typeof localStorage === "undefined") return SMOOTH_DPR;
  const v = Number(localStorage.getItem("le.smoothDpr"));
  return v > 0.3 && v <= 2 ? v : SMOOTH_DPR;
}

/** What one quality choice draws (Office3D, Workstations, links). Pure. */
export interface RenderProfile {
  /** "auto" after the performance monitor declined: the cheaper path (data-render-tier). */
  degraded: boolean;
  /** Smooth: a fixed light profile; the performance monitor never changes it. */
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

export function renderProfile(quality: Quality, adaptive: AdaptiveState, dpr: number = smoothDpr()): RenderProfile {
  if (quality === "smooth") return { degraded: false, smooth: true, dpr, liteFigures: true, liteLinks: true, contactShadows: true, figureDrive: SMOOTH_FIGURE_DRIVE };
  // Only "auto" adapts: an explicit choice in Settings is the user's to make.
  const degraded = quality === "auto" && adaptive.degraded;
  const cheap = quality === "low" || degraded;
  return {
    degraded,
    smooth: false,
    dpr: cheap ? 1 : quality === "balanced" ? [1, 1.5] : [1, 2],
    liteFigures: cheap,
    liteLinks: cheap,
    contactShadows: quality !== "low",
    figureDrive: null,
  };
}
