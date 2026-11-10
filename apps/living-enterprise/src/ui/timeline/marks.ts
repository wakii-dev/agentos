/**
 * What the scrubber marks, computed from the event script, so a replay reads at a glance. Where it got
 * stuck and why it failed come from the one analysis the Time Travel panel uses (collab/insights).
 */
import type { Mission } from "@/domain/types";
import { findBottleneck } from "@/ui/collab/insights";

export type MarkKind = "approval" | "failed" | "completed";
export interface TimelineMark { kind: MarkKind; t: number }
export interface TimelineMarks {
  ticks: TimelineMark[];
  bottleneck: { stepId: string; startT: number; durationMs: number } | null;
}

export function timelineMarks(mission: Mission): TimelineMarks {
  const ticks: TimelineMark[] = [];
  for (const ev of mission.events) {
    if (ev.type === "approval.requested") ticks.push({ kind: "approval", t: ev.t });
    else if (ev.type === "step.failed") ticks.push({ kind: "failed", t: ev.t });
    else if (ev.type === "step.completed") ticks.push({ kind: "completed", t: ev.t });
  }
  const b = findBottleneck(mission);
  return { ticks, bottleneck: b ? { stepId: b.stepId, startT: b.startT, durationMs: b.durationMs } : null };
}
