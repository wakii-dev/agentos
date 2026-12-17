/**
 * Phần dùng chung của khối "Ticket theo dự án và loại yêu cầu" (spec insights-ticket-dashboard §Design 3, 7): nhãn
 * tăng giảm, câu công thức trong tooltip, thanh bấm được, nút "kỳ trước N". Dự án ghi phần trăm, loại yêu cầu ghi số
 * tuyệt đối — cùng một hàm chênh lệch, khác cách ghi (§Design 7). Mọi số do backend đếm; ở đây chỉ so hai số đã có.
 */
import type { ReactNode } from "react";
import { cn, fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { MSG as SHARED, openAria } from "@/components/insights/OverviewPanel.messages";
import type { TicketListTarget, TicketPeriod } from "@/lib/insightsTicketsApi";

export const MSG = defineMessages({
  periodTip: { id: "misc.insights.tickets.projects.bar-tip", defaultMessage: "{key} · {period} ({range}) · {n} ticket", description: "Tooltip số / thanh của một kỳ; {key} = dự án hoặc loại, {period} = Kỳ này/Kỳ trước" },
  previous: { id: "misc.insights.tickets.delta.previous", defaultMessage: "kỳ trước {n}", description: "Nút số của kỳ trước, đặt dưới / cạnh số kỳ này" },
  isNew: { id: "misc.insights.tickets.delta.new", defaultMessage: "mới", description: "Nhãn: kỳ trước bằng 0" },
  up: { id: "misc.insights.tickets.delta.up", defaultMessage: "Công thức: {now} so với {before}, tăng {d}", description: "Tooltip nhãn tăng" },
  down: { id: "misc.insights.tickets.delta.down", defaultMessage: "Công thức: {now} so với {before}, giảm {d}", description: "Tooltip nhãn giảm" },
  same: { id: "misc.insights.tickets.delta.same", defaultMessage: "Công thức: {now} so với {before}, không đổi", description: "Tooltip nhãn không đổi" },
  newTip: { id: "misc.insights.tickets.delta.new-tip", defaultMessage: "Công thức: {now} so với 0 ở kỳ trước", description: "Tooltip nhãn 'mới'" },
  deltaAria: { id: "misc.insights.tickets.delta.aria", defaultMessage: "{key}: {formula}", description: "aria-label nhãn tăng giảm; {formula} = công thức" },
});

export type Open = (target: TicketListTarget) => void;
export interface PeriodLabels {
  current: string;
  previous: string;
}

const UP = "▲";
const DOWN = "▼";

/** Câu công thức của nhãn tăng giảm (tooltip + aria-label): "249 so với 172, tăng 77". */
export function formula(now: number, before: number): string {
  if (before === 0) return t(MSG.newTip, { now: fmtNumber(now) });
  const d = now - before;
  const args = { now: fmtNumber(now), before: fmtNumber(before), d: fmtNumber(Math.abs(d)) };
  return t(d > 0 ? MSG.up : d < 0 ? MSG.down : MSG.same, args);
}

export interface Delta {
  text: string;
  /** Kỳ trước bằng 0 ⇒ "mới" (vẽ viền, không nền). */
  isNew: boolean;
}

/** Nhãn của dự án: ▲/▼ + phần trăm; kỳ trước 0 ⇒ "mới"; bằng nhau ⇒ "0%"; hai kỳ đều 0 ⇒ không nhãn. */
export function percentDelta(now: number, before: number): Delta | null {
  if (now === 0 && before === 0) return null;
  if (before === 0) return { text: t(MSG.isNew), isNew: true };
  if (now === before) return { text: `${fmtNumber(0)}%`, isNew: false };
  const pct = Math.round((Math.abs(now - before) / before) * 100);
  return { text: `${now > before ? UP : DOWN} ${fmtNumber(pct)}%`, isNew: false };
}

/** Nhãn của loại yêu cầu: ▲/▼ + chênh tuyệt đối; kỳ trước 0 ⇒ "mới"; bằng nhau ⇒ không nhãn. */
export function absoluteDelta(now: number, before: number): Delta | null {
  if (now === before) return null;
  if (before === 0) return { text: t(MSG.isNew), isNew: true };
  return { text: `${now > before ? UP : DOWN} ${fmtNumber(Math.abs(now - before))}`, isNew: false };
}

/** Tooltip của số / thanh một kỳ: "FADS · Kỳ trước (04/12 – 10/12) · 172 ticket". */
export function periodTip(key: string, period: TicketPeriod, labels: PeriodLabels, n: number): string {
  return t(MSG.periodTip, {
    key, period: t(period === "current" ? SHARED.current : SHARED.previous), range: labels[period], n: fmtNumber(n),
  });
}

/**
 * Thanh bấm được: vùng bấm cao 24px (HoverTip), phần màu mỏng bên trong. `n = 0` ⇒ mẩu viền rỗng vẫn bấm được.
 * Bề rộng theo `n / max` của chính khối.
 */
export function Bar({ tip, n, max, tone, onClick, testId }: {
  tip: string; n: number; max: number; tone: string; onClick: () => void; testId?: string;
}) {
  return (
    <HoverTip
      tip={tip}
      label={openAria(tip)}
      onClick={onClick}
      testId={testId}
      style={{ width: `${max > 0 ? (n / max) * 100 : 0}%` }}
      className="relative flex items-center"
    >
      <span aria-hidden="true" className={cn("block h-2.5 w-full rounded-sm", n > 0 ? tone : "border border-line")} />
    </HoverTip>
  );
}

/** Nhãn tăng giảm bấm được: mở danh sách kỳ này (ngăn có nút chuyển sang kỳ trước — §Design 3). */
export function DeltaPill({ delta, subject, now, before, tone, onClick, testId }: {
  delta: Delta; subject: string; now: number; before: number; tone: string; onClick: () => void; testId?: string;
}) {
  const f = formula(now, before);
  return (
    <HoverTip
      tip={f}
      label={openAria(t(MSG.deltaAria, { key: subject, formula: f }))}
      onClick={onClick}
      testId={testId}
      className={cn(
        "shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold",
        delta.isNew ? "border border-line bg-transparent text-muted" : tone,
      )}
    >
      {delta.text}
    </HoverTip>
  );
}

/** Nút số chữ nhạt, vd "kỳ trước 172". */
export function MutedNumber({ tip, onClick, testId, children }: {
  tip: string; onClick: () => void; testId?: string; children: ReactNode;
}) {
  return (
    <HoverTip
      tip={tip}
      label={openAria(tip)}
      onClick={onClick}
      testId={testId}
      className="whitespace-nowrap rounded-lg px-1 text-xs text-muted hover:text-accent"
    >
      {children}
    </HoverTip>
  );
}
