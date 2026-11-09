/**
 * The AI Coordinator mobilises the team, on the stage: the executive's words, then the plan appearing
 * line by line while step 1 (the coordinator decomposing) runs, then the roll call lighting each
 * colleague as they are called. Reads `commission` and plays nothing itself: useCommissionSequence
 * moves the phases, this only shows where they stand. Never takes the pointer.
 *
 * Once the plan is complete the lines fold into one row of numbered step marks (the plan was read as
 * it formed; the roll call is now the thing to watch), so the whole card fits the stage at 1280×720
 * and no roll-call row ends up under the timeline. Nothing is truncated: long step names wrap.
 */
import { useEffect, useMemo, useRef } from "react";
import { motion } from "motion/react";
import { Sparkles } from "lucide-react";
import { selectMission, useStore } from "@/engine/store";
import { t, useLocale } from "@/i18n";
import { AvatarDisc } from "@/ui/shell/AvatarDisc";
import { DemoBadge } from "@/ui/common";
import { InitialsDisc } from "./StepRow";
import { RollCall } from "./RollCall";
import { coordinatorOf, rollCallOrder, visiblePlanLines } from "./commissionSequence";
import { useElapsed, useReduced } from "./useCommissionSequence";
import { COMMAND } from "./messages";

const PHASE_COPY = { briefing: COMMAND.briefing, planning: COMMAND.planning, mobilizing: COMMAND.mobilizing } as const;

export function MobilisationSequence() {
  useLocale();
  const reduced = useReduced();
  const rollCallRef = useRef<HTMLDivElement>(null);
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const phase = useStore((s) => s.commission.phase);
  const prompt = useStore((s) => s.commission.prompt);
  const summoned = useStore((s) => s.commission.workerIds);
  const planning = phase === "planning" || phase === "mobilizing";
  const elapsed = useElapsed(phase === "planning");
  // A small integer: re-renders when a line appears, not on every clock tick.
  const lines = useStore((s) => (phase === "briefing" ? 0 : phase === "planning" ? visiblePlanLines(selectMission(s), s.tMs, reduced ? Infinity : elapsed) : selectMission(s).steps.length));
  const coordinator = coordinatorOf(mission, workers);
  const entries = useMemo(() => rollCallOrder(mission), [mission]);
  const byId = useMemo(() => new Map(workers.map((w) => [w.id, w])), [workers]);
  // Belt and braces for a plan longer than the stage: the roll call is what the executive watches now.
  useEffect(() => { if (phase === "mobilizing") rollCallRef.current?.scrollIntoView?.({ block: "nearest" }); }, [phase]);
  if (phase !== "briefing" && !planning) return null;
  const appear = reduced ? { initial: false as const } : { initial: { opacity: 0, y: 6 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.35 } };

  return (
    <motion.section
      data-testid="mobilisation"
      data-phase={phase}
      aria-live="polite"
      initial={reduced ? false : { opacity: 0, scale: 0.98 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: reduced ? 0 : 0.4 }}
      className="glass-strong scroll-thin pointer-events-auto min-h-0 w-full overflow-y-auto rounded-[var(--radius-card)] px-5 py-3.5"
    >
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-1.5 whitespace-nowrap text-[10px] font-semibold uppercase tracking-[0.14em] text-human">
          <Sparkles aria-hidden className="h-3.5 w-3.5" />{t(COMMAND.composerTitleWork)}
        </span>
        <DemoBadge />
      </div>
      <blockquote data-testid="mobilisation-prompt" className="m-0 mt-1 border-l-2 border-human pl-3 text-[14px] font-medium leading-snug text-ink [text-wrap:pretty]">{prompt}</blockquote>

      <div className="mt-2.5 flex items-center gap-2.5">
        {coordinator && <AvatarDisc name={coordinator.name} kind={coordinator.kind} look={coordinator.look} size="md" />}
        <div className="min-w-0">
          <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-ai">{t(COMMAND.coordinator)}</div>
          <p data-testid="mobilisation-status" className="m-0 text-[13px] leading-snug text-ink">
            <span className="font-medium">{coordinator?.name}</span> {t(PHASE_COPY[phase])}
          </p>
        </div>
      </div>

      {phase === "planning" && (
        <div className="mt-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{t(COMMAND.planTitle)}</div>
          <ol data-testid="mobilisation-plan" className="relative mt-1 list-none space-y-0.5 p-0 before:absolute before:bottom-3 before:left-[10px] before:top-3 before:w-px before:bg-line-strong">
            {mission.steps.slice(0, lines).map((step, i) => {
              const w = byId.get(step.workerId);
              return (
                <motion.li key={step.id} {...appear} data-testid="plan-line" className="relative flex items-start gap-2.5 text-[12.5px] leading-5">
                  <InitialsDisc name={w?.name ?? "?"} color={w?.look.accent ?? "var(--color-muted)"} size={20} />
                  <span className="min-w-0 flex-1 text-ink [overflow-wrap:anywhere] [text-wrap:pretty]">{i + 1}. {t(step.name)}</span>
                  <span className="shrink-0 max-w-[40%] text-right text-[11px] text-ink-2 [overflow-wrap:anywhere]">{w?.name}</span>
                </motion.li>
              );
            })}
          </ol>
        </div>
      )}

      {phase === "mobilizing" && (
        <>
          {/* The plan, folded: one mark per step, in the owner's colour; the full lines were read as they formed. */}
          <motion.div {...appear} data-testid="mobilisation-plan-folded" className="mt-2.5 flex items-center gap-2.5">
            <span className="shrink-0 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{t(COMMAND.planFolded, { n: mission.steps.length })}</span>
            <ol className="m-0 flex min-w-0 flex-1 list-none flex-wrap items-center gap-1 p-0" aria-label={t(COMMAND.planTitle)}>
              {mission.steps.map((step, i) => {
                const w = byId.get(step.workerId);
                return (
                  <li key={step.id} data-testid="plan-mark" title={`${i + 1}. ${t(step.name)} · ${w?.name ?? ""}`} className="inline-flex h-5 min-w-5 items-center justify-center rounded-full px-1 text-[10px] font-semibold tabular-nums text-bg" style={{ background: w?.look.accent ?? "var(--color-muted)" }}>
                    {i + 1}<span className="sr-only">. {t(step.name)} · {w?.name}</span>
                  </li>
                );
              })}
            </ol>
          </motion.div>
          <motion.div {...appear} ref={rollCallRef} className="mt-2.5 border-t border-line pt-2.5">
            <RollCall mission={mission} entries={entries} workers={workers} summoned={summoned} />
          </motion.div>
        </>
      )}
    </motion.section>
  );
}
