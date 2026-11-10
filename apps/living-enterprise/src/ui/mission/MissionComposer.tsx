/**
 * Mission Control's frame around the detail view. Giving a mission happens on the stage (the command
 * bar, ui/mission/CommandBar.tsx): this panel opens it, and otherwise shows what was given, the plan,
 * the trace and the results. The scenario list stays here so a presenter can pick and run a script
 * directly; that run goes through the same commission as the stage, so the office mobilises the same
 * way. Subscribes to missions/missionId/playback/mode/commission only, never to `tMs`.
 */
import { missionRunMs } from "@/ui/shell/missionStatus";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { ListChecks, Play, Sparkles, Workflow } from "lucide-react";
import clsx from "clsx";
import { fmt, t, useLocale } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { DEPARTMENT_BY_ID } from "@/demo/departments";
import { Button } from "@/ui/common";
import { Disclosure } from "@/ui/charts";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { COMMAND, MISSION } from "./messages";

function ScenarioList() {
  const missions = useStore((s) => s.missions);
  const missionId = useStore((s) => s.missionId);
  const selectMissionAction = useStore((s) => s.selectMission);
  return (
    <ul className="space-y-1" aria-label={t(MISSION.templates)}>
      {missions.map((m) => {
        const active = m.id === missionId;
        return (
          <li key={m.id}>
            <button
              type="button" aria-pressed={active} onClick={() => selectMissionAction(m.id)} data-testid={`mission-template-${m.id}`}
              className={clsx("flex w-full items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left transition hover:bg-card-2", active ? "border-accent/60 bg-accent-soft" : "border-line-soft")}
            >
              <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ background: DEPARTMENT_BY_ID[m.department].color }} />
              <span className="sr-only">{t(DEPARTMENT_SHORT[m.department])}</span>
              <span title={t(m.prompt)} className="min-w-0 flex-1 truncate text-xs font-medium text-ink">{t(m.title)}</span>
              <span className="shrink-0 text-[11px] text-muted">{fmt.duration(missionRunMs(m))} · {t(MISSION.stepsCount, { n: m.steps.length })}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export function MissionComposer({ showResults, onToggleResults, children }: { showResults: boolean; onToggleResults: () => void; /** The plan and results, once a mission has started. */ children?: ReactNode }) {
  useLocale();
  const navigate = useNavigate();
  const mission = useStore(selectMission);
  const playback = useStore((s) => s.playback);
  const live = useStore((s) => s.mode === "live");
  const given = useStore((s) => (s.commission.phase !== "idle" ? s.commission.prompt : ""));
  const giveMission = useStore((s) => s.giveMission);
  const openCommandBar = useStore((s) => s.openCommandBar);
  const setPanelOpen = useStore((s) => s.setPanelOpen);
  const idle = playback === "idle";
  // Partial results: only once a step is done. A finished run shows its results by itself.
  const canPeek = useStore((s) => s.snapshot.completedSteps > 0 && s.snapshot.status !== "finished");
  const instruction = given || t(mission.prompt);
  // The same commission as the stage; the reader keeps the detail view they are looking at.
  const runScenario = () => { giveMission(mission.id, t(mission.prompt)); setPanelOpen(true); };
  const note = <p className="text-[11px] leading-snug text-muted" data-testid="mission-demo-note">{t(live ? MISSION.liveDisabled : MISSION.demoNote)}</p>;
  const disabledTitle = live ? t(MISSION.liveDisabled) : undefined;
  const onStage = (
    <Button variant="primary" size={idle ? "lg" : "sm"} className={clsx("whitespace-nowrap", idle && "w-full")} data-testid="open-command-bar" disabled={live} title={disabledTitle} onClick={() => openCommandBar()}>
      <Sparkles size={idle ? 16 : 14} aria-hidden />{t(idle ? COMMAND.openOnStage : COMMAND.newMission)}
    </Button>
  );

  if (idle) {
    return (
      <div className="space-y-3">
        <p className="text-[13px] leading-snug text-ink-2" data-testid="mission-empty">{t(live ? COMMAND.liveWhy : COMMAND.noMission)}</p>
        {onStage}
        <Disclosure title={t(COMMAND.scenarios)} defaultOpen testId="mission-scenarios">
          <ScenarioList />
          <Button size="sm" className="w-full whitespace-nowrap" data-testid="start-mission" disabled={live} title={disabledTitle} onClick={runScenario}>
            <Play size={14} aria-hidden />{t(COMMAND.runScenario)}
          </Button>
        </Disclosure>
        {note}
        {children}
      </div>
    );
  }

  // Started: the instruction stays in view and the plan takes the centre of the panel.
  return (
    <div className="space-y-4">
      <figure data-testid="mission-instruction" className="rounded-r-xl border-l-2 border-accent bg-card-2/40 py-2 pl-3 pr-2.5">
        <figcaption className="text-[11px] text-muted">{t(MISSION.instruction)}</figcaption>
        <blockquote className="mt-0.5 text-[13px] leading-snug text-ink">{instruction}</blockquote>
        <p className="mt-1 truncate text-[11px] text-muted" title={t(mission.title)}>{t(MISSION.instructionScript, { title: t(mission.title) })}</p>
      </figure>
      {children}
      <div className="flex gap-1.5">
        {onStage}
        <Button size="sm" className="flex-1 whitespace-nowrap" onClick={() => navigate("/collaboration")}>
          <Workflow size={14} aria-hidden />{t(MISSION.executionDetails)}
        </Button>
        {canPeek && (
          <Button size="sm" className="flex-1 whitespace-nowrap" aria-pressed={showResults} onClick={onToggleResults} data-testid="mission-results-toggle">
            <ListChecks size={14} aria-hidden />{t(showResults ? MISSION.hideResults : MISSION.resultsSoFar)}
          </Button>
        )}
      </div>
      <Disclosure title={t(MISSION.composerOther)} testId="mission-scenarios">
        <ScenarioList />
        <Button size="sm" className="w-full whitespace-nowrap" data-testid="start-mission" disabled={live} title={disabledTitle} onClick={runScenario}>
          <Play size={14} aria-hidden />{t(MISSION.restart)}
        </Button>
      </Disclosure>
      {note}
    </div>
  );
}
