/**
 * Where a mission stands: ONE derivation, so the status pill, step chips, caption and HUD cannot
 * disagree. `playback` alone misleads in both directions: it stays "running" at an approval gate while
 * the clock stands still, and for the tail of the script after `mission.completed` has already fired.
 */
import type { Mission, MissionSnapshot, StepStatus, WorkerState } from "@/domain/types";
import { selectMission, selectWorkerState, type AppState, type PlaybackStatus } from "@/engine/store";
import { TIMELINE_MSG as MSG } from "@/ui/timeline/messages";
import { selectApprovalGate } from "./approvalGate";

export type MissionPhase = "idle" | "awaiting" | "running" | "paused" | "held" | "failing" | "completed" | "stopped";

export const PHASE_VIEW = {
  idle: { msg: MSG.phaseIdle, tone: "idle", pulse: false },
  /** The composer is open over the attract loop: the office is held, waiting for the executive's words. */
  awaiting: { msg: MSG.phaseAwaiting, tone: "idle", pulse: true },
  running: { msg: MSG.phaseRunning, tone: "info", pulse: true },
  paused: { msg: MSG.phasePaused, tone: "warn", pulse: false },
  held: { msg: MSG.phaseHeld, tone: "warn", pulse: true },
  failing: { msg: MSG.phaseFailing, tone: "err", pulse: true },
  completed: { msg: MSG.phaseCompleted, tone: "ok", pulse: false },
  stopped: { msg: MSG.phaseStopped, tone: "err", pulse: false },
} as const;

export function missionPhase(input: { mission: Mission; snapshot: MissionSnapshot; playback: PlaybackStatus; held: boolean; awaiting?: boolean }): MissionPhase {
  const { mission, snapshot, playback, held, awaiting } = input;
  if (awaiting) return "awaiting";
  if (snapshot.status === "finished" || playback === "finished") {
    const everyStepDone = mission.steps.length > 0 && snapshot.completedSteps === mission.steps.length && snapshot.failedSteps === 0;
    return everyStepDone ? "completed" : "stopped";
  }
  if (held) return "held";
  if (playback === "paused") return "paused";
  if (playback === "idle") return "idle";
  return snapshot.failedSteps > 0 ? "failing" : "running";
}

export function selectMissionPhase(s: AppState): MissionPhase {
  return missionPhase({
    mission: selectMission(s), snapshot: s.snapshot, playback: s.playback,
    held: selectApprovalGate(s)?.held ?? false,
    awaiting: s.commandBar.open && s.commandBar.heldPlayback !== null,
  });
}

export const isEnded = (phase: MissionPhase): boolean => phase === "completed" || phase === "stopped";

/** Once approved, a step is no longer waiting, even if the script reaches its decision a moment later. */
export function effectiveStepStatus(raw: StepStatus, granted: boolean): StepStatus {
  return raw === "awaiting_approval" && granted ? "running" : raw;
}

export function selectStepStatus(s: AppState, stepId: string): StepStatus {
  return effectiveStepStatus(s.snapshot.steps[stepId]?.status ?? "pending", s.approvalsGranted.includes(stepId));
}

/** A worker's state for the roster and profile, with the same reading of an approval already given. */
export function selectEffectiveWorkerState(s: AppState, workerId: string): WorkerState {
  const state = selectWorkerState(s, workerId);
  if (state !== "WAITING_APPROVAL") return state;
  const waitingOn = selectMission(s).steps.find((step) => step.workerId === workerId && s.snapshot.steps[step.id]?.status === "awaiting_approval");
  return waitingOn && s.approvalsGranted.includes(waitingOn.id) ? "WORKING" : state;
}

/** The moment a mission begins: not a resume, not a scrub through the middle. */
const START_WINDOW_MS = 5000;
interface PlayState { playback: PlaybackStatus; tMs: number; missionId: string }

export function isMissionStart(prev: PlayState, next: PlayState): boolean {
  if (next.playback !== "running" || next.tMs > START_WINDOW_MS) return false;
  if (prev.playback === "idle" || prev.playback === "finished") return true;
  if (prev.missionId !== next.missionId) return true;
  return prev.tMs > next.tMs + START_WINDOW_MS;
}
