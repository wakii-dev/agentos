/**
 * Plays the coordinator's mobilisation on the store: briefing → planning → mobilizing (one name per
 * beat) → running. Real-time timers, one effect per phase, cleaned up when the phase moves on for any
 * reason (the mission ended, the executive scrubbed back). Reduced motion keeps the order but drops
 * every delay to zero, so subscribers still see each phase once.
 */
import { useEffect, useState } from "react";
import { useReducedMotion } from "motion/react";
import { selectMission, useStore } from "@/engine/store";
import { BRIEFING_MS, planningDurationMs, rollCallDurationMs, rollCallOrder, summonAtMs } from "./commissionSequence";

export function useReduced(): boolean {
  const system = useReducedMotion() ?? false;
  const stored = useStore((s) => s.reducedMotion);
  return system || stored;
}

export function useCommissionSequence(): void {
  const phase = useStore((s) => s.commission.phase);
  const missionId = useStore((s) => s.missionId);
  const reduced = useReduced();

  useEffect(() => {
    const st = useStore.getState();
    const scale = reduced ? 0 : 1;
    const timers: number[] = [];
    const after = (ms: number, fn: () => void) => { timers.push(window.setTimeout(fn, ms * scale)); };
    if (phase === "briefing") {
      after(BRIEFING_MS, () => useStore.getState().advanceCommission("planning"));
    } else if (phase === "planning") {
      after(planningDurationMs(selectMission(st).steps.length), () => useStore.getState().advanceCommission("mobilizing"));
    } else if (phase === "mobilizing") {
      const order = rollCallOrder(selectMission(st));
      order.forEach((entry, i) => after(summonAtMs(i), () => useStore.getState().summonWorker(entry.workerId)));
      after(rollCallDurationMs(order.length), () => useStore.getState().advanceCommission("running"));
    }
    return () => timers.forEach((id) => window.clearTimeout(id));
  }, [phase, missionId, reduced]);
}

/** Milliseconds since `active` became true (0 while inactive), sampled every 100 ms. */
export function useElapsed(active: boolean): number {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!active) { setElapsed(0); return; }
    const start = performance.now();
    setElapsed(0);
    const id = window.setInterval(() => setElapsed(performance.now() - start), 100);
    return () => window.clearInterval(id);
  }, [active]);
  return elapsed;
}
