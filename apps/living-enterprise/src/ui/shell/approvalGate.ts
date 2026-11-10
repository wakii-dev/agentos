/**
 * Executive-in-the-loop: reads the approval gate the store enforces (`tick` holds an executive-run
 * mission just before its `approval.decided` event until `grantApproval`). The hold keeps `playback`
 * at "running" while the clock stands still, so the UI must ask this, not playback, what is going on.
 */
import { selectMission, type AppState } from "@/engine/store";

export interface ApprovalGate {
  stepId: string;
  /** The executive decides. False while the attract loop or a presentation plays the script through. */
  interactive: boolean;
  /** Approved already; the script has not reached the decision yet. */
  granted: boolean;
  /** Time has stopped at this gate and only the executive can move it. */
  held: boolean;
}

/** Use with `useShallow`: the object is new on every call, its fields are primitives. */
export function selectApprovalGate(s: AppState): ApprovalGate | null {
  const stepId = s.snapshot.pendingApprovalStepId;
  if (!stepId) return null;
  const interactive = !s.autoPilot && !s.presentation.active;
  const granted = s.approvalsGranted.includes(stepId);
  const decided = selectMission(s).events.find((ev) => ev.type === "approval.decided" && ev.stepId === stepId);
  const held = interactive && !granted && s.playback === "running" && !!decided && s.tMs >= decided.t - 1;
  return { stepId, interactive, granted, held };
}
