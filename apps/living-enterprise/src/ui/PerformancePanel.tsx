/**
 * Performance: productivity of the roster (meta-prompt §10). Hours saved is the key chart; the
 * sortable table, overall success and the 12-week small multiples sit one click below it.
 */
import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import clsx from "clsx";
import { COMMON, fmt, intlTag, t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { reportedStat } from "@/domain/types";
import { DemoBadge, Panel, Provenance } from "@/ui/common";
import { BarChart, Disclosure, Donut } from "@/ui/charts";
import { KIND_LABEL } from "@/ui/labels";
import { useWorkforceEconomy, type WorkerRow } from "@/ui/economy/useWorkforceEconomy";
import { TrendMultiples } from "@/ui/economy/TrendMultiples";
import { LiveNotice } from "@/ui/economy/LiveNotice";
import { LIVE_NOTE, PERF } from "@/ui/economy/messages";

type Col = "name" | "kind" | "tasks" | "success" | "avgExec" | "hours" | "intervention";
const COLS: { id: Col; label: keyof typeof PERF; full?: keyof typeof PERF; numeric: boolean }[] = [
  { id: "name", label: "colName", numeric: false }, { id: "kind", label: "colKind", numeric: false }, { id: "tasks", label: "colTasks", numeric: true },
  { id: "success", label: "colSuccess", numeric: true }, { id: "avgExec", label: "colAvgExec", numeric: true }, { id: "hours", label: "colHoursShort", full: "colHours", numeric: true }, { id: "intervention", label: "colIntervention", numeric: true },
];

function sortValue(r: WorkerRow, col: Col): number | string {
  switch (col) {
    case "name": return r.worker.name;
    case "kind": return r.worker.kind;
    case "tasks": return r.econ.tasksCompleted;
    case "success": return r.econ.successRate ?? -1;
    case "avgExec": return r.worker.stats.avgExecutionMs;
    case "hours": return r.econ.humanHoursSaved;
    case "intervention": return r.econ.interventionRate ?? -1;
  }
}

function formatDate(iso: string): string {
  if (!iso) return t(COMMON.na);
  return new Intl.DateTimeFormat(intlTag(), { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(iso));
}

const CELL = "whitespace-nowrap px-1 py-1.5 text-right tabular-nums text-ink";

export function PerformancePanel() {
  useLocale();
  const { rows, kpis, period } = useWorkforceEconomy();
  const selectedWorkerId = useStore((s) => s.selectedWorkerId);
  const focusWorker = useStore((s) => s.focusWorker);
  const demo = useStore((s) => s.mode === "demo");
  const [sort, setSort] = useState<{ col: Col; dir: 1 | -1 }>({ col: "tasks", dir: -1 });
  const sorted = useMemo(() => [...rows].sort((a, b) => {
    const va = sortValue(a, sort.col);
    const vb = sortValue(b, sort.col);
    const c = typeof va === "string" && typeof vb === "string" ? va.localeCompare(vb) : Number(va) - Number(vb);
    return c * sort.dir;
  }), [rows, sort]);
  const toggleSort = (col: Col) => setSort((s) => ({ col, dir: s.col === col ? (s.dir === 1 ? -1 : 1) : -1 }));
  const na = t(COMMON.na);

  const totalDone = rows.reduce((a, r) => a + r.econ.tasksCompleted, 0);
  const totalFailed = rows.reduce((a, r) => a + r.worker.stats.tasksFailed, 0);
  const intervened = rows.reduce((a, r) => a + Math.min(r.worker.stats.humanInterventions, r.econ.tasksCompleted), 0);
  const outcomeSlices = [
    { id: "ok", label: t(PERF.outcomeOk), value: totalDone - intervened, color: "var(--color-status-ok)" },
    { id: "intervened", label: t(PERF.outcomeIntervened), value: intervened, color: "var(--color-status-warn)" },
    { id: "failed", label: t(PERF.outcomeFailed), value: totalFailed, color: "var(--color-status-err)" },
  ];
  const success = kpis.successRate === null ? na : fmt.pct(kpis.successRate);
  const ranked = useMemo(() => [...rows].sort((a, b) => b.econ.humanHoursSaved - a.econ.humanHoursSaved), [rows]);
  const emphasis = selectedWorkerId ? ranked.findIndex((r) => r.worker.id === selectedWorkerId) : -1;
  const subtitle = <>{t(PERF.periodLabel)} <span className="whitespace-nowrap">{formatDate(period.from)} → {formatDate(period.to)}</span></>;

  return (
    <Panel title={t(PERF.title)} subtitle={subtitle} actions={<>{demo && <DemoBadge />}<Provenance kind={kpis.provenance} /></>} testId="performance-panel">
      <div className="space-y-3">
        {!demo && <LiveNotice>{t(LIVE_NOTE.roster)}</LiveNotice>}
        {demo && <BarChart title={t(PERF.hoursByWorker)} categories={ranked.map((r) => r.worker.name)} series={[{ id: "hours", label: t(PERF.colHours), values: ranked.map((r) => r.econ.humanHoursSaved) }]} format={fmt.hours} labels="all" emphasis={emphasis >= 0 ? emphasis : null} onSelect={(i) => focusWorker(ranked[i].worker.id)} testId="chart-hours-by-worker" />}
        <Disclosure title={t(PERF.roster)} meta={fmt.int(rows.length)} defaultOpen={!demo}>
          <div className="scroll-thin overflow-x-auto" data-testid="performance-table">
            <table className="w-full border-collapse text-[11px]" aria-label={t(PERF.roster)}>
              <thead className="text-[10px] leading-tight text-muted">
                <tr>
                  {COLS.map((c) => (
                    <th key={c.id} scope="col" aria-sort={sort.col === c.id ? (sort.dir === 1 ? "ascending" : "descending") : "none"} className={clsx("px-1 pb-1.5 align-bottom font-medium", c.numeric ? "text-right" : "text-left")}>
                      <button type="button" onClick={() => toggleSort(c.id)} aria-label={t(PERF.sortBy, { col: t(PERF[c.full ?? c.label]) })} title={t(PERF[c.full ?? c.label])} className={clsx("inline-flex items-center gap-0.5 hover:text-ink", c.numeric && "text-right")}>
                        {t(PERF[c.label])}
                        {sort.col === c.id && (sort.dir === 1 ? <ArrowUp size={11} aria-hidden className="shrink-0" /> : <ArrowDown size={11} aria-hidden className="shrink-0" />)}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sorted.map((r) => {
                  const sel = r.worker.id === selectedWorkerId;
                  return (
                    <tr key={r.worker.id} className={clsx("border-t border-line-soft", sel && "bg-accent-soft")}>
                      <th scope="row" className="w-full px-1 py-1.5 text-left font-normal">
                        <button type="button" title={r.worker.name} onClick={() => focusWorker(r.worker.id)} aria-pressed={sel} className="text-left leading-snug text-ink hover:underline">{r.worker.name}</button>
                      </th>
                      <td title={t(KIND_LABEL[r.worker.kind])} className={clsx("whitespace-nowrap px-1 py-1.5", r.worker.kind === "ai" ? "text-ai" : r.worker.kind === "automation" ? "text-automation" : "text-muted")}>{r.worker.kind === "unknown" ? na : t(r.worker.kind === "ai" ? PERF.kindAi : PERF.kindAutomation)}</td>
                      <td className={CELL}>{reportedStat(r.worker.stats, "tasks") ? fmt.int(r.econ.tasksCompleted) : na}</td>
                      <td className={CELL}>{r.econ.successRate === null || !reportedStat(r.worker.stats, "tasks") ? na : fmt.pct(r.econ.successRate)}</td>
                      <td className={CELL}>{demo ? fmt.duration(r.worker.stats.avgExecutionMs) : na}</td>
                      <td className={CELL}>{demo ? fmt.hours(r.econ.humanHoursSaved) : na}</td>
                      <td className={CELL}>{!demo || r.econ.interventionRate === null ? na : fmt.pct(r.econ.interventionRate)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Disclosure>
        <Disclosure title={t(PERF.outcomes)} meta={success}>
          <Donut subtitle={t(PERF.outcomesHint)} slices={outcomeSlices} format={fmt.int} hero={{ value: success, label: t(PERF.successRate) }} provenance={kpis.provenance} testId="chart-outcomes" />
        </Disclosure>
        {demo && (
          <Disclosure title={t(PERF.trendLabel)}>
            <TrendMultiples rows={rows} period={period} />
          </Disclosure>
        )}
      </div>
    </Panel>
  );
}
