/** Workforce Economy dimensions 4–5: Digital Collaboration, Digital Trust. */
import clsx from "clsx";
import { COMMON, fmt, intlTag, t } from "@/i18n";
import { useStore } from "@/engine/store";
import { Metric } from "@/ui/common";
import { Disclosure } from "@/ui/charts";
import { approvalCompliance, humanInterventionRate, successRate } from "@/domain/economics";
import type { WorkforceEconomy } from "./useWorkforceEconomy";
import { Hint } from "./SalarySections";
import { ECON } from "./messages";

const pctOrNa = (v: number | null) => (v === null ? null : fmt.pct(v));
/** A column reads best with one number of decimals in every row. */
const pctFixed = (ratio: number) => `${new Intl.NumberFormat(intlTag(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(ratio * 100)}%`;

export function CollaborationSection({ wf }: { wf: WorkforceEconomy }) {
  const focusWorker = useStore((s) => s.focusWorker);
  const selected = useStore((s) => s.selectedWorkerId);
  const rows = wf.rows;
  const handoffs = rows.reduce((a, r) => a + r.worker.stats.handoffs, 0);
  const workflows = rows.reduce((a, r) => a + r.worker.stats.workflowsParticipated, 0);
  return (
    <Disclosure title={t(ECON.collaboration)} meta={t(ECON.handoffsMeta, { n: fmt.int(handoffs) })}>
      <Hint>{t(ECON.collaborationHint)}</Hint>
      <div className="grid grid-cols-2 gap-1.5">
        <Metric size="sm" label={t(ECON.handoffs)} value={fmt.int(handoffs)} />
        <Metric size="sm" label={t(ECON.workflows)} value={fmt.int(workflows)} />
      </div>
      <table className="w-full border-collapse text-xs">
        <caption className="sr-only">{t(ECON.collaboration)}</caption>
        <thead className="text-[10px] leading-tight text-muted">
          <tr><th scope="col" className="px-1 pb-1.5 text-left font-medium">{t(ECON.worker)}</th><th scope="col" className="px-1 pb-1.5 text-right font-medium">{t(ECON.handoffs)}</th><th scope="col" className="px-1 pb-1.5 text-right font-medium">{t(ECON.workflows)}</th><th scope="col" className="px-1 pb-1.5 text-right font-medium">{t(ECON.reliability)}</th></tr>
        </thead>
        <tbody>
          {[...rows].sort((a, b) => b.worker.stats.handoffs - a.worker.stats.handoffs).map((r) => (
            <tr key={r.worker.id} className={clsx("border-t border-line-soft", selected === r.worker.id && "bg-accent-soft")}>
              <th scope="row" className="px-1 py-1 text-left font-normal"><button type="button" title={r.worker.name} className="text-left leading-snug text-ink hover:underline" onClick={() => focusWorker(r.worker.id)}>{r.worker.name}</button></th>
              <td className="px-1 py-1 text-right tabular-nums text-ink">{fmt.int(r.worker.stats.handoffs)}</td>
              <td className="px-1 py-1 text-right tabular-nums text-ink">{fmt.int(r.worker.stats.workflowsParticipated)}</td>
              <td className="px-1 py-1 text-right tabular-nums text-ink">{r.econ.failureRate === null ? t(COMMON.na) : pctFixed(1 - r.econ.failureRate)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Disclosure>
  );
}

export function TrustSection({ wf }: { wf: WorkforceEconomy }) {
  const rows = wf.rows;
  const done = rows.reduce((a, r) => a + r.econ.tasksCompleted, 0);
  const failed = rows.reduce((a, r) => a + r.worker.stats.tasksFailed, 0);
  const interventions = rows.reduce((a, r) => a + r.worker.stats.humanInterventions, 0);
  const requested = rows.reduce((a, r) => a + r.worker.stats.approvalsRequested, 0);
  const compliant = rows.reduce((a, r) => a + r.worker.stats.approvalsCompliant, 0);
  const sr = successRate(done, failed);
  const compliance = approvalCompliance(compliant, requested);
  return (
    <Disclosure title={t(ECON.trust)} meta={compliance === null ? undefined : t(ECON.complianceMeta, { v: fmt.pct(compliance) })}>
      <Hint>{t(ECON.trustHint)}</Hint>
      <div className="grid grid-cols-2 gap-1.5">
        <div className="col-span-2"><Metric size="sm" label={t(ECON.compliance)} value={pctOrNa(compliance)} /></div>
        <Metric size="sm" label={t(ECON.failure)} value={sr === null ? null : fmt.pct(1 - sr)} />
        <Metric size="sm" label={t(ECON.intervention)} value={pctOrNa(humanInterventionRate(interventions, done + failed))} />
      </div>
    </Disclosure>
  );
}
