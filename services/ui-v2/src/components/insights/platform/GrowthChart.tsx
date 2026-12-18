/**
 * "Nhân viên số & quy trình theo tháng" của dashboard nền tảng (spec platform-overview-dashboard R-7, R-9): hai đường
 * tích luỹ 12 tháng — nhân viên số theo `created_at`, quy trình đã phát hành theo `published_at`. SVG thuần; mỗi
 * tháng có `<title>`, cả biểu đồ có `role="img"` + `aria-label` đọc tháng cuối. Rê chuột ở bất kỳ đâu trong vùng vẽ hiện
 * đường dọc + tooltip của cả hai đường tại tháng gần nhất (`Crosshair.tsx`, dùng chung).
 */
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { AXIS_TEXT, GRID_LINE, Legend, Sub } from "@/components/insights/platform/chartParts";
import { CrosshairChart } from "@/components/insights/platform/Crosshair";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { countTicks, linePaths, maxOf, monthLabel } from "@/components/insights/platform/platformFormat";
import type { PlatformGrowthPoint } from "@/lib/insightsPlatformApi";

const W = 360;
const H = 170;
const LEFT = 30;
const PLOT_W = W - LEFT - 10;
const TOP = 10;
const PLOT_H = 130;
/** Ghi nhãn tháng cách nhau từng này mốc (12 mốc ⇒ 6 nhãn) để chữ không chồng nhau ở màn hẹp. */
const LABEL_EVERY = 2;

const LINES = [
  { key: "workflows", stroke: "stroke-accent", fill: "fill-accent", bg: "bg-accent", label: MSG.growthWorkflows },
  { key: "workers", stroke: "stroke-domain-operations", fill: "fill-domain-operations", bg: "bg-domain-operations", label: MSG.growthWorkers },
] as const;

export function GrowthChart({ growth }: { growth: PlatformGrowthPoint[] }) {
  const title = t(MSG.growthTitle);
  const n = growth.length;
  const body = n === 0 || maxOf(growth.flatMap((g) => [g.workers, g.workflows])) === 0 ? <EmptyLine text={t(MSG.noData)} /> : <Plot growth={growth} title={title} />;
  return (
    <OverviewCard title={title} aside={<Sub>{t(MSG.growthSub)}</Sub>} testId="platform-growth" className="h-full">
      {body}
      <Legend items={LINES.map((l) => ({ id: l.key, label: t(l.label), bg: l.bg }))} />
    </OverviewCard>
  );
}

function Plot({ growth, title }: { growth: PlatformGrowthPoint[]; title: string }) {
  const n = growth.length;
  const { ticks, top } = countTicks(maxOf(growth.flatMap((g) => [g.workers, g.workflows])));
  const xOf = (i: number) => LEFT + (n > 1 ? (i / (n - 1)) * PLOT_W : PLOT_W / 2);
  const yOf = (v: number) => TOP + PLOT_H - (v / top) * PLOT_H;
  const last = growth[n - 1];
  const aria = t(MSG.growthAria, { title, month: monthLabel(last.month), dw: fmtNumber(last.workers), workflows: fmtNumber(last.workflows) });
  const tip = (i: number) => ({
    heading: monthLabel(growth[i].month),
    rows: LINES.map((l) => ({ id: l.key, label: t(l.label), value: fmtNumber(growth[i][l.key]), bg: l.bg })),
  });
  return (
    <CrosshairChart
      width={W} height={H} plot={{ left: LEFT, top: TOP, width: PLOT_W, height: PLOT_H }} testId="platform-growth" ariaLabel={aria}
      xs={growth.map((_, i) => xOf(i))} tip={tip}
    >
      {ticks.map((v) => (
        <g key={v}>
          <line x1={LEFT} x2={W - 10} y1={yOf(v)} y2={yOf(v)} className={GRID_LINE} />
          <text x={LEFT - 4} y={yOf(v) + 3} textAnchor="end" fontSize={9} className={AXIS_TEXT}>{fmtNumber(v)}</text>
        </g>
      ))}
      {LINES.map((l) => (
        <g key={l.key}>
          {linePaths(growth.map((g) => g[l.key]), xOf, yOf).map((d, i) => (
            <path key={i} d={d} fill="none" strokeWidth={2.2} strokeLinejoin="round" className={l.stroke} />
          ))}
          {growth.map((g, i) => <circle key={g.month} cx={xOf(i)} cy={yOf(g[l.key])} r={2.5} className={l.fill} />)}
        </g>
      ))}
      {growth.map((g, i) => (
        <g key={g.month} data-testid={`platform-growth-${g.month}`}>
          <title>{t(MSG.growthTip, { month: monthLabel(g.month), dw: fmtNumber(g.workers), workflows: fmtNumber(g.workflows) })}</title>
          {(n - 1 - i) % LABEL_EVERY === 0 && (
            <text x={xOf(i)} y={TOP + PLOT_H + 14} textAnchor="middle" fontSize={9} className={AXIS_TEXT}>{monthLabel(g.month)}</text>
          )}
        </g>
      ))}
    </CrosshairChart>
  );
}
