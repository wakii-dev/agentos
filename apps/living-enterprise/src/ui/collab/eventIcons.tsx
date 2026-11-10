/** One icon + tone + sentence per mission event type (shared by the event log and Time Travel). */
import { ArrowRightLeft, CheckCheck, CircleCheck, CircleX, Coins, FileText, Flag, Play, RefreshCw, ShieldAlert, ShieldCheck, type LucideIcon } from "lucide-react";
import { fmt, t } from "@/i18n";
import type { HumanColleague, Mission, MissionEvent, MissionEventType, Worker } from "@/domain/types";
import { totalTokens } from "@/domain/pricing";
import { modelLabel } from "@/ui/labels";
import { DECISION, EVENT_LABEL, RISK } from "./messages";
import { actorText, approverOf, resolveActor } from "./people";

export const EVENT_ICON: Record<MissionEventType, LucideIcon> = {
  "mission.started": Flag,
  "step.started": Play,
  handoff: ArrowRightLeft,
  tokens: Coins,
  output: FileText,
  "approval.requested": ShieldAlert,
  "approval.decided": ShieldCheck,
  "step.failed": CircleX,
  "step.retried": RefreshCw,
  "step.completed": CircleCheck,
  "mission.completed": CheckCheck,
};

export type EventTone = "ok" | "warn" | "err" | "info" | "idle" | "ai";

export const EVENT_TONE: Record<MissionEventType, EventTone> = {
  "mission.started": "info",
  "step.started": "info",
  handoff: "ai",
  tokens: "idle",
  output: "idle",
  "approval.requested": "warn",
  "approval.decided": "ok",
  "step.failed": "err",
  "step.retried": "warn",
  "step.completed": "ok",
  "mission.completed": "ok",
};

export function workerName(workers: readonly Worker[], id: string): string {
  return workers.find((w) => w.id === id)?.name ?? id;
}

export function stepName(mission: Mission, stepId: string): string {
  const s = mission.steps.find((x) => x.id === stepId);
  return s ? t(s.name) : stepId;
}

export function stepWorkerName(mission: Mission, workers: readonly Worker[], stepId: string): string {
  const s = mission.steps.find((x) => x.id === stepId);
  return s ? workerName(workers, s.workerId) : stepId;
}

/** Human sentence for an event (locale-aware). */
export function describeEvent(ev: MissionEvent, mission: Mission, workers: readonly Worker[], humans: readonly HumanColleague[] = []): string {
  const msg = EVENT_LABEL[ev.type];
  switch (ev.type) {
    case "mission.started": return t(msg);
    case "step.started": return t(msg, { worker: stepWorkerName(mission, workers, ev.stepId), step: stepName(mission, ev.stepId) });
    case "handoff": return t(msg, { from: actorText(resolveActor(ev.from, workers, humans)), to: actorText(resolveActor(ev.to, workers, humans)), label: t(ev.label) });
    case "tokens": return t(msg, { worker: stepWorkerName(mission, workers, ev.stepId), tokens: fmt.tokens(totalTokens(ev.usage)), model: modelLabel(ev.model) });
    case "output": return t(msg, { worker: stepWorkerName(mission, workers, ev.stepId), text: t(ev.text) });
    case "approval.requested": return t(msg, { title: t(ev.title), risk: t(RISK[ev.risk]) });
    case "approval.decided": {
      const who = approverOf({ by: ev.by }, workers, humans);
      return t(msg, { by: who ? actorText(who) : ev.by, decision: t(DECISION[ev.decision]), step: stepName(mission, ev.stepId) });
    }
    case "step.failed": return t(msg, { step: stepName(mission, ev.stepId), error: t(ev.error) });
    case "step.retried": return t(msg, { step: stepName(mission, ev.stepId) });
    case "step.completed": return t(msg, { step: stepName(mission, ev.stepId) });
    case "mission.completed": return t(msg, { outcome: t(ev.outcome) });
    default: {
      const never: never = ev;
      throw new Error(`describeEvent: unhandled ${JSON.stringify(never)}`);
    }
  }
}
