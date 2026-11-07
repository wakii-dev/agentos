/**
 * One-line, localised description of a mission event (activity ticker, profile history).
 * Pure: (event, workers, steps, humans) → string. Humans resolve by role. Unknown ids degrade to the
 * raw id (never throw in UI).
 */
import type { HumanColleague, MissionEvent, MissionStep, Worker } from "@/domain/types";
import { MODEL_PRICING } from "@/domain/pricing";
import { fmt, t } from "@/i18n";
import { actorName } from "@/ui/shell/actors";
import { EVENT_MSG, RISK_LABEL } from "./messages";

export type EventTone = "ok" | "warn" | "err" | "info" | "idle" | "ai";

export function describeEvent(ev: MissionEvent, workers: readonly Worker[], steps: readonly MissionStep[] = [], humans: readonly HumanColleague[] = []): string {
  const workerName = (id: string): string => actorName(id, workers, humans);
  const stepOf = (id: string): MissionStep | undefined => steps.find((s) => s.id === id);
  const stepName = (id: string): string => { const s = stepOf(id); return s ? t(s.name) : id; };
  const stepWorker = (id: string): string => { const s = stepOf(id); return s ? workerName(s.workerId) : id; };

  switch (ev.type) {
    case "mission.started":
      return t(EVENT_MSG.missionStarted);
    case "step.started":
      return t(EVENT_MSG.stepStarted, { worker: stepWorker(ev.stepId), step: stepName(ev.stepId) });
    case "handoff":
      return t(EVENT_MSG.handoff, { from: workerName(ev.from), to: workerName(ev.to), label: t(ev.label) });
    case "tokens":
      return t(EVENT_MSG.tokens, {
        worker: stepWorker(ev.stepId),
        tokens: fmt.tokens(ev.usage.input + ev.usage.output),
        model: MODEL_PRICING[ev.model]?.label ?? ev.model,
        latency: fmt.duration(ev.latencyMs),
      });
    case "output":
      return t(EVENT_MSG.output, { worker: stepWorker(ev.stepId), text: t(ev.text) });
    case "approval.requested":
      return t(EVENT_MSG.approvalRequested, { worker: stepWorker(ev.stepId), title: t(ev.title), risk: t(RISK_LABEL[ev.risk]) });
    case "approval.decided":
      return t(ev.decision === "approved" ? EVENT_MSG.approved : EVENT_MSG.rejected, { by: workerName(ev.by), step: stepName(ev.stepId) });
    case "step.failed":
      return t(EVENT_MSG.stepFailed, { worker: stepWorker(ev.stepId), error: t(ev.error) });
    case "step.retried":
      return t(EVENT_MSG.stepRetried, { worker: stepWorker(ev.stepId), step: stepName(ev.stepId) });
    case "step.completed":
      return t(EVENT_MSG.stepCompleted, { worker: stepWorker(ev.stepId), step: stepName(ev.stepId) });
    case "mission.completed":
      return t(EVENT_MSG.missionCompleted, { outcome: t(ev.outcome) });
    default: {
      const never: never = ev;
      throw new Error(`describeEvent: unhandled event ${JSON.stringify(never)}`);
    }
  }
}

/** Status tone of an event for dots/markers (approval = warn, failure = err, completion = ok). */
export function eventTone(ev: MissionEvent): EventTone {
  switch (ev.type) {
    case "approval.requested": return "warn";
    case "approval.decided": return ev.decision === "approved" ? "ok" : "err";
    case "step.failed": return "err";
    case "step.completed":
    case "mission.completed": return "ok";
    case "handoff": return "ai";
    case "step.started":
    case "step.retried":
    case "mission.started": return "info";
    case "tokens":
    case "output": return "idle";
    default: {
      const never: never = ev;
      throw new Error(`eventTone: unhandled event ${JSON.stringify(never)}`);
    }
  }
}
