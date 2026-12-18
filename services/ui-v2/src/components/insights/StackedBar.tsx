/**
 * Thanh xếp chồng toàn chiều ngang dùng chung của tab "Tổng quan" (spec insights-ticket-dashboard §Design 3; #3377):
 * tách ra từ thanh trạng thái ticket để các khối khác (Monitor, trạng thái Jira, thời gian xử lý) vẽ CÙNG một thanh,
 * không viết lại. Mỗi đoạn là một `HoverTip` (nút có `aria-label` đủ nghĩa, tooltip khi rê chuột / focus) rộng theo
 * `weight`; số trong đoạn chỉ in khi đoạn chiếm ít nhất {@link LABEL_MIN_SHARE} của tổng (hẹp hơn thì chỉ rê chuột).
 * Đoạn `weight = 0` không vẽ — số 0 vẫn bấm được ở chú thích / dòng của khối gọi. Màu chỉ là phụ: tên luôn có chữ
 * (R-11). Màu qua token `@theme`; khối gọi chọn `swatch` từ {@link STATUS_SWATCH} (nhóm kết quả) hoặc
 * {@link seriesSwatch} (chuỗi không có ngữ nghĩa tốt/xấu như tên trạng thái Jira, Monitor).
 */
import type { ReactNode } from "react";
import { cn } from "@/lib/format";
import { HoverTip } from "@/components/insights/HoverTip";
import { openAria } from "@/components/insights/OverviewPanel.messages";
import type { StatusGroupId } from "@/lib/insightsTicketsApi";

/** Lớp nền token của từng nhóm kết quả — hai nhóm "đang xử lý" cùng màu xám (vẽ chung một đoạn). */
export const STATUS_SWATCH: Record<StatusGroupId, string> = {
  auto_done: "bg-status-ok",
  rerun_done: "bg-status-info",
  manual_done: "bg-tab-teams",
  system_error: "bg-status-err",
  needs_review: "bg-status-warn",
  running: "bg-muted",
  unconcluded: "bg-muted",
};

/** Màu trung tính cho "không có / không đọc được". */
export const NEUTRAL_SWATCH = "bg-muted";

/** Dải màu token cho chuỗi không mang nghĩa tốt/xấu; quá số màu thì quay vòng (tên vẫn có trong tooltip và chú thích). */
const SERIES_SWATCHES = ["bg-accent", "bg-tab-workflows", "bg-tab-teams", "bg-tab-sessions", "bg-domain-legal", "bg-tab-runs"] as const;

export const seriesSwatch = (index: number): string => SERIES_SWATCHES[index % SERIES_SWATCHES.length];

/** Đoạn có số in trong thanh khi chiếm ít nhất ngần này của tổng (hẹp hơn thì chỉ rê chuột). */
export const LABEL_MIN_SHARE = 0.06;

export interface StackSegment {
  id: string;
  /** Bề rộng tương đối của đoạn (số ticket, hoặc số giây trung bình). */
  weight: number;
  /** Chữ in trong đoạn khi đủ rộng. */
  text: ReactNode;
  /** Lớp `bg-*` token. */
  swatch: string;
  tip: ReactNode;
  /** Câu mô tả đoạn (không kèm "Mở danh sách") — thành `aria-label` sau khi thêm "Mở danh sách nguồn.". */
  label: string;
  onClick: () => void;
  testId?: string;
}

export function StackedBar({ segments, total, testId, ariaLabel, className }: {
  segments: StackSegment[];
  /** Mẫu số của ngưỡng in số; mặc định = tổng `weight`. */
  total?: number;
  testId?: string;
  /** Nhãn a11y của cả thanh. */
  ariaLabel?: string;
  className?: string;
}) {
  const shown = segments.filter((s) => s.weight > 0);
  if (shown.length === 0) return null;
  const sum = total ?? shown.reduce((acc, s) => acc + s.weight, 0);
  return (
    <div
      role={ariaLabel ? "group" : undefined}
      aria-label={ariaLabel}
      className={cn("flex h-8 w-full gap-0.5", className)}
      data-testid={testId}
    >
      {shown.map((s) => (
        <HoverTip
          key={s.id}
          tip={s.tip}
          label={openAria(s.label)}
          onClick={s.onClick}
          testId={s.testId}
          style={{ flexGrow: s.weight, flexBasis: 0 }}
          className={`grid place-items-center rounded-md text-xs font-bold text-card ${s.swatch}`}
        >
          {sum > 0 && s.weight / sum >= LABEL_MIN_SHARE ? s.text : null}
        </HoverTip>
      ))}
    </div>
  );
}
