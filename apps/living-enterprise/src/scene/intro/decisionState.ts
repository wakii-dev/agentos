/**
 * The decision shown in the picture (review, intro 05: "reviewing reads, but approving is carried only by the caption"): when
 * an approval lands, the page in the approver's hands takes a soft green tick. Read only from the mission's state, as the store
 * projects it: nothing is drawn before the store says the step was approved by that person, and a rejection draws no tick. Pure;
 * DecisionMark.tsx draws it.
 */
import type { AppState } from "@/engine/store";

/** Mission ms over which the tick fades in (0.4 s at the tour's speed): calm, no flash. */
export const MARK_FADE_IN_MS = 1600;
/** Mission ms it stays once decided, and over which it then fades. */
export const MARK_HOLD_MS = 12_000;
export const MARK_FADE_OUT_MS = 1600;

export interface DecisionMark { approverId: string; opacity: number }

const smooth = (x: number) => { const u = Math.max(0, Math.min(1, x)); return u * u * (3 - 2 * u); };

/** The tick to show right now: the most recent approval decided in the affirmative, while it is fresh. Null otherwise. */
export function decisionMarkOf(s: Pick<AppState, "snapshot" | "tMs">): DecisionMark | null {
  let best: { approverId: string; at: number } | null = null;
  for (const step of Object.values(s.snapshot.steps)) {
    const a = step.approval;
    if (!a || a.decision !== "approved" || a.decidedAt === undefined) continue;
    const approverId = a.approverId ?? a.by;
    if (approverId && (!best || a.decidedAt > best.at)) best = { approverId, at: a.decidedAt };
  }
  if (!best) return null;
  const age = s.tMs - best.at;
  if (age < 0 || age > MARK_HOLD_MS + MARK_FADE_OUT_MS) return null;
  const opacity = smooth(age / MARK_FADE_IN_MS) * (1 - smooth((age - MARK_HOLD_MS) / MARK_FADE_OUT_MS));
  return opacity > 0 ? { approverId: best.approverId, opacity } : null;
}
