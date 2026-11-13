/**
 * What the Value Reveal shows, derived from the mission script and its snapshot: pure, so the
 * evidence per step, who approved and where a run stopped are testable without a browser. Value
 * itself comes from `missionEconomy` (domain/economics.ts): claimed only when every step succeeded.
 */
import type { HumanColleague, Mission, MissionSnapshot, MissionStep, StepStatus, Worker } from "@/domain/types";
import { totalTokens } from "@/domain/pricing";
import type { Message } from "@/i18n";
import { actorName } from "../actors";

export interface EvidenceCard {
  stepId: string;
  index: number;
  name: Message;
  workerId: string;
  status: StepStatus;
  outputs: Message[];
  tokens: number;
  /** Null while the step has not finished (or never ran to an end). */
  durationMs: number | null;
  error?: Message;
  /** Role of the person who approved, when the step went through an approval. */
  approvedBy?: string;
}

/** One card per step that ran, in step order. Steps that never started leave no evidence. */
export function evidenceOf(mission: Mission, snapshot: MissionSnapshot, workers: readonly Worker[], humans: readonly HumanColleague[]): EvidenceCard[] {
  const out: EvidenceCard[] = [];
  mission.steps.forEach((step, index) => {
    const st = snapshot.steps[step.id];
    if (!st || st.status === "pending") return;
    const finished = st.finishedAt;
    out.push({
      stepId: step.id,
      index,
      name: step.name,
      workerId: step.workerId,
      status: st.status,
      outputs: st.outputs,
      tokens: totalTokens(st.tokens),
      durationMs: st.startedAt !== undefined && finished !== undefined ? Math.max(0, finished - st.startedAt) : null,
      error: st.error,
      approvedBy: approverName(st.approval, workers, humans),
    });
  });
  return out;
}

function approverName(approval: MissionSnapshot["steps"][string]["approval"], workers: readonly Worker[], humans: readonly HumanColleague[]): string | undefined {
  if (!approval || approval.decision !== "approved") return undefined;
  if (approval.approverId) return actorName(approval.approverId, workers, humans);
  return approval.by || undefined;
}

/** Everyone who approved a step in this run, by role, each once. */
export function approversOf(mission: Mission, snapshot: MissionSnapshot, workers: readonly Worker[], humans: readonly HumanColleague[]): string[] {
  const names: string[] = [];
  for (const step of mission.steps) {
    const name = approverName(snapshot.steps[step.id]?.approval, workers, humans);
    if (name && !names.includes(name)) names.push(name);
  }
  return names;
}

export interface FailurePoint { index: number; step: MissionStep; error?: Message }

/** Where a stopped run stopped: the failed step, else the first step that did not succeed. */
export function failurePointOf(mission: Mission, snapshot: MissionSnapshot): FailurePoint | null {
  const failedAt = mission.steps.findIndex((s) => snapshot.steps[s.id]?.status === "failed");
  const index = failedAt >= 0 ? failedAt : mission.steps.findIndex((s) => snapshot.steps[s.id]?.status !== "succeeded");
  if (index < 0) return null;
  const step = mission.steps[index];
  return { index, step, error: snapshot.steps[step.id]?.error };
}
