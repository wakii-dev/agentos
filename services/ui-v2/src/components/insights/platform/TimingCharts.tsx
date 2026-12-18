/**
 * Hai biểu đồ thời gian của dashboard nền tảng (spec platform-overview-dashboard R-5, R-9): (1) thời gian xử lý mỗi
 * lượt theo mốc — cột xếp chồng p50 máy chạy + p50 chờ người duyệt, đường p90 tổng; (2) thời gian theo quy trình —
 * p50 máy + p50 chờ của top quy trình. Chỉ lượt đã kết thúc có thời gian: mốc không có số để TRỐNG (không vẽ 0, đường
 * p90 ngắt đoạn). SVG thuần, màu token, không số quy đổi làm tay.
 */
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { alignOf, axisLabelIndexes } from "@/components/insights/reminderGeometry";
import { AXIS_TEXT, GRID_LINE, Legend, SegBar, Sub } from "@/components/insights/platform/chartParts";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import {
  TIMING_SUB, axisGranularity, bucketLabel, fmtDuration, linePaths, maxOf, timeTicks,
} from "@/components/insights/platform/platformFormat";
import type { PlatformGranularity, PlatformSummary, PlatformTimingBucket } from "@/lib/insightsPlatformApi";

const W = 360;
const H = 170;
const LEFT = 30;
const PLOT_W = W - LEFT - 6;
const TOP = 10;
const PLOT_H = 130;
const ANCHOR = { start: "start", center: "middle", end: "end" } as const;
const MIN = 60;

const hasNumber = (r: PlatformTimingBucket) => r.machine_p50_s != null || r.wait_p50_s != null || r.total_p90_s != null;

function TimingTrend({ rows, granularity }: { rows: PlatformTimingBucket[]; granularity: PlatformGranularity }) {
  const title = t(MSG.timingTitle);
  const known = rows.filter(hasNumber);
  const legend = [
    { id: "machine", label: t(MSG.timingMachine), bg: "bg-accent" },
    { id: "wait", label: t(MSG.timingWait), bg: "bg-status-warn/70" },
    { id: "p90", label: t(MSG.timingTotal), bg: "bg-accent/40" },
  ];
  return (
    <OverviewCard title={title} aside={<Sub>{t(TIMING_SUB[granularity])}</Sub>} testId="platform-timing">
      {known.length === 0 ? <EmptyLine text={t(MSG.chartEmpty)} /> : <TrendPlot rows={rows} last={known[known.length - 1]} title={title} gran={granularity} />}
      <Legend items={legend} />
    </OverviewCard>
  );
}

