/** Live plan: progress, four economy tiles and one StepRow per step (discrete snapshot subscription). */
import { useMemo } from "react";
import { COMMON, fmt, t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { missionEconomy } from "@/domain/economics";
import { Metric, Provenance } from "@/ui/common";
import { costUsd, usd } from "@/ui/charts";
import { actorText, approverOf } from "@/ui/collab/people";
import { revealedSteps } from "./planReveal";
import { StepRow } from "./StepRow";
import { useDiscreteSnapshot } from "./useDiscreteSnapshot";
import { MISSION } from "./messages";

export function PlanView() {
  const mission = useStore(selectMission);
  const snapshot = useDiscreteSnapshot();
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const selectedWorkerId = useStore((s) => s.selectedWorkerId);
  const focusWorker = useStore((s) => s.focusWorker);
  const byId = useMemo(() => new Map(workers.map((w) => [w.id, w])), [workers]);
  const econ = missionEconomy(mission, snapshot);
  const total = mission.steps.length;
  const done = snapshot.completedSteps;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const finished = snapshot.status === "finished";
  // Returns a small integer, so this re-renders when a step appears, not on every clock tick.
  const revealed = useStore((s) => revealedSteps(selectMission(s), s.tMs));
  // A mission the executive started waits at its approval gate; autopilot and presentation play through.
  const held = useStore((s) => !s.autoPilot && !s.presentation.active);

  return (
    <div className="space-y-4" data-testid="mission-plan">
      <div>
        <div aria-live="polite" className="flex items-baseline justify-between gap-2" data-testid="plan-heading">
          <h3 className="m-0 text-sm font-semibold text-ink">{revealed < total ? t(MISSION.planning) : t(MISSION.plan)}</h3>
          <span className="shrink-0 text-[11px] tabular-nums text-muted">{t(MISSION.progressOf, { done, total })}</span>
        </div>
        <div
          role="progressbar" aria-label={t(MISSION.progress)} aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-valuetext={`${pct}%`}
          data-testid="mission-progress" className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-card-2"
        >
          <div className="h-full rounded-full bg-accent transition-[width] duration-300" style={{ width: `${pct}%` }} />
        </div>
      </div>

      {/* The decomposition: who does what, in order, joined by a line. */}
      <ol className="relative list-none space-y-1.5 p-0 before:absolute before:bottom-4 before:left-[23px] before:top-4 before:w-px before:bg-line-strong">
        {mission.steps.slice(0, revealed).map((step, i) => {
          const snap = snapshot.steps[step.id];
          const who = snap.approval ? approverOf(snap.approval, workers, humans) : null;
          return <StepRow key={step.id} step={step} index={i} snap={snap} worker={byId.get(step.workerId)} mission={mission} selected={selectedWorkerId === step.workerId} held={held} approver={who ? actorText(who) : ""} onFocus={focusWorker} />;
        })}
      </ol>

      {!finished && (
        <div>
          <div className="mb-1.5 flex items-center gap-2 text-[11px] uppercase tracking-wide text-muted">{t(MISSION.economyLive)}<Provenance kind="simulated" /></div>
          <div className="grid grid-cols-2 gap-1.5">
            <Metric size="sm" label={t(COMMON.tokens)} value={fmt.tokens(econ.totalTokens)} />
            <Metric size="sm" label={t(MISSION.totalCost)} value={costUsd(econ.totalCostUsd)} hint={t(MISSION.costSplit, { llm: costUsd(econ.llmCostUsd), infra: usd(econ.infraCostUsd) })} />
          </div>
        </div>
      )}
    </div>
  );
}
