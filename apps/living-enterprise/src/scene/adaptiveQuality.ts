/**
 * Adaptive render tier for quality "auto" — a pure state machine fed by drei's PerformanceMonitor.
 *
 * Do NOT use the monitor's `flipflops` / `onFallback` for this: its `flipped` counter counts EVERY
 * incline and decline event, not real changes of direction, and an incline fires every 2.5 s on a
 * machine holding its frame rate. A healthy GPU therefore hit "fallback" about 10 s after mount —
 * so treating fallback as "degrade" switched bloom, AO and reflections off on exactly the machines
 * that run them best, before the 18 s intro had even finished. Real oscillation is guarded here.
 */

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