function TrendPlot({ rows, last, title, gran }: { rows: PlatformTimingBucket[]; last: PlatformTimingBucket; title: string; gran: PlatformGranularity }) {
  const n = rows.length;
  const minutes = (s: number | null) => (s == null ? null : s / MIN);
  const peak = maxOf(rows.flatMap((r) => [minutes(r.total_p90_s), (minutes(r.machine_p50_s) ?? 0) + (minutes(r.wait_p50_s) ?? 0)]));
  const { ticks, top } = timeTicks(peak);
  const slot = PLOT_W / n;
  const yOf = (m: number) => TOP + PLOT_H - (m / top) * PLOT_H;
  const xOf = (i: number) => LEFT + i * slot + slot / 2;
  const axis = axisLabelIndexes(n, axisGranularity(gran), slot);
  const p90 = linePaths(rows.map((r) => minutes(r.total_p90_s)), xOf, yOf);
  const aria = t(MSG.timingAria, {
    title, machine: fmtDuration(last.machine_p50_s), wait: fmtDuration(last.wait_p50_s), total: fmtDuration(last.total_p90_s),
  });
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={aria} data-testid="platform-timing-plot" className="w-full">
      {ticks.map((v) => (
        <g key={v}>
          <line x1={LEFT} x2={W - 6} y1={yOf(v)} y2={yOf(v)} className={GRID_LINE} />
          <text x={LEFT - 4} y={yOf(v) + 3} textAnchor="end" fontSize={9} className={AXIS_TEXT}>{`${fmtNumber(v)}′`}</text>
        </g>
      ))}
      {rows.map((r, i) => {
        const machine = minutes(r.machine_p50_s) ?? 0;
        const wait = minutes(r.wait_p50_s) ?? 0;
        const w = Math.max(1, slot - (slot > 6 ? 2 : 1));
        const x = LEFT + i * slot + (slot - w) / 2;
        const tip = t(MSG.timingTip, {
          when: bucketLabel(r.bucket, gran), machine: fmtDuration(r.machine_p50_s), wait: fmtDuration(r.wait_p50_s), total: fmtDuration(r.total_p90_s),
        });
        return (
          <g key={r.bucket} data-testid={`platform-timing-bar-${r.bucket}`}>
            <title>{tip}</title>
            {machine > 0 && <rect x={x} y={yOf(machine)} width={w} height={(machine / top) * PLOT_H} className="fill-accent" />}
            {wait > 0 && <rect x={x} y={yOf(machine + wait)} width={w} height={(wait / top) * PLOT_H} className="fill-status-warn/70" />}
            {r.total_p90_s != null && <circle cx={xOf(i)} cy={yOf(r.total_p90_s / MIN)} r={1.8} className="fill-accent/40" />}
          </g>
        );
      })}
      {p90.map((d, i) => (
        <path key={i} d={d} fill="none" strokeWidth={1.6} strokeDasharray="4 3" className="stroke-accent/40" />
      ))}
      {axis.map((i) => (
        <text key={rows[i].bucket} x={xOf(i)} y={TOP + PLOT_H + 14} textAnchor={ANCHOR[alignOf(i, n)]} fontSize={9} className={AXIS_TEXT}>
          {bucketLabel(rows[i].bucket, gran)}
        </text>
      ))}
    </svg>
  );
}

function TimingByWorkflow({ summary }: { summary: PlatformSummary }) {
  const rows = summary.top_workflows.filter((w) => w.machine_p50_s != null || w.wait_p50_s != null);
  const max = maxOf(rows.map((w) => (w.machine_p50_s ?? 0) + (w.wait_p50_s ?? 0)));
  return (
    <OverviewCard title={t(MSG.timingWfTitle)} aside={<Sub>{t(MSG.timingWfSub)}</Sub>} testId="platform-timing-workflows">
      {rows.length === 0 ? (
        <EmptyLine text={t(MSG.chartEmpty)} />
      ) : (
        <ul className="flex flex-col gap-2.5">
          {rows.map((w) => {
            const machine = fmtDuration(w.machine_p50_s);
            const wait = fmtDuration(w.wait_p50_s);
            const line = t(MSG.timingWfRow, { name: w.name, machine, wait });
            return (
              <li key={w.id} data-testid={`platform-timing-wf-${w.id}`} title={line} className="flex flex-col gap-1">
                <div className="flex items-baseline justify-between gap-2 text-xs">
                  <span className="min-w-0 truncate text-ink" data-i18n="user-content">{w.name}</span>
                  <span className="shrink-0 tabular-nums text-muted">{`${machine} + ${wait}`}</span>
                </div>
                <SegBar
                  max={max}
                  segments={[{ value: w.machine_p50_s ?? 0, fill: "fill-accent" }, { value: w.wait_p50_s ?? 0, fill: "fill-status-warn/70" }]}
                />
              </li>
            );
          })}
        </ul>
      )}
    </OverviewCard>
  );
}

export function TimingCharts({ summary }: { summary: PlatformSummary }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2" data-testid="platform-timing-row">
      <TimingTrend rows={summary.timing_by_bucket} granularity={summary.granularity} />
      <TimingByWorkflow summary={summary} />
    </div>
  );
}
