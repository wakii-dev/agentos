/**
 * Demo attract loop (meta-prompt §3 "Inside, Digital Workers are actively working").
 *
 * Once the intro has landed, the office starts the selected scripted mission by itself and, when
 * it finishes, holds the completed state for a moment and moves on to the next mission. The loop
 * only runs in Demo Mode, never during Presentation Mode (its script owns playback), and stops
 * for good the moment the executive touches any transport control (store clears `autoPilot`).
 */
import { useEffect } from "react";
import { useStore } from "./store";

/** Pause after the title card (3.5 s) so the office is seen idle for a beat before it comes alive. */
export const AUTOPILOT_START_DELAY_MS = 4_500;
/** How long the finished state (green pulses, results) stays on screen before the next mission. */
export const AUTOPILOT_HOLD_MS = 9_000;

interface Trigger { intro: string; playback: string; autoPilot: boolean; mode: string; presenting: boolean; tMs: number }

export function nextAutopilotDelay(s: Trigger): number | null {
  if (!s.autoPilot || s.mode !== "demo" || s.presenting || s.intro !== "done") return null;
  if (s.playback === "idle" && s.tMs === 0) return AUTOPILOT_START_DELAY_MS;
  if (s.playback === "finished") return AUTOPILOT_HOLD_MS;
  return null;
}

export function useAutoPilot(): void {
  useEffect(() => {
    let timer: number | null = null;
    const clear = () => { if (timer !== null) { window.clearTimeout(timer); timer = null; } };
    const evaluate = (s: Trigger) => {
      clear();
      const delay = nextAutopilotDelay(s);
      if (delay === null) return;
      timer = window.setTimeout(() => { timer = null; useStore.getState().autoAdvance(); }, delay);
    };
    const pick = (st: ReturnType<typeof useStore.getState>): Trigger => ({
      intro: st.intro, playback: st.playback, autoPilot: st.autoPilot, mode: st.mode, presenting: st.presentation.active, tMs: st.tMs,
    });
    evaluate(pick(useStore.getState()));
    const unsub = useStore.subscribe(pick, evaluate, {
      equalityFn: (a, b) => a.intro === b.intro && a.playback === b.playback && a.autoPilot === b.autoPilot && a.mode === b.mode && a.presenting === b.presenting && (a.tMs === 0) === (b.tMs === 0),
    });
    return () => { unsub(); clear(); };
  }, []);
}
