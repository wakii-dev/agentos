/** The events behind one result figure: when, which step, who, how much. Selecting a row rewinds the office there. */
import { fmt, t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { Provenance } from "@/ui/common";
import { costUsd, usd } from "@/ui/charts";
import { ActorName } from "@/ui/collab/HumanTag";
import { approverOf } from "@/ui/collab/people";
import { missionEconomy } from "@/domain/economics";
import { valueBasis } from "@/ui/economy/valueBasis";
import { basisText } from "@/ui/economy/ValueBasisLine";
import { traceMetric, type TraceKind } from "./trace";
import { useDiscreteSnapshot } from "./useDiscreteSnapshot";
import { MISSION } from "./messages";

const TITLE = { value: MISSION.traceValue, hours: MISSION.traceHours, tokens: MISSION.traceTokens, cost: MISSION.traceCost } as const;

export function TraceView({ kind }: { kind: TraceKind }) {
  const mission = useStore(selectMission);
  const snapshot = useDiscreteSnapshot();
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const seek = useStore((s) => s.seek);
  const trace = traceMetric(kind, mission, snapshot);
  const econ = missionEconomy(mission, snapshot);
  const llm = trace.rows.reduce((a, r) => a + (r.costUsd ?? 0), 0);
  const failed = snapshot.failedSteps > 0;
  const formula = (() => {
    switch (kind) {
      case "value": return t(failed ? MISSION.traceValueFailed : MISSION.traceValueHow, { n: trace.rows.length, basis: basisText(valueBasis(econ.timeSavedHours, econ.savingsUsd, econ.revenueUsd), "mission") ?? "" });
      case "hours": return t(failed ? MISSION.traceHoursFailed : MISSION.traceHoursHow, { manual: fmt.hours(trace.manualHours), human: fmt.hours(trace.humanHours), total: fmt.hours(trace.total) });
      case "tokens": return t(MISSION.traceTokensHow, { n: trace.rows.length, total: fmt.tokens(trace.total) });
      case "cost": return t(MISSION.traceCostHow, { total: costUsd(trace.total), llm: costUsd(llm), infra: usd(trace.infraCostUsd) });
    }
  })();
  const amount = (r: (typeof trace.rows)[number]) => {
    if (kind === "value") return usd(r.valueUsd ?? 0);
    if (kind === "tokens") return fmt.tokens(r.tokens ?? 0);
    if (kind === "cost") return costUsd(r.costUsd ?? 0);
    return "";
  };
  return (
    <section id="mission-trace" data-testid="mission-trace" className="space-y-2 rounded-xl border border-line-soft bg-card-2/30 p-3">
      <div className="flex items-center justify-between gap-2">
        <h4 className="text-xs font-medium text-ink">{t(TITLE[kind])}</h4>
        <Provenance kind="simulated" />
      </div>
      <p className="text-[11px] leading-snug text-ink-2">{formula}</p>
      {trace.rows.length > 0 && (
        <table className="w-full border-collapse text-[11px]">
          <caption className="sr-only">{t(TITLE[kind])}</caption>
          <tbody>
            {trace.rows.map((r, i) => {
              const clock = fmt.clock(mission.startedAt, r.t);
              const step = mission.steps.find((s) => s.id === r.stepId);
              const worker = workers.find((w) => w.id === r.workerId);
              const person = r.approver ? approverOf(r.approver, workers, humans) : null;
              return (
                <tr key={`${r.t}-${i}`} className="border-t border-line-soft">
                  <td className="whitespace-nowrap py-1 pr-2 align-top"><button type="button" aria-label={t(MISSION.traceJump, { clock })} onClick={() => seek(r.t)} className="font-mono text-[10px] text-accent hover:underline">{clock}</button></td>
                  <th scope="row" className="py-1 pr-2 text-left font-normal text-ink-2">{step ? t(step.name) : r.stepId}<span className="block text-[10px] text-muted">{person ? <ActorName actor={person} /> : worker?.name ?? r.workerId}</span></th>
                  {kind !== "hours" && <td className="whitespace-nowrap py-1 text-right align-top tabular-nums text-ink">{amount(r)}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}
