/** History: DEMO recent executions (seeded) + this worker's mission events (newest first). */
import { useMemo } from "react";
import clsx from "clsx";
import { selectMission, useStore } from "@/engine/store";
import type { MissionEvent, Worker } from "@/domain/types";
import { fmt, intlTag, t } from "@/i18n";
import { Chip, DemoBadge } from "@/ui/common";
import { describeEvent, eventTone, type EventTone } from "@/ui/timeline/describeEvent";
import { demoExecutions } from "./demoHistory";
import { Section } from "./Section";
import { PROFILE_MSG as MSG } from "./messages";

const DOT: Record<EventTone, string> = {
  ok: "bg-status-ok", warn: "bg-status-warn", err: "bg-status-err", info: "bg-status-info", idle: "bg-status-idle", ai: "bg-ai",
};

function fmtDate(iso: string): string {
  return new Intl.DateTimeFormat(intlTag(), { day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date(iso));
}

function touches(ev: MissionEvent, workerId: string, stepWorker: Map<string, string>): boolean {
  if (ev.type === "handoff") return ev.from === workerId || ev.to === workerId;
  if ("stepId" in ev) return stepWorker.get(ev.stepId) === workerId;
  return false;
}

export function HistoryTab({ worker }: { worker: Worker }) {
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const passed = useStore((s) => s.snapshot.passed);
  const missions = useStore((s) => s.missions);
  const rows = useMemo(() => demoExecutions(worker, missions.map((m) => m.title)), [worker, missions]);
  const stepWorker = useMemo(() => new Map(mission.steps.map((s) => [s.id, s.workerId] as const)), [mission]);
  const events = useMemo(() => passed.filter((ev) => touches(ev, worker.id, stepWorker)).reverse(), [passed, worker.id, stepWorker]);

  return (
    <div className="flex flex-col gap-5" data-testid="tab-history">
      <Section title={t(MSG.recentExecutions)} actions={<DemoBadge />} hint={t(MSG.recentHint)} testId="recent-executions">
        <table className="w-full border-separate border-spacing-0 text-xs">
          <thead>
            <tr className="text-left text-[10px] uppercase tracking-wide text-muted">
              <th scope="col" className="pb-1 font-medium">{t(MSG.colDate)}</th>
              <th scope="col" className="pb-1 font-medium">{t(MSG.colWorkflow)}</th>
              <th scope="col" className="pb-1 text-right font-medium">{t(MSG.colDuration)}</th>
              <th scope="col" className="pb-1 text-right font-medium">{t(MSG.colOutcome)}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-line-soft">
                <td className="py-1 font-mono tabular-nums text-ink-2">{fmtDate(r.date)}</td>
                <td className="py-1 text-ink">{t(r.workflow)}</td>
                <td className="py-1 text-right font-mono tabular-nums text-ink-2">{fmt.duration(r.durationMs)}</td>
                <td className="py-1 text-right"><Chip tone={r.ok ? "ok" : "err"} className="whitespace-nowrap">{t(r.ok ? MSG.outcomeOk : MSG.outcomeFailed)}</Chip></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>
      <Section title={t(MSG.missionEvents)} testId="mission-events">
        {events.length === 0 ? (
          <p className="m-0 text-sm text-muted">{t(MSG.noEvents)}</p>
        ) : (
          <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
            {events.map((ev, i) => {
              const tone = eventTone(ev);
              const highlight = ev.type === "approval.requested" || ev.type === "approval.decided" || ev.type === "step.failed";
              return (
                <li key={`${ev.t}-${ev.type}-${i}`} className={clsx("flex items-start gap-2 rounded-lg px-2 py-1 text-xs leading-4", highlight && (tone === "err" ? "bg-status-err-bg" : tone === "warn" ? "bg-status-warn-bg" : "bg-status-ok-bg"))}>
                  <span aria-hidden className={clsx("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", DOT[tone])} />
                  <span className="shrink-0 font-mono text-[10px] text-muted">{fmt.clock(mission.startedAt, ev.t)}</span>
                  <span className={highlight ? "text-ink" : "text-ink-2"}>{describeEvent(ev, workers, mission.steps, humans)}</span>
                </li>
              );
            })}
          </ol>
        )}
      </Section>
    </div>
  );
}
