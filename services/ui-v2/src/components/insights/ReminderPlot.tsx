/**
 * Vùng vẽ của khối "Nhắc ticket im lặng" (spec insights-ticket-dashboard R-13, §Design 5b): trục tung đứng yên bên
 * trái; bên phải là vùng cuộn ngang (mỗi điểm rộng tối thiểu 8px, mở ra ở điểm mới nhất) chứa đường kẻ ngang, đường
 * số ticket, nhãn số, mốc ngày và một CỘT bấm cho mỗi điểm có số (từ mép trên vùng vẽ tới đáy khối) — cột rộng bằng khoảng cách hai điểm,
 * liền mép nhau, đầu và cuối cắt ở mép vùng vẽ. Điểm không có lượt quét để trống: không cột, không nút, đường ngắt.
 * Chấm và đường dóng dọc của điểm chỉ hiện bằng CSS (`group-hover` / `group-focus-visible`), không state theo chuột.
 * Hình học nằm ở `reminderGeometry.ts`; SVG tự vẽ, không thư viện biểu đồ.
 */
import { useEffect, useRef, useState } from "react";
import { cn, fmtNumber } from "@/lib/format";
import { HoverTip } from "@/components/insights/HoverTip";
import { openAria } from "@/components/insights/OverviewPanel.messages";
import {
  MIN_POINT_PX, alignOf, axisLabelIndexes, columnSpan, dotMode, dotTop, labelSide, labelledPoints, niceTicks, paths, place,
  pointLabel, type Align, type DotMode, type Granularity,
} from "@/components/insights/reminderGeometry";
import type { ReminderPoint } from "@/lib/insightsTicketsApi";

/** Bề rộng giả định khi chưa đo được khung (lần vẽ đầu, jsdom): đủ rộng để nhãn không bị coi là chồng nhau. */
const FALLBACK_WIDTH = 640;
/** Lề trái + phải của vùng vẽ (`inset-x-2` × 2): chừa chỗ cho chấm và nhãn ở hai mép. */
const PAD_X_PX = 16;

/** Chấm: luôn hiện / ẩn ở màn hẹp (vẫn hiện khi rê) / chỉ hiện khi rê hoặc focus cột. */
const DOT_CLASS: Record<DotMode, string> = {
  always: "",
  wide: "hidden sm:block group-hover:block group-focus-visible:block",
  hover: "opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100",
};
const GUIDE_CLASS = "opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100";
const ALIGN_CLASS: Record<Align, string> = { start: "", center: "-translate-x-1/2", end: "-translate-x-full" };

/** Khung cuộn + bề rộng của nó (px); jsdom không có `ResizeObserver` ⇒ giữ 0 và caller dùng giá trị giả định.
 * Mở ra ở điểm mới nhất: lúc vào và mỗi khi `resetKey` đổi (đổi kỳ: số mốc, ngày đầu hoặc đơn vị mốc). */
function useScroller(resetKey: string) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setWidth(el.clientWidth));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    const el = ref.current;
    if (el) el.scrollLeft = el.scrollWidth;
  }, [resetKey]);
  return { ref, width };
}

