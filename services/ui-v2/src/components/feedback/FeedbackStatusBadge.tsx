/** Chip trạng thái báo cáo — token ngữ nghĩa (`bg-status-*-bg` / `text-status-*`), không palette thô (P4). */
import { Badge } from "@/components/ui";
import { enumLabel } from "@/lib/enumLabel";
import type { FeedbackStatus } from "@/lib/feedbackTypes";
import { STATUS_LABELS } from "@/components/feedback/feedbackMessages";

const NEUTRAL = "bg-card-2 text-muted";

export const STATUS_TONE: Readonly<Record<FeedbackStatus, string>> = {
  received: "bg-status-info-bg text-status-info",
  triaging: "bg-status-info-bg text-status-info",
  need_info: "bg-status-warn-bg text-status-warn",
  in_progress: "bg-status-info-bg text-status-info",
  resolved: "bg-status-ok-bg text-status-ok",
  not_a_bug: NEUTRAL,
  duplicate: NEUTRAL,
  closed: NEUTRAL,
};

export function statusLabel(status: string | null | undefined): string {
  return enumLabel(STATUS_LABELS, status, "feedback.status");
}

export function FeedbackStatusBadge({ status }: { status: FeedbackStatus }) {
  return (
    <Badge className={STATUS_TONE[status] ?? NEUTRAL} data-status={status}>
      {statusLabel(status)}
    </Badge>
  );
}
