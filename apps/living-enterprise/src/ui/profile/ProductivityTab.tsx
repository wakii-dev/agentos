/**
 * Productivity: period metrics via workerEconomy — every number carries its provenance. A number the source did not
 * report (Live: everything but runs and workflows, `reportedStat`) is N/A, never a placeholder 0 (R-28).
 */
import { useMemo } from "react";
import { reportedStat, type StatGroup, type Worker } from "@/domain/types";
import { fmt, t } from "@/i18n";
import { Metric } from "@/ui/common";
import { economyOf } from "./economyModel";
import { PROFILE_MSG as MSG } from "./messages";

export function ProductivityTab({ worker }: { worker: Worker }) {
  const e = useMemo(() => economyOf(worker), [worker]);
  const s = worker.stats;
  const p = s.provenance;
  const has = (g: StatGroup) => reportedStat(s, g);
  const pct = (v: number | null) => (v === null ? null : fmt.pct(v));
  const tasks = has("tasks");
  return (
    <div className="grid grid-cols-2 gap-2" data-testid="tab-productivity">
      <Metric label={t(MSG.tasksCompleted)} value={tasks ? fmt.int(e.tasksCompleted) : null} provenance={p} />
      <Metric label={t(MSG.successRate)} value={tasks ? pct(e.successRate) : null} provenance={p} />
      <Metric label={t(MSG.failureRate)} value={tasks ? pct(e.failureRate) : null} hint={tasks ? `${fmt.int(s.tasksFailed)} / ${fmt.int(s.tasksCompleted + s.tasksFailed)}` : undefined} provenance={p} />
      <Metric label={t(MSG.avgExecution)} value={has("duration") ? fmt.duration(s.avgExecutionMs) : null} provenance={p} />
      <Metric label={t(MSG.hoursSaved)} value={has("hoursSaved") ? fmt.hours(e.humanHoursSaved) : null} provenance={p} />
      <Metric label={t(MSG.interventionRate)} value={has("interventions") && tasks ? pct(e.interventionRate) : null} hint={has("interventions") ? fmt.int(s.humanInterventions) : undefined} provenance={p} />
      <Metric
        label={t(MSG.approvalCompliance)}
        value={has("approvals") ? pct(e.approvalCompliance) : null}
        hint={!has("approvals") ? undefined : s.approvalsRequested > 0 ? `${fmt.int(s.approvalsCompliant)} / ${fmt.int(s.approvalsRequested)}` : t(MSG.noApprovals)}
        provenance={p}
      />
      <Metric label={t(MSG.handoffs)} value={has("handoffs") ? fmt.int(s.handoffs) : null} provenance={p} />
      <Metric label={t(MSG.workflows)} value={has("workflows") ? fmt.int(s.workflowsParticipated) : null} provenance={p} />
    </div>
  );
}
