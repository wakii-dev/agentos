/**
 * How much of the coordinator's plan is visible at a moment: the plan grows while the first step
 * (the coordinator decomposing the mission) runs, then stays whole. A pure function of mission time,
 * so scrubbing and replay reveal it identically.
 */
import type { Mission } from "@/domain/types";

export function revealedSteps(mission: Mission, tMs: number): number {
  const total = mission.steps.length;
  if (total === 0) return 0;
  const planned = mission.events.find((e) => e.type === "step.completed")?.t ?? mission.durationMs;
  if (planned <= 0 || tMs >= planned) return total;
  return Math.min(total, 1 + Math.floor(((total - 1) * Math.max(0, tMs)) / planned));
}
