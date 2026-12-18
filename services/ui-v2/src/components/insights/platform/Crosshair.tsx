/**
 * Khung biểu đồ SVG có tooltip kiểu CROSSHAIR dùng chung cho mọi biểu đồ cột / đường của tab "Tổng quan" (issue #3399):
 * rê chuột (hoặc mũi tên trái/phải khi đang focus) ở BẤT KỲ vị trí ngang nào trong vùng vẽ thì chọn mốc gần nhất, vẽ
 * đường dọc tại mốc đó và hiện tooltip liệt kê MỌI chuỗi số của mốc (ô màu + tên + giá trị). Mỗi biểu đồ chỉ truyền
 * toạ độ ngang của các mốc (`xs`, toạ độ viewBox) và hàm `tip(i)`; phần bắt chuột, đổi toạ độ màn hình → viewBox, lật
 * tooltip trái/phải để không tràn khỏi thẻ nằm ở đây — MỘT chỗ, không mỗi biểu đồ một kiểu. Tooltip là HTML định vị
 * tuyệt đối trong khung (không portal) nên luôn nằm trong thẻ. `<title>` của từng mốc trong biểu đồ vẫn giữ làm mô tả
 * cho trình đọc màn hình (lớp bắt chuột nằm trên cùng nên tooltip gốc của trình duyệt không hiện chồng).
 */
import { useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { cn } from "@/lib/format";

/** Hộp vùng vẽ (toạ độ viewBox): nơi lớp bắt chuột phủ lên. */
export interface PlotBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface TipRow {
  id: string;
  /** Tên chuỗi số (chữ — màu chỉ là phụ). */
  label: string;
  /** Giá trị đã định dạng. */
  value: string;
  /** Lớp `bg-*` token của ô màu. */
  bg: string;
}

export interface TipContent {
  /** Dòng đầu: mốc (ngày / giờ / tháng). */
  heading: string;
  rows: TipRow[];
}

/** Khoảng cách (px) giữa đường dọc và tooltip. */
const OFFSET = 10;

/** Chỉ số của mốc có toạ độ ngang gần `x` nhất (`xs` tăng dần, không rỗng). */
export function nearestIndex(xs: readonly number[], x: number): number {
  return xs.reduce((best, v, i) => (Math.abs(v - x) < Math.abs(xs[best] - x) ? i : best), 0);
}

interface Active {
  i: number;
  /** Vị trí đường dọc, px so với khung. */
  px: number;
  /** Mép trên vùng vẽ, px so với khung. */
  py: number;
  /** Bề rộng khung, px — để lật tooltip sang trái khi đường dọc ở nửa phải. */
  bw: number;
}

export function CrosshairChart({ width, height, plot, xs, tip, testId, ariaLabel, children }: {
  /** Kích thước viewBox. */
  width: number;
  height: number;
  plot: PlotBox;
  /** Toạ độ ngang (viewBox) của từng mốc, tăng dần. */
  xs: readonly number[];
  tip: (i: number) => TipContent;
  /** Gốc data-testid: `${testId}-plot` (svg), `-crosshair` (lớp bắt chuột), `-tip` (tooltip). */
  testId: string;
  ariaLabel: string;
  /** Nội dung SVG của biểu đồ (lưới, cột, đường, nhãn trục). */
  children: ReactNode;
}) {
  const boxRef = useRef<HTMLDivElement | null>(null);
  const overlayRef = useRef<SVGRectElement | null>(null);
  const tipId = useId();
  const [active, setActive] = useState<Active | null>(null);

  const place = (i: number): Active => {
    const ov = overlayRef.current?.getBoundingClientRect();
    const box = boxRef.current?.getBoundingClientRect();
    if (!ov || !box) return { i, px: 0, py: 0, bw: 0 };
    const frac = plot.width > 0 ? (xs[i] - plot.left) / plot.width : 0;
    return { i, px: ov.left - box.left + frac * ov.width, py: ov.top - box.top, bw: box.width };
  };

  const onPointer = (e: PointerEvent<SVGRectElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    if (r.width <= 0 || xs.length === 0) return;
    const i = nearestIndex(xs, plot.left + ((e.clientX - r.left) / r.width) * plot.width);
    setActive((prev) => (prev && prev.i === i ? prev : place(i)));
  };

  const onKeyDown = (e: KeyboardEvent<SVGSVGElement>) => {
    const last = xs.length - 1;
    const cur = active?.i ?? -1;
    const next: Record<string, number> = {
      ArrowRight: Math.min(last, cur + 1), ArrowLeft: Math.max(0, cur < 0 ? last : cur - 1), Home: 0, End: last,
    };
    if (e.key === "Escape") {
      setActive(null);
    } else if (e.key in next && last >= 0) {
      e.preventDefault();
      setActive(place(next[e.key]));
    }
  };

  const content = active ? tip(active.i) : null;
  const flip = active ? active.px > active.bw / 2 : false;
  return (
    <div ref={boxRef} className="relative flex min-h-0 flex-1 items-center">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={ariaLabel}
        aria-describedby={content ? tipId : undefined}
        tabIndex={0}
        data-testid={`${testId}-plot`}
        onKeyDown={onKeyDown}
        onBlur={() => setActive(null)}
        className="h-auto w-full rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {children}
        <g data-testid={`${testId}-crosshair`}>
          {active && (
            <line
              data-testid={`${testId}-crosshair-line`} x1={xs[active.i]} x2={xs[active.i]} y1={plot.top} y2={plot.top + plot.height}
              strokeWidth={1} strokeDasharray="3 3" className="pointer-events-none stroke-muted"
            />
          )}
          <rect
            ref={overlayRef} data-testid={`${testId}-overlay`} x={plot.left} y={plot.top} width={plot.width} height={plot.height}
            fill="transparent" className="cursor-crosshair" onPointerDown={onPointer} onPointerMove={onPointer}
            onPointerLeave={() => setActive(null)}
          />
        </g>
      </svg>
      {active && content && (
        <div
          id={tipId}
          role="tooltip"
          data-testid={`${testId}-tip`}
          data-side={flip ? "left" : "right"}
          style={{ top: active.py + 4, ...(flip ? { right: active.bw - active.px + OFFSET } : { left: active.px + OFFSET }) }}
          className="pointer-events-none absolute z-10 w-max max-w-[min(16rem,80%)] rounded-lg bg-ink px-2.5 py-1.5 text-xs text-card shadow-[var(--shadow-float)]"
        >
          <p className="font-semibold">{content.heading}</p>
          <ul className="mt-1 flex flex-col gap-0.5">
            {content.rows.map((row) => (
              <li key={row.id} data-testid={`${testId}-tip-${row.id}`} className="flex items-center gap-1.5">
                <span aria-hidden="true" className={cn("inline-block h-2 w-2 shrink-0 rounded-sm", row.bg)} />
                <span className="min-w-0 flex-1">{row.label}</span>
                <span className="ml-2 shrink-0 font-bold tabular-nums">{row.value}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
