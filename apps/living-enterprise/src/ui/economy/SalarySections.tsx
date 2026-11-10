/** Workforce Economy dimensions 1–3: Digital Salary, Digital Productivity, Digital Contribution. */
import { COMMON, fmt, t } from "@/i18n";
import type { DepartmentId } from "@/domain/types";
import { useStore } from "@/engine/store";
import { Metric } from "@/ui/common";
import { BarChart, CHART, Disclosure, INK, series, StackedBar, usd, type StackSeries } from "@/ui/charts";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { workingDays } from "./seeded";
import { groupByDepartment, type WorkerRow, type WorkforceEconomy } from "./useWorkforceEconomy";
import { ECON } from "./messages";

export const Hint = ({ children }: { children: string }) => <p className="text-[11px] leading-snug text-muted">{children}</p>;

const whole = (v: number) => usd(v, 0);

/**
 * Each cost keeps its colour whatever else is present. A series that is zero everywhere leaves the
 * stack and the legend (self-hosted models bill no LLM tokens). The flat allocated platform fee
 * recedes in the neutral tone so the cost drivers read first.
 */
function costSeries(groups: WorkerRow[][]): StackSeries[] {
  const sum = (rows: WorkerRow[], f: (r: WorkerRow) => number) => rows.reduce((a, r) => a + f(r), 0);
  const all: StackSeries[] = [
    { id: "llm", label: t(ECON.llm), color: series(1), values: groups.map((g) => sum(g, (r) => r.econ.llmCostUsd)) },
    { id: "infra", label: t(ECON.infra), color: series(2), values: groups.map((g) => sum(g, (r) => r.econ.infraCostUsd)) },
    { id: "tool", label: t(ECON.tool), color: series(3), values: groups.map((g) => sum(g, (r) => r.econ.toolCostUsd)) },
    { id: "platform", label: t(ECON.platform), color: INK.deemphasis, values: groups.map((g) => sum(g, (r) => r.econ.platformCostUsd)) },
  ];
  return all.filter((s) => s.values.some((v) => v > 0));
}

export function SalarySection({ wf }: { wf: WorkforceEconomy }) {
  const focusWorker = useStore((s) => s.focusWorker);
  const focusDepartment = useStore((s) => s.focusDepartment);
  const total = (rows: WorkerRow[]) => rows.reduce((a, r) => a + r.econ.totalCostUsd, 0);
  const groups = [...groupByDepartment(wf.rows).entries()].sort((a, b) => total(b[1]) - total(a[1]));
  const deptIds = groups.map(([id]) => id as DepartmentId);
  const byWorker = [...wf.rows].sort((a, b) => b.econ.totalCostUsd - a.econ.totalCostUsd);
  return (
    <Disclosure title={t(ECON.salary)} meta={whole(wf.kpis.totalCostUsd)} testId="economy-salary">
      <Hint>{t(ECON.salaryHint)}</Hint>
      {wf.kpis.llmCostUsd <= 0 && <Hint>{t(CHART.selfHostedWhy)}</Hint>}
      <StackedBar title={t(ECON.costByDept)} categories={deptIds.map((id) => t(DEPARTMENT_SHORT[id]))} series={costSeries(groups.map(([, rows]) => rows))} format={whole} labels="all" onSelect={(i) => focusDepartment(deptIds[i])} testId="chart-cost-by-dept" />
      <StackedBar title={t(ECON.salaryChart)} categories={byWorker.map((r) => r.worker.name)} series={costSeries(byWorker.map((r) => [r]))} format={whole} labels="all" onSelect={(i) => focusWorker(byWorker[i].worker.id)} testId="chart-salary" />
    </Disclosure>
  );
}

export function ProductivitySection({ wf }: { wf: WorkforceEconomy }) {
  const days = workingDays(wf.period.from, wf.period.to);
  const tasks = wf.kpis.tasksCompleted;
  const weighted = wf.rows.reduce((a, r) => a + r.worker.stats.avgExecutionMs * r.econ.tasksCompleted, 0);
  const avgMs = tasks > 0 ? weighted / tasks : null;
  return (
    <Disclosure title={t(ECON.productivity)} meta={t(ECON.tasksMeta, { n: fmt.int(tasks) })}>
      <Hint>{t(ECON.productivityHint)}</Hint>
      <div className="grid grid-cols-2 gap-1.5">
        <Metric size="sm" label={t(ECON.tasks)} value={fmt.int(tasks)} />
        <Metric size="sm" label={t(ECON.throughput)} value={days > 0 ? fmt.num(tasks / days, 1) : null} />
        <Metric size="sm" label={t(ECON.avgDuration)} value={avgMs === null ? null : fmt.duration(avgMs)} />
        <Metric size="sm" label={t(ECON.hoursSaved)} value={fmt.hours(wf.kpis.humanHoursSaved)} hint={t(COMMON.estimated)} />
      </div>
      <Hint>{t(ECON.workingDays, { n: days })}</Hint>
    </Disclosure>
  );
}

export function ContributionSection({ wf }: { wf: WorkforceEconomy }) {
  const focusWorker = useStore((s) => s.focusWorker);
  const selected = useStore((s) => s.selectedWorkerId);
  const rows = [...wf.rows].sort((a, b) => b.econ.businessValueUsd - a.econ.businessValueUsd);
  const idx = selected ? rows.findIndex((r) => r.worker.id === selected) : -1;
  return (
    <Disclosure title={t(ECON.contribution)} meta={whole(wf.kpis.businessValueUsd)}>
      <Hint>{t(ECON.contributionHint)}</Hint>
      <BarChart title={t(ECON.valueByWorker)} subtitle={t(COMMON.estimated)} categories={rows.map((r) => r.worker.name)} series={[{ id: "value", label: t(ECON.businessValue), values: rows.map((r) => r.econ.businessValueUsd) }]} format={whole} labels="all" emphasis={idx >= 0 ? idx : null} onSelect={(i) => focusWorker(rows[i].worker.id)} testId="chart-value-by-worker" />
    </Disclosure>
  );
}
