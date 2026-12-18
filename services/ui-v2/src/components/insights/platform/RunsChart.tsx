/**
 * Cột chồng "Lượt chạy theo ngày / giờ" của dashboard nền tảng (spec platform-overview-dashboard R-3, R-4, R-9): mỗi
 * mốc một cột xếp từ dưới lên theo bốn nhóm kết quả (trọn luồng → có người → đang chạy → lỗi). SVG thuần; mỗi cột có
 * `<title>` (tooltip gốc của trình duyệt) và cả biểu đồ có `role="img"` + `aria-label` đủ nghĩa. Nhãn trục ngang thưa
 * theo số mốc (`axisLabelIndexes`, luật của biểu đồ nhắc ticket). Mốc rỗng vẫn có chỗ (không nối, không vẽ 0).
 * Mốc theo giờ / ngày / tuần / tháng tuỳ độ dài kỳ (`granularity` của phản hồi, R-12 b). Rê chuột ở bất kỳ đâu trong
 * vùng vẽ hiện đường dọc + tooltip đủ bốn nhóm của mốc gần nhất (`Crosshair.tsx`, dùng chung).
 */
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { alignOf, axisLabelIndexes } from "@/components/insights/reminderGeometry";
import { AXIS_TEXT, GRID_LINE, OUTCOMES, Legend, outcomeLegend } from "@/components/insights/platform/chartParts";
import { CrosshairChart } from "@/components/insights/platform/Crosshair";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { RUNS_TITLE, axisGranularity, bucketLabel, countTicks } from "@/components/insights/platform/platformFormat";
import type { PlatformGranularity, PlatformRunsBucket } from "@/lib/insightsPlatformApi";

const W = 520;
const H = 170;
const LEFT = 34;
const PLOT_W = W - LEFT - 6;
const TOP = 10;
const PLOT_H = 130;
const ANCHOR = { start: "start", center: "middle", end: "end" } as const;

const totalOf = (r: PlatformRunsBucket) => r.full_auto + r.human + r.running + r.failed;

export function RunsChart({ rows, granularity }: { rows: PlatformRunsBucket[]; granularity: PlatformGranularity }) {
  const title = t(RUNS_TITLE[granularity]);
  const grand = rows.reduce((sum, r) => sum + totalOf(r), 0);
  return (
    <OverviewCard title={title} testId="platform-runs" className="h-full">
      {grand === 0 ? <EmptyLine text={t(MSG.chartEmpty)} /> : <Plot rows={rows} grand={grand} title={title} gran={granularity} />}
      <Legend items={outcomeLegend()} />
    </OverviewCard>
  );
}

function Plot({ rows, grand, title, gran }: { rows: PlatformRunsBucket[]; grand: number; title: string; gran: PlatformGranularity }) {
  const n = rows.length;
  const { ticks, top } = countTicks(Math.max(...rows.map(totalOf)));
  const slot = PLOT_W / n;
  const gap = slot > 6 ? 2 : 1;
  const peak = rows.reduce((best, r) => (totalOf(r) > totalOf(best) ? r : best), rows[0]);
  const axis = axisLabelIndexes(n, axisGranularity(gran), slot);
  const aria = t(MSG.chartAria, { title, total: fmtNumber(grand), peak: fmtNumber(totalOf(peak)), when: bucketLabel(peak.bucket, gran) });
  const tip = (i: number) => ({
    heading: bucketLabel(rows[i].bucket, gran),
    rows: OUTCOMES.map((o) => ({ id: o.key, label: t(o.label), value: fmtNumber(rows[i][o.key]), bg: o.bg })),
  });
  return (
    <CrosshairChart
      width={W} height={H} plot={{ left: LEFT, top: TOP, width: PLOT_W, height: PLOT_H }} testId="platform-runs" ariaLabel={aria}
      xs={rows.map((_, i) => LEFT + i * slot + slot / 2)} tip={tip}
    >
      {ticks.map((v) => {
        const y = TOP + PLOT_H - (v / top) * PLOT_H;
        return (
          <g key={v}>
            <line x1={LEFT} x2={W - 6} y1={y} y2={y} className={GRID_LINE} />
            <text x={LEFT - 4} y={y + 3} textAnchor="end" fontSize={9} className={AXIS_TEXT}>{fmtNumber(v)}</text>
          </g>
        );
      })}
      {rows.map((r, i) => {
        const x = LEFT + i * slot + gap / 2;
        const label = t(MSG.barTip, {
          when: bucketLabel(r.bucket, gran), auto: fmtNumber(r.full_auto), human: fmtNumber(r.human),
          running: fmtNumber(r.running), failed: fmtNumber(r.failed),
        });
        let y = TOP + PLOT_H;
        return (
          <g key={r.bucket} data-testid={`platform-runs-bar-${r.bucket}`}>
            <title>{label}</title>
            {OUTCOMES.map((o) => {
              const h = (r[o.key] / top) * PLOT_H;
              y -= h;
              return h > 0 ? <rect key={o.key} x={x} y={y} width={Math.max(1, slot - gap)} height={h} rx={1} className={o.fill} /> : null;
            })}
          </g>
        );
      })}
      {axis.map((i) => (
        <text
          key={rows[i].bucket}
          x={LEFT + i * slot + slot / 2}
          y={TOP + PLOT_H + 14}
          textAnchor={ANCHOR[alignOf(i, n)]}
          fontSize={9}
          className={AXIS_TEXT}
        >
          {bucketLabel(rows[i].bucket, gran)}
        </text>
      ))}
    </CrosshairChart>
  );
}
