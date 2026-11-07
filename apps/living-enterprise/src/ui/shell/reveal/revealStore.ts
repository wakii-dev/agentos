/**
 * One truth for the end of a mission, shared by everything in the shell that reacts to it: the reveal
 * itself (MissionHud), the chrome that dims under it (AppShell) and the KPI strip that absorbs the
 * value (KpiBar). Driven by one ref-counted subscription to the app store (`useRevealDriver`): the
 * first of those to mount starts it, the last to leave stops it and resets this store.
 *
 * Two moments for the value of a completed run: it is RECORDED when the run completes (`recorded`
 * grows, and the reveal says "Tổng hôm nay" from it), and it is SHOWN on the KPI strip when the reveal
 * leaves the stage (`shown` catches up, counting from `from`), so the headline figure is seen to move
 * once the chrome is back. A run that stopped records nothing. Scrubbing back and forth past an end
 * does not record twice: the guard (endGuard.ts) fires once per run.
 *
 * Contract for other slices: the reveal is on the stage while `selectRevealOpen` is true, which is
 * exactly when `[data-testid="value-reveal"]` is in the DOM.
 */
import { useEffect } from "react";
import { create } from "zustand";
import { missionEconomy } from "@/domain/economics";
import { selectMission, useStore } from "@/engine/store";
import { guardStep, snapOf, type EndGuard, type MissionEnd } from "./endGuard";

export interface Recorded { valueUsd: number; hours: number }
export const NOTHING: Recorded = { valueUsd: 0, hours: 0 };
const add = (a: Recorded, b: Recorded): Recorded => ({ valueUsd: a.valueUsd + b.valueUsd, hours: a.hours + b.hours });

export interface RevealState {
  end: MissionEnd | null;
  /** `seq` of the end the executive continued past (Tiếp tục / Escape). */
  dismissedSeq: number;
  /** Value and hours of every completed run this session, the moment each completed. */
  recorded: Recorded;
  /** What the KPI strip shows; catches up with `recorded` when the reveal leaves, counting from `from`. */
  shown: Recorded;
  from: Recorded;
  /** The last landing on the strip (0 = none yet) and what it brought. */
  landedSeq: number;
  landed: Recorded;
  fire: (end: MissionEnd, outcome: Recorded | null) => void;
  clear: () => void;
  dismiss: () => void;
}

const INITIAL = { end: null, dismissedSeq: 0, recorded: NOTHING, shown: NOTHING, from: NOTHING, landedSeq: 0, landed: NOTHING } as const;

/** The reveal leaves the stage: whatever was recorded since the strip last moved now lands on it. */
function leave(s: RevealState): Partial<RevealState> {
  if (!s.end || s.end.phase !== "completed" || s.recorded === s.shown) return {};
  return { from: s.shown, shown: s.recorded, landedSeq: s.end.seq, landed: { valueUsd: s.recorded.valueUsd - s.shown.valueUsd, hours: s.recorded.hours - s.shown.hours } };
}

export const useReveal = create<RevealState>()((set) => ({
  ...INITIAL,
  fire: (end, outcome) => set((s) => ({ end, recorded: outcome ? add(s.recorded, outcome) : s.recorded })),
  clear: () => set((s) => ({ ...leave(s), end: null })),
  dismiss: () => set((s) => (s.end ? { ...leave(s), dismissedSeq: s.end.seq } : {})),
}));

export const selectRevealOpen = (s: RevealState): boolean => s.end !== null && s.end.seq !== s.dismissedSeq;

export function useMissionEnd(): MissionEnd | null {
  return useReveal((s) => s.end);
}

function subscribeMissionEnd(): () => void {
  let guard: EndGuard = { armed: true };
  let prev = snapOf(useStore.getState());
  let seq = 0;
  return useStore.subscribe((s) => {
    const next = snapOf(s);
    const step = guardStep(guard, prev, next);
    guard = step.guard;
    prev = next;
    if (step.event === "fire") {
      const phase = next.phase === "completed" ? "completed" : "stopped";
      const econ = phase === "completed" ? missionEconomy(selectMission(s), s.snapshot) : null;
      useReveal.getState().fire({ seq: ++seq, missionId: next.missionId, phase }, econ && econ.valueUsd > 0 ? { valueUsd: econ.valueUsd, hours: econ.timeSavedHours } : null);
    } else if (step.event === "clear") {
      useReveal.getState().clear();
    }
  });
}

let drivers = 0;
let unsubscribe: (() => void) | null = null;

/** Mount in every consumer that must work on its own (the HUD, the KPI strip); one subscription runs. */
export function useRevealDriver(): void {
  useEffect(() => {
    if (drivers++ === 0) unsubscribe = subscribeMissionEnd();
    return () => {
      if (--drivers > 0) return;
      unsubscribe?.();
      unsubscribe = null;
      useReveal.setState(INITIAL);
    };
  }, []);
}
