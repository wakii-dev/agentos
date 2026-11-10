/**
 * Live Collaboration (meta-prompt §9): the workflow graph and the execution timeline, with the event
 * log one click away. Every click here also drives the 3D office through the store.
 */
import type { CSSProperties } from "react";
import { useNavigate } from "react-router-dom";
import { Rocket } from "lucide-react";
import { fmt, t, useLocale } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { Button, DemoBadge, Panel } from "@/ui/common";
import { Disclosure } from "@/ui/charts";
import { WorkflowDag } from "@/ui/collab/WorkflowDag";
import { GanttTimeline } from "@/ui/collab/GanttTimeline";
import { HandoffList } from "@/ui/collab/HandoffList";
import { EventList } from "@/ui/collab/EventList";
import { COLLAB } from "@/ui/collab/messages";
import { STEP_LABEL } from "@/ui/labels";

function Legend() {
  const items: { label: string; style: CSSProperties }[] = [
    { label: t(STEP_LABEL.running), style: { background: "var(--color-status-info)" } },
    { label: t(STEP_LABEL.succeeded), style: { background: "var(--color-status-ok)" } },
    { label: t(COLLAB.approvalWait), style: { background: "repeating-linear-gradient(45deg, var(--color-status-warn) 0 2px, var(--color-card-solid) 2px 6px)" } },
    { label: t(COLLAB.failedSegment), style: { background: "var(--color-status-err)" } },
  ];
  return (
    <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted" aria-label={t(COLLAB.timeline)}>
      {items.map((it) => <li key={it.label} className="flex items-center gap-1.5"><span aria-hidden className="h-2.5 w-3.5 rounded-[3px]" style={it.style} />{it.label}</li>)}
    </ul>
  );
}

function EventLog() {
  const mission = useStore(selectMission);
  const passed = useStore((s) => s.snapshot.passed);
  const workers = useStore((s) => s.workers);
  return (
    <Disclosure title={t(COLLAB.eventLog)} meta={fmt.int(passed.length)}>
      <EventList events={passed} mission={mission} workers={workers} newestFirst max={12} testId="collab-event-log" />
    </Disclosure>
  );
}

const H3 = "mb-1.5 text-[11px] uppercase tracking-wide text-muted";

export function CollaborationPanel() {
  useLocale();
  const navigate = useNavigate();
  const playback = useStore((s) => s.playback);
  return (
    <Panel title={t(COLLAB.title)} actions={<DemoBadge />} testId="collaboration-panel">
      <div className="space-y-4">
        {playback === "idle" && (
          <div className="flex items-center justify-between gap-2 rounded-xl bg-status-info-bg px-3 py-2 text-xs text-status-info">
            <p>{t(COLLAB.noMission)}</p>
            <Button size="sm" variant="primary" className="shrink-0 whitespace-nowrap" onClick={() => navigate("/mission")}><Rocket size={14} aria-hidden />{t(COLLAB.openMission)}</Button>
          </div>
        )}
        <section><h3 className={H3}>{t(COLLAB.dag)}</h3><WorkflowDag /></section>
        <section><h3 className={H3}>{t(COLLAB.timeline)}</h3><GanttTimeline /><Legend /></section>
        <HandoffList />
        <EventLog />
      </div>
    </Panel>
  );
}
