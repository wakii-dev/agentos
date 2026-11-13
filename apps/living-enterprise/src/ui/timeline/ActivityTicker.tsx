/**
 * The newest thing that happened, as a line of the timeline bar: the bar spans the viewport, so even
 * long events fit whole, and off the stage it cannot land on a person's tag or a plinth. Token records
 * are skipped: they fire on every model call and the HUD already counts them. A request already
 * approved reads as approved, not as still asking.
 */
import clsx from "clsx";
import { selectMission, useStore } from "@/engine/store";
import type { MissionEvent } from "@/domain/types";
import { t, useLocale } from "@/i18n";
import { describeEvent, eventTone, type EventTone } from "./describeEvent";
import { EVENT_MSG, TIMELINE_MSG as MSG } from "./messages";

const DOT: Record<EventTone, string> = {
  ok: "bg-status-ok", warn: "bg-status-warn", err: "bg-status-err", info: "bg-status-info", idle: "bg-status-idle", ai: "bg-ai",
};

function latestNotable(passed: readonly MissionEvent[]): MissionEvent | undefined {
  for (let i = passed.length - 1; i >= 0; i--) if (passed[i].type !== "tokens") return passed[i];
  return undefined;
}

export function ActivityTicker() {
  useLocale();
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const passed = useStore((s) => s.snapshot.passed);
  const granted = useStore((s) => s.approvalsGranted);
  const latest = latestNotable(passed);
  // Keeps its height while empty, so the bar does not shift when the first event arrives.
  if (!latest) return <div aria-hidden className="h-[14px]" />;

  const approvedNow = latest.type === "approval.requested" && granted.includes(latest.stepId);
  const text = approvedNow ? t(EVENT_MSG.approvedNow, { title: t(latest.title) }) : describeEvent(latest, workers, mission.steps, humans);
  return (
    <p role="status" aria-label={t(MSG.activity)} data-testid="activity-ticker" title={text} className="m-0 h-[14px] truncate text-[11px] leading-[14px] text-ink-2">
      <span aria-hidden className={clsx("mr-1.5 inline-block h-1.5 w-1.5 rounded-full align-[1px]", DOT[approvedNow ? "ok" : eventTone(latest)])} />
      {text}
    </p>
  );
}
