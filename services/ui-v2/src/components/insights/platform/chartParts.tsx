/**
 * Phần dùng chung của các biểu đồ SVG trong dashboard nền tảng (spec platform-overview-dashboard R-9, R-10): bảng màu
 * của bốn nhóm kết quả (chỉ token `@theme`, màu chỉ là phụ — mỗi nhóm luôn có tên bằng chữ ở chú thích), chú thích,
 * phụ đề thẻ và dòng trống. Chart vẽ SVG thuần, không thêm thư viện.
 */
import type { ReactNode } from "react";
import { cn } from "@/lib/format";
import { t, type MessageDescriptor } from "@/lib/i18n";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import type { PlatformOutcomes } from "@/lib/insightsPlatformApi";

export interface OutcomeStyle {
  key: keyof PlatformOutcomes;
  label: MessageDescriptor;
  /** Lớp token cho phần tử SVG tô màu. */
  fill: string;
  /** Lớp token cho vòng (stroke). */
  stroke: string;
  /** Lớp token cho ô vuông chú thích / thanh HTML. */
  bg: string;
}

/** Thứ tự xếp chồng từ dưới lên và thứ tự chú thích: trọn luồng → có người → đang chạy → lỗi. */
export const OUTCOMES: readonly OutcomeStyle[] = [
  { key: "full_auto", label: MSG.outFullAuto, fill: "fill-accent", stroke: "stroke-accent", bg: "bg-accent" },
  { key: "human", label: MSG.outHuman, fill: "fill-accent/40", stroke: "stroke-accent/40", bg: "bg-accent/40" },
  { key: "running", label: MSG.outRunning, fill: "fill-status-warn", stroke: "stroke-status-warn", bg: "bg-status-warn" },
  { key: "failed", label: MSG.outFailed, fill: "fill-status-err", stroke: "stroke-status-err", bg: "bg-status-err" },
];

export interface LegendItem {
  id: string;
  label: string;
  /** Lớp `bg-*` token của ô vuông. */
  bg: string;
}

/** Chú thích dưới biểu đồ: ô vuông màu + tên. */
export function Legend({ items, className }: { items: LegendItem[]; className?: string }) {
  return (
    <ul className={cn("flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted", className)}>
      {items.map((it) => (
        <li key={it.id} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={cn("inline-block h-2.5 w-2.5 rounded-sm", it.bg)} />
          {it.label}
        </li>
      ))}
    </ul>
  );
}

/** Chú thích của bốn nhóm kết quả. */
export function outcomeLegend(): LegendItem[] {
  return OUTCOMES.map((o) => ({ id: o.key, label: t(o.label), bg: o.bg }));
}

/** Phụ đề nhỏ cạnh tiêu đề thẻ (đi vào `aside` của `OverviewCard`). */
export function Sub({ children }: { children: ReactNode }) {
  return <span className="text-xs text-muted">{children}</span>;
}

/** Chữ của trục / nhãn trong SVG: màu `muted` theo theme, cỡ theo viewBox. */
export const AXIS_TEXT = "fill-muted";
/** Đường kẻ ngang của lưới biểu đồ. */
export const GRID_LINE = "stroke-line";

export interface BarSeg {
  value: number;
  /** Lớp `fill-*` token. */
  fill: string;
}

const BAR_H = 8;

/**
 * Thanh ngang xếp chồng bằng SVG co giãn theo bề rộng khung (viewBox 0–100). `max` là giá trị ứng với 100% bề rộng
 * (các thanh cùng bảng dùng chung một `max` nên so sánh được); nền nhạt cho thấy phần còn trống. Thanh chỉ là hình —
 * tên và số nằm ở chữ HTML cạnh nó (nên `aria-hidden`).
 */
export function SegBar({ segments, max, className }: { segments: BarSeg[]; max: number; className?: string }) {
  const safe = max > 0 ? max : 1;
  const bars = segments.reduce<{ w: number; at: number }[]>((acc, s) => {
    const prev = acc[acc.length - 1];
    const at = prev ? prev.at + prev.w : 0;
    acc.push({ at, w: Math.min(100 - at, (Math.max(0, s.value) / safe) * 100) });
    return acc;
  }, []);
  return (
    <svg viewBox={`0 0 100 ${BAR_H}`} preserveAspectRatio="none" aria-hidden="true" className={cn("h-2.5 w-full", className)}>
      <rect x={0} y={0} width={100} height={BAR_H} rx={1} className="fill-line/60" />
      {segments.map((s, i) => {
        const { w, at } = bars[i];
        return w > 0 ? <rect key={i} x={at} y={0} width={w} height={BAR_H} className={s.fill} /> : null;
      })}
    </svg>
  );
}
