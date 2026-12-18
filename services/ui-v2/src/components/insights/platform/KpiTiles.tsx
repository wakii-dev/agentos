/**
 * Sáu ô số đầu trang dashboard nền tảng (spec platform-overview-dashboard R-3, R-9): mỗi ô = số kỳ này + so với kỳ
 * trước + đường xu hướng. Hướng "tốt" của từng ô tách khỏi hướng của số (thời gian và tỉ lệ lỗi giảm là tốt) nên màu
 * mũi tên theo nghĩa, không theo chiều. Nhân viên số và quy trình không có chuỗi theo mốc trong hợp đồng ⇒ đường xu
 * hướng lấy từ đà tăng 12 tháng (`growth`). FE không tính số nào ngoài chênh lệch kỳ này – kỳ trước để hiện mũi tên.
 */
import { cn, fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { fmtDuration, fmtPct, linePaths, pointsOf } from "@/components/insights/platform/platformFormat";
import type { PlatformSummary } from "@/lib/insightsPlatformApi";

type Tone = "good" | "bad" | "same";

interface Delta {
  /** Chiều thật của số (không phải chiều tốt/xấu). */
  direction: "up" | "down" | "same";
  text: string;
  tone: Tone;
}

const TONE_CLASS: Record<Tone, string> = { good: "text-status-ok", bad: "text-status-err", same: "text-muted" };

/** `higherIsBetter` quyết định màu: tăng là tốt (lượt, trọn luồng…) hay giảm là tốt (thời gian, lỗi). */
function deltaOf(diff: number | null, show: (abs: number) => string, higherIsBetter: boolean): Delta | null {
  if (diff == null) return null;
  if (diff === 0) return { direction: "same", text: t(MSG.deltaSame), tone: "same" };
  const up = diff > 0;
  const good = up === higherIsBetter;
  const d = show(Math.abs(diff));
  return { direction: up ? "up" : "down", text: t(up ? MSG.deltaUp : MSG.deltaDown, { d }), tone: good ? "good" : "bad" };
}

const countDelta = (cur: number, prev: number, higherIsBetter = true) =>
  deltaOf(cur - prev, (n) => fmtNumber(n), higherIsBetter);

/** Đổi phần trăm của số lượt: kỳ trước 0 thì không có phần trăm để so ⇒ không hiện mũi tên. */
function percentDelta(cur: number, prev: number): Delta | null {
  if (prev <= 0) return null;
  return deltaOf(Math.round(((cur - prev) / prev) * 100), (n) => `${fmtNumber(n)}%`, true);
}

const pointsDelta = (cur: number | null, prev: number | null, higherIsBetter: boolean) =>
  deltaOf(pointsOf(cur, prev), (n) => t(MSG.unitPoints, { n: fmtNumber(n, { maximumFractionDigits: 1 }) }), higherIsBetter);

const durationDelta = (cur: number | null, prev: number | null) =>
  deltaOf(cur == null || prev == null ? null : Math.round(cur) - Math.round(prev), (n) => fmtDuration(n), false);

const SPARK_W = 100;
const SPARK_H = 30;

/** Đường xu hướng nhỏ; dưới hai điểm có số thì không vẽ (một điểm không là xu hướng). */
function Spark({ values, label }: { values: readonly (number | null)[]; label: string }) {
  const known = values.filter((v): v is number => v != null);
  if (known.length < 2) return <div className="h-7" aria-hidden="true" />;
  const min = Math.min(...known);
  const span = Math.max(...known) - min || 1;
  const x = (i: number) => (values.length > 1 ? (i / (values.length - 1)) * SPARK_W : 0);
  const y = (v: number) => SPARK_H - 2 - ((v - min) / span) * (SPARK_H - 6);
  const paths = linePaths(values, x, y);
  return (
    <svg viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} preserveAspectRatio="none" role="img" aria-label={t(MSG.kpiTrend, { label })} className="h-7 w-full">
      {paths.map((d, i) => (
        <g key={i}>
          <path d={`${d} L${SPARK_W},${SPARK_H} L0,${SPARK_H} Z`} fill="currentColor" opacity={0.12} />
          <path d={d} fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        </g>
      ))}
    </svg>
  );
}

function Tile({ id, label, value, sub, delta, series, color }: {
  id: string;
  label: string;
  value: string;
  sub?: string;
  delta: Delta | null;
  series: readonly (number | null)[];
  /** Lớp `text-*` token: đường xu hướng lấy `currentColor`. */
  color: string;
}) {
  return (
    <div data-testid={`kpi-${id}`} className="flex min-w-0 flex-col gap-0.5 rounded-2xl border border-line bg-card p-4 shadow-[var(--shadow-card)]">
      <p className="text-xs text-muted">{label}</p>
      <p data-testid={`kpi-${id}-value`} className="text-2xl font-bold tabular-nums text-ink">{value}</p>
      {delta && (
        <p data-testid={`kpi-${id}-delta`} className={cn("text-xs", TONE_CLASS[delta.tone])}>
          {delta.direction !== "same" && <span aria-hidden="true">{delta.direction === "up" ? "▲ " : "▼ "}</span>}
          {delta.text}
        </p>
      )}
      {sub && <p className="text-xs text-muted">{sub}</p>}
      <div className={cn("mt-1", color)}>
        <Spark values={series} label={label} />
      </div>
    </div>
  );
}

export function KpiTiles({ summary }: { summary: PlatformSummary }) {
  const { kpis, growth } = summary;
  const { workers_active: workers, workflows, runs, full_auto_rate: auto, error_rate: errors, duration_p50_s: dur } = kpis;
  const hasTiming = dur.machine != null || dur.wait != null;
  return (
    <section aria-label={t(MSG.kpiGroup)} data-testid="platform-kpis" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <Tile
        id="workers" label={t(MSG.kpiWorkers)} value={fmtNumber(workers.current)}
        sub={t(MSG.kpiWorkersSub, { current: fmtNumber(workers.current), total: fmtNumber(workers.total) })}
        delta={countDelta(workers.current, workers.previous)} series={growth.map((g) => g.workers)} color="text-domain-operations"
      />
      <Tile
        id="workflows" label={t(MSG.kpiWorkflows)} value={`${fmtNumber(workflows.ran)} / ${fmtNumber(workflows.published)}`}
        delta={countDelta(workflows.ran, workflows.previous_ran)} series={growth.map((g) => g.workflows)} color="text-accent"
      />
      <Tile
        id="runs" label={t(MSG.kpiRuns)} value={fmtNumber(runs.current)}
        delta={percentDelta(runs.current, runs.previous)} series={runs.series} color="text-accent"
      />
      <Tile
        id="full-auto" label={t(MSG.kpiFullAuto)} value={fmtPct(auto.current)}
        delta={pointsDelta(auto.current, auto.previous, true)} series={auto.series} color="text-status-ok"
      />
      <Tile
        id="duration" label={t(MSG.kpiDuration)} value={fmtDuration(dur.current)}
        sub={hasTiming ? t(MSG.kpiDurationSub, { machine: fmtDuration(dur.machine), wait: fmtDuration(dur.wait) }) : undefined}
        delta={durationDelta(dur.current, dur.previous)} series={dur.series} color="text-status-info"
      />
      <Tile
        id="errors" label={t(MSG.kpiErrors)} value={fmtPct(errors.current)}
        delta={pointsDelta(errors.current, errors.previous, false)} series={errors.series} color="text-status-err"
      />
    </section>
  );
}
