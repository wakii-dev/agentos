/**
 * "Giờ cao điểm" của dashboard nền tảng (spec platform-overview-dashboard R-7, R-9): bản đồ nhiệt 7 hàng (thứ 2 … chủ
 * nhật) × 24 cột (giờ 0 … 23, giờ Việt Nam) của số lượt trong kỳ. Độ đậm = số lượt của ô so với ô cao nhất — màu chỉ là
 * phụ: mỗi ô có `<title>` ghi số lượt và cả biểu đồ có `role="img"` + `aria-label` nêu ô cao nhất. SVG thuần.
 */
import { fmtNumber } from "@/lib/format";
import { t, type MessageDescriptor } from "@/lib/i18n";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { AXIS_TEXT, Sub } from "@/components/insights/platform/chartParts";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { maxOf } from "@/components/insights/platform/platformFormat";

const DAYS: readonly MessageDescriptor[] = [MSG.dayMon, MSG.dayTue, MSG.dayWed, MSG.dayThu, MSG.dayFri, MSG.daySat, MSG.daySun];
const HOURS = 24;
const LEFT = 24;
const CELL_W = 13.5;
const CELL_H = 21;
const TOP = 6;
/** Giờ có nhãn ở trục ngang. */
const HOUR_LABELS = [0, 6, 12, 18, 23] as const;
/** Ô có số lượt vẫn thấy được dù rất nhỏ so với ô cao nhất; ô 0 gần như trong suốt. */
const MIN_OPACITY = 0.06;
const OPACITY_SPAN = 0.9;

export function PeakHeatmap({ heatmap }: { heatmap: number[][] }) {
  const peak = maxOf(heatmap.flat());
  return (
    <OverviewCard title={t(MSG.heatTitle)} aside={<Sub>{t(MSG.heatSub)}</Sub>} testId="platform-heatmap" className="h-full">
      {peak === 0 ? <EmptyLine text={t(MSG.chartEmpty)} /> : <Grid heatmap={heatmap} peak={peak} />}
    </OverviewCard>
  );
}

function Grid({ heatmap, peak }: { heatmap: number[][]; peak: number }) {
  const hour = (h: number) => t(MSG.hourLabel, { h });
  const day = (d: number) => t(DAYS[d]);
  const at = heatmap.flatMap((row, d) => row.map((n, h) => ({ d, h, n }))).find((c) => c.n === peak) ?? { d: 0, h: 0, n: peak };
  const aria = t(MSG.heatAria, { title: t(MSG.heatTitle), n: fmtNumber(peak), day: day(at.d), hour: hour(at.h) });
  return (
    <svg viewBox={`0 0 ${LEFT + HOURS * CELL_W} ${TOP + DAYS.length * CELL_H + 16}`} role="img" aria-label={aria} data-testid="platform-heatmap-grid" className="my-auto w-full">
      {DAYS.map((_, d) => (
        <text key={d} x={LEFT - 4} y={TOP + d * CELL_H + 13} textAnchor="end" fontSize={9} className={AXIS_TEXT}>{day(d)}</text>
      ))}
      {heatmap.map((row, d) =>
        row.map((n, h) => (
          <rect
            key={`${d}-${h}`} data-testid={`platform-heat-${d}-${h}`} x={LEFT + h * CELL_W} y={TOP + d * CELL_H}
            width={CELL_W - 2} height={CELL_H - 2} rx={2} className="fill-accent" fillOpacity={MIN_OPACITY + (n / peak) * OPACITY_SPAN}
          >
            <title>{t(MSG.heatCell, { day: day(d), hour: hour(h), n: fmtNumber(n) })}</title>
          </rect>
        )),
      )}
      {HOUR_LABELS.map((h) => (
        <text key={h} x={LEFT + h * CELL_W + CELL_W / 2} y={TOP + DAYS.length * CELL_H + 11} textAnchor="middle" fontSize={9} className={AXIS_TEXT}>
          {hour(h)}
        </text>
      ))}
    </svg>
  );
}
