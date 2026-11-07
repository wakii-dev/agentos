/** Productivity: period metrics via workerEconomy — every number carries its provenance. */
import { useMemo } from "react";
import type { Worker } from "@/domain/types";
import { fmt, t } from "@/i18n";
import { Metric } from "@/ui/common";
import { economyOf } from "./economyModel";
import { PROFILE_MSG as MSG } from "./messages";

export function ProductivityTab({ worker }: { worker: Worker }) {
  const e = useMemo(() => economyOf(worker), [worker]);
  const s = worker.stats;
  const p = s.provenance;
  const pct = (v: number | null) => (v === null ? null : fmt.pct(v));
  return (
    <div className="grid grid-cols-2 gap-2" data-testid="tab-productivity">
      <Metric label={t(MSG.tasksCompleted)} value={fmt.int(e.tasksCompleted)} provenance={p} />
      <Metric label={t(MSG.successRate)} value={pct(e.successRate)} provenance={p} />
      <Metric label={t(MSG.failureRate)} value={pct(e.failureRate)} hint={`${fmt.int(s.tasksFailed)} / ${fmt.int(s.tasksCompleted + s.tasksFailed)}`} provenance={p} />
      <Metric label={t(MSG.avgExecution)} value={fmt.duration(s.avgExecutionMs)} provenance={p} />
      <Metric label={t(MSG.hoursSaved)} value={fmt.hours(e.humanHoursSaved)} provenance={p} />
      <Metric label={t(MSG.interventionRate)} value={pct(e.interventionRate)} hint={fmt.int(s.humanInterventions)} provenance={p} />
      <Metric
        label={t(MSG.approvalCompliance)}
        value={pct(e.approvalCompliance)}
        hint={s.approvalsRequested > 0 ? `${fmt.int(s.approvalsCompliant)} / ${fmt.int(s.approvalsRequested)}` : t(MSG.noApprovals)}
        provenance={p}
      />
      <Metric label={t(MSG.handoffs)} value={fmt.int(s.handoffs)} provenance={p} />
      <Metric label={t(MSG.workflows)} value={fmt.int(s.workflowsParticipated)} provenance={p} />
    </div>
  );
}