export function ReminderPlot({ points, granularity, groupLabel, tipOf, onOpen }: {
  points: ReminderPoint[];
  granularity: Granularity;
  /** `aria-label` của cả nhóm điểm. */
  groupLabel: string;
  /** Câu tooltip của một điểm (cũng là nội dung `aria-label` của nút). */
  tipOf: (point: ReminderPoint) => string;
  onOpen: (at: string) => void;
}) {
  const n = points.length;
  const { ref: scroller, width: measured } = useScroller(`${granularity}|${n}|${points[0]?.at ?? ""}`);
  const width = measured || FALLBACK_WIDTH;
  const known = points.filter((p) => p.tickets != null);
  const ticks = niceTicks(Math.max(0, ...known.map((p) => p.tickets ?? 0)));
  const top = ticks[ticks.length - 1];
  const placed = place(points, top);
  const mode = dotMode(n, known.length);
  // Bước giữa hai mốc theo px = (bề rộng trong − lề) / số khoảng; trong ≥ 8px × số mốc.
  const stepPx = (Math.max(width, n * MIN_POINT_PX) - PAD_X_PX) / Math.max(1, n - 1);
  const labelled = labelledPoints(points, stepPx);
  const axis = axisLabelIndexes(n, granularity, stepPx);

  return (
    <div role="group" aria-label={groupLabel} data-testid="reminder-plot" data-dots={mode} className="flex items-start">
      <div aria-hidden="true" className="relative h-60 w-10 shrink-0">
        <div className="absolute inset-x-0 bottom-6 top-6">
          {ticks.map((v) => (
            <span
              key={v}
              data-testid={`reminder-ytick-${v}`}
              style={{ bottom: `${(v / top) * 100}%` }}
              className="absolute right-2 translate-y-1/2 text-xs leading-none tabular-nums text-muted"
            >
              {fmtNumber(v)}
            </span>
          ))}
        </div>
      </div>
      <div ref={scroller} data-testid="reminder-scroller" className="min-w-0 flex-1 scrollbar-ui overflow-x-auto">
        <div data-testid="reminder-inner" className="relative h-60" style={{ minWidth: n * MIN_POINT_PX }}>
          <div aria-hidden="true" className="pointer-events-none absolute inset-x-2 bottom-6 top-6">
            {ticks.map((v) => (
              <span key={v} style={{ bottom: `${(v / top) * 100}%` }} className="absolute inset-x-0 h-px bg-line" />
            ))}
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full overflow-visible text-accent">
              {paths(placed).map((d, i) => (
                <path key={i} d={d} fill="none" stroke="currentColor" strokeWidth={2.5} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
              ))}
            </svg>
            {placed.map(({ point, index, x, y }) => {
              if (y == null || !labelled.has(point.at)) return null;
              const below = labelSide(placed, index) === "below";
              // Số đã nằm trong aria-label của nút ⇒ nhãn chỉ để nhìn. Dưới điểm khi đường đi lên qua chỗ nhãn.
              return (
                <span
                  key={point.at}
                  data-testid={`reminder-label-${point.at}`}
                  data-side={below ? "below" : "above"}
                  style={{ left: `${x}%`, top: `${y}%` }}
                  className={cn("absolute text-xs font-semibold text-ink", below ? "pt-2" : "-translate-y-full pb-2", ALIGN_CLASS[alignOf(index, n)])}
                >
                  {fmtNumber(point.tickets)}
                </span>
              );
            })}
          </div>
          <div className="absolute inset-x-2 inset-y-0">
            {placed.map(({ point, index, x, y }) => {
              if (y == null) return null;
              const span = columnSpan(index, n);
              const tip = tipOf(point);
              // Mốc đầu / cao nhất / cuối có nhãn số thì chấm hiện cố định kể cả khi kỳ dày ẩn chấm — nhãn không lơ lửng.
              const dotClass = mode === "always" || labelled.has(point.at) ? DOT_CLASS.always : DOT_CLASS[mode];
              return (
                <HoverTip
                  key={point.at}
                  tip={tip}
                  label={openAria(tip)}
                  onClick={() => onOpen(point.at)}
                  testId={`reminder-point-${point.at}`}
                  style={{ left: `${span.left.toFixed(4)}%`, width: `${span.width.toFixed(4)}%` }}
                  // Cột bắt đầu ở mép trên VÙNG VẼ (`top-6`), không phải mép trên lề 24px: tooltip một dòng nằm gọn trong
                  // lề đó, không đè dòng tóm tắt / tiêu đề thẻ. `min-w-0 min-h-0` thắng `min-w-6 min-h-6` của HoverTip
                  // (cn = twMerge, lớp sau thắng): cột kỳ dài hẹp hơn 24px.
                  className="group absolute top-6 bottom-0 min-h-0 min-w-0 rounded-none"
                >
                  <span aria-hidden="true" className="absolute inset-y-0" style={{ left: `${((x - span.left) / span.width) * 100}%` }}>
                    <span className={cn("absolute bottom-6 left-0 top-0 w-px -translate-x-1/2 bg-line-field", GUIDE_CLASS)} />
                    <span
                      data-testid={`reminder-dot-${point.at}`}
                      style={{ top: dotTop(y) }}
                      className={cn("absolute left-0 block h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent ring-2 ring-card", dotClass)}
                    />
                  </span>
                </HoverTip>
              );
            })}
          </div>
          <div aria-hidden="true" className="pointer-events-none absolute inset-x-2 bottom-0 h-6">
            {axis.map((i) => (
              <span
                key={points[i].at}
                data-testid={`reminder-xlabel-${points[i].at}`}
                style={{ left: `${n > 1 ? (i / (n - 1)) * 100 : 50}%` }}
                className={cn("absolute top-0 whitespace-nowrap text-xs leading-6 text-muted", ALIGN_CLASS[alignOf(i, n)])}
              >
                {pointLabel(points[i].at, granularity)}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
