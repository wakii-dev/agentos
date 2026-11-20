/**
 * Biểu tượng mức ưu tiên của ticket Jira (#2151): cùng quy ước Jira — mũi tên lên cho mức cao,
 * dấu bằng cho trung bình, mũi tên xuống cho mức thấp. Tên mức đọc không phân biệt hoa thường;
 * mức lạ ⇒ không vẽ gì (chữ ưu tiên vẫn hiện bên cạnh, nên icon chỉ để trang trí).
 */
import { ChevronDown, ChevronUp, ChevronsDown, ChevronsUp, Equal, type LucideIcon } from "lucide-react";

const LEVELS: Record<string, { Icon: LucideIcon; cls: string }> = {
  highest: { Icon: ChevronsUp, cls: "text-status-err" },
  blocker: { Icon: ChevronsUp, cls: "text-status-err" },
  critical: { Icon: ChevronsUp, cls: "text-status-err" },
  high: { Icon: ChevronUp, cls: "text-status-err" },
  major: { Icon: ChevronUp, cls: "text-status-err" },
  medium: { Icon: Equal, cls: "text-status-warn" },
  low: { Icon: ChevronDown, cls: "text-status-info" },
  minor: { Icon: ChevronDown, cls: "text-status-info" },
  lowest: { Icon: ChevronsDown, cls: "text-status-info" },
  trivial: { Icon: ChevronsDown, cls: "text-status-info" },
};

/** Mức này có biểu tượng không (mức lạ / trống ⇒ không) — để nơi gọi chọn icon khác thay thế. */
export function hasPriorityIcon(priority?: string | null): boolean {
  return Boolean(priority && LEVELS[priority.trim().toLowerCase()]);
}

export function TicketPriorityIcon({ priority }: { priority?: string | null }) {
  const level = priority ? LEVELS[priority.trim().toLowerCase()] : undefined;
  if (!level) return null;
  const { Icon, cls } = level;
  return <Icon className={`h-4 w-4 shrink-0 ${cls}`} aria-hidden="true" data-priority={priority} />;
}
