/**
 * Thẻ của tin về lượt chạy do chat khởi chạy (spec access-request-chat-self-service
 * R-8/R-12): phiếu duyệt đang chờ + chip "Em đăng nhập rồi, kiểm lại".
 *
 * Presentational: dữ liệu do server dựng (`chat_run_followup.compose`); bấm chip ⇒
 * `onRecheck` (hook `useKbChat.recheckRun` gọi `POST /kb/chat/recheck` và theo dõi lượt
 * chạy mới trong cùng hội thoại). Tách khỏi `IntentCards.tsx` (budget 300 LOC, rules §6.2).
 */
import type { ReactNode } from "react";
import { RotateCcw } from "lucide-react";
import type { KbApprovalCard, KbNextStepOption } from "@/lib/kbTypes";
import { Badge, Button } from "@/components/ui";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  following: { id: "kb.intent-run-cards.following", defaultMessage: "Đang theo dõi lượt chạy", description: "Chữ theo dõi ca làm trong chat" },
  approver: { id: "kb.intent-run-cards.approver", defaultMessage: "Người duyệt", description: "Chữ theo dõi ca làm trong chat" },
  pending: { id: "kb.intent-run-cards.pending", defaultMessage: "Chờ duyệt", description: "Chữ theo dõi ca làm trong chat" },
  approved: { id: "kb.intent-run-cards.approved", defaultMessage: "Đã duyệt", description: "Chữ theo dõi ca làm trong chat" },
  rejected: { id: "kb.intent-run-cards.rejected", defaultMessage: "Không được duyệt", description: "Chữ theo dõi ca làm trong chat" },
  rechecks: { id: "kb.intent-run-cards.rechecks", defaultMessage: "Kiểm lại yêu cầu", description: "Chữ theo dõi ca làm trong chat" },
});

/** Chữ giao diện của phần theo dõi lượt chạy — một chỗ duy nhất trên FE. */
export const RUN_FOLLOW = {
  /** Dòng trạng thái khi chat đang theo dõi lượt chạy (chưa có tin kết quả). */
  get following(): string { return t(MSG.following); },
  get approver(): string { return t(MSG.approver); },
  approvalState: translatedTable({
    pending: MSG.pending, approved: MSG.approved, rejected: MSG.rejected,
  }) as Record<KbApprovalCard["state"], string>,
  get rechecks(): string { return t(MSG.rechecks); },
};

/** Chip `recheck:<run_id>` — cùng luật ký tự với server (`_RECHECK_RE`). */
export function isRecheckChip(option: KbNextStepOption): boolean {
  return option.kind === "chip"
    && /^recheck:[A-Za-z0-9][A-Za-z0-9_.-]{0,118}$/.test(option.id);
}

/**
 * Khoá chống trùng theo CHIP: bấm lại cùng chip ⇒ server phát lại đúng lượt chạy lần bấm
 * đầu đã khởi chạy (không chạy hai lần). Giới hạn 128 ký tự của server.
 */
export function recheckIdempotencyKey(chipId: string): string {
  return `kb-${chipId}`.slice(0, 128);
}

function approvalCls(state: KbApprovalCard["state"]): string {
  if (state === "approved") return "bg-status-ok-bg text-status-ok";
  if (state === "rejected") return "bg-status-err-bg text-status-err";
  return "bg-status-warn-bg text-status-warn";
}

/** Thuần hiển thị; nút quyết định do `ChatApprovalCard` truyền vào qua `action`. */
export function ApprovalView({ card, action }: { card: KbApprovalCard; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl bg-card-2 px-3 py-2 text-sm"
      data-card="approval" data-state={card.state}>
      <Badge className={approvalCls(card.state)}>{RUN_FOLLOW.approvalState[card.state]}</Badge>
      <span className="text-ink">
        {RUN_FOLLOW.approver}:{" "}
        <span className="font-semibold">{card.approver_display || card.approver_role}</span>
      </span>
      {action && <span className="ml-auto">{action}</span>}
      {card.blocked_reason && (
        <p className="w-full text-xs text-muted" data-testid="approval-blocked-reason"
          data-i18n="user-content">
          {card.blocked_reason}
        </p>
      )}
    </div>
  );
}

export function RecheckChips({ options, onRecheck, disabled }: {
  options: KbNextStepOption[];
  onRecheck: (option: KbNextStepOption) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label={RUN_FOLLOW.rechecks}
      data-card="recheck">
      {options.map((o) => (
        <Button key={o.id} type="button" variant="ghost" disabled={disabled}
          className="rounded-full px-3 py-1.5 text-xs" onClick={() => onRecheck(o)}>
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          {o.label}
        </Button>
      ))}
    </div>
  );
}
