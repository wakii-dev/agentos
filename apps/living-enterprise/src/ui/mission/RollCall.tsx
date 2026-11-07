/**
 * The roll call: one chip per digital worker the coordinator calls, lit the moment their name is
 * called (`summoned`), with what they do (skill type, in plain words) and the step they will own.
 * Presentational: the order and the lit set come from the store (commission.workerIds).
 */
import clsx from "clsx";
import { Check } from "lucide-react";
import type { Mission, Worker } from "@/domain/types";
import { t } from "@/i18n";
import { AvatarDisc } from "@/ui/shell/AvatarDisc";
import { skillTypeLabel } from "@/ui/profile/glossary";
import type { RollCallEntry } from "./commissionSequence";
import { COMMAND } from "./messages";

export function RollCall({ mission, entries, workers, summoned, testId = "roll-call" }: {
  mission: Pick<Mission, "steps">;
  entries: readonly RollCallEntry[];
  workers: readonly Worker[];
  /** Ids called so far, in order. */
  summoned: readonly string[];
  testId?: string;
}) {
  const lit = new Set(summoned);
  return (
    <div data-testid={testId}>
      <div className="flex items-center justify-between gap-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">
        <span>{t(COMMAND.rollCall)}</span>
        <span data-testid="roll-call-count" className="tabular-nums text-ink-2">{t(COMMAND.summoned, { n: Math.min(summoned.length, entries.length), total: entries.length })}</span>
      </div>
      <ol className="mt-1 grid grid-cols-1 gap-1 sm:grid-cols-2" aria-label={t(COMMAND.rollCall)}>
        {entries.map((entry) => {
          const w = workers.find((x) => x.id === entry.workerId);
          const step = mission.steps[entry.stepIndex - 1];
          const on = lit.has(entry.workerId);
          return (
            <li
              key={entry.workerId}
              data-testid={`roll-call-${entry.workerId}`}
              data-summoned={on ? "true" : "false"}
              aria-current={on && summoned[summoned.length - 1] === entry.workerId ? "true" : undefined}
              className={clsx(
                "flex items-start gap-2 rounded-xl border px-2 py-1 transition-all duration-300",
                on ? "border-ai/50 bg-ai-soft shadow-[var(--shadow-glow-ai)]" : "border-line-soft bg-card-2/40 opacity-50",
              )}
            >
              {w && <AvatarDisc name={w.name} kind={w.kind} look={w.look} size="sm" glow={on} />}
              <span className="min-w-0 flex-1">
                <span className="flex items-start gap-1.5">
                  <span className="text-[12.5px] font-medium leading-snug text-ink [overflow-wrap:anywhere]">{w?.name ?? entry.workerId}</span>
                  {on && <Check aria-hidden size={12} className="mt-0.5 shrink-0 text-ai" />}
                </span>
                {/* Wraps, never cut mid-word: the step a colleague owns is read whole. */}
                <span className="block text-[11px] leading-snug text-ink-2 [overflow-wrap:anywhere] [text-wrap:pretty]">
                  {w?.skillTypes[0] ? t(skillTypeLabel(w.skillTypes[0])) : ""}
                  {step && <span className="text-muted"> · {t(COMMAND.owns, { n: entry.stepIndex, step: t(step.name) })}</span>}
                </span>
              </span>
              {!on && <span className="shrink-0 self-start text-[10px] uppercase tracking-wide text-muted">{t(COMMAND.waitingCall)}</span>}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
