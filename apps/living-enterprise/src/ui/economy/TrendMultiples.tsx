/**
 * Small multiples: one 12-week sparkline per worker. Each uses its own y scale because the
 * question is the shape of the trend; exact values are in the tooltip and the table twin. DEMO
 * only: the curve is seeded from period stats, so Live Mode never renders it.
 */
import { useMemo } from "react";
import { fmt, t } from "@/i18n";
import { useStore } from "@/engine/store";
import { ChartFrame, Sparkline, useTooltip } from "@/ui/charts";
import { dayLabels, seededSeries } from "./seeded";
import type { WorkerRow } from "./useWorkforceEconomy";
import { PERF } from "./messages";

const WEEKS = 12;

export function TrendMultiples({ rows, period }: { rows: WorkerRow[]; period: { from: string; to: string } }) {
  const focusWorker = useStore((s) => s.focusWorker);
  const tt = useTooltip();
  const weeks = useMemo(() => Array.from({ length: WEEKS }, (_, i) => `W${i + 1}`), []);
  const trends = useMemo(() => {
    // Scale so a week reads on the same level as the period total (period = N/7 weeks).
    const weeksInPeriod = Math.max(1, dayLabels(period.from, period.to).length / 7);
    return rows.map((r) => seededSeries(`trend:${r.worker.id}`, WEEKS, (r.econ.tasksCompleted / weeksInPeriod) * WEEKS, { noise: 0.3, trend: 0.25 }).map(Math.round));
  }, [rows, period]);
  const title = t(PERF.trendLabel);
  return (
    <ChartFrame
      subtitle={t(PERF.trendHint)} provenance="simulated" demo tooltip={tt.tip} testId="chart-trends"
      table={{ caption: title, columns: [t(PERF.colName), ...weeks], rows: rows.map((r, i) => [r.worker.name, ...trends[i].map(fmt.int)]) }}
    >
      {() => (
        <ul className="space-y-1">
          {rows.map((r, i) => (
            <li key={r.worker.id} className="flex items-center justify-between gap-2">
              <button type="button" title={r.worker.name} onClick={() => focusWorker(r.worker.id)} className="min-w-0 truncate text-left text-[11px] text-ink-2 hover:underline">{r.worker.name}</button>
              <Sparkline values={trends[i]} labels={weeks} format={fmt.int} width={72} height={22} label={`${r.worker.name} · ${title}`} tooltipApi={tt} />
            </li>
          ))}
        </ul>
      )}
    </ChartFrame>
  );
}
