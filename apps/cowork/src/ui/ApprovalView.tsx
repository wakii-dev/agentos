/**
 * An approval inside the conversation. It offers the review only while the run still
 * waits for it: once the run moved on, or the host says the ticket is no longer
 * pending, the line says so instead of keeping a button that can only fail.
 */
import { useState } from "react";
import { CheckCircle2 } from "lucide-react";

import { Badge, Button, ErrorNote } from "@/components/ui";

import type { ApprovalCard } from "../cards";
import { describeReviewError } from "../session";
import type { CoworkChat } from "./useCoworkChat";

const DECIDED: Readonly<Record<ApprovalCard["state"], string>> = {
  approved: "Đã duyệt",
  rejected: "Đã từ chối duyệt",
  pending: "Phiếu duyệt đã được xử lý",
};

export function ApprovalView({ card, chat, onReview }: {
  card: ApprovalCard;
  chat: CoworkChat;
  onReview: (id: string) => void | Promise<void>;
}) {
  const [gone, setGone] = useState(false);
  const [error, setError] = useState("");
  const phase = chat.late[card.run_id]?.phase ?? chat.runs[card.run_id]?.phase;
  const open = card.state === "pending" && !gone && (!phase || phase === "awaiting_approval");
  const review = async () => {
    setError("");
    try {
      await onReview(card.approval_id);
    } catch (e: unknown) {
      if (String(e).includes("approval_not_pending")) {
        setGone(true);
      } else setError(describeReviewError(e));
    }
  };
  return (
    <div data-testid="card-approval" data-card="approval" data-state={open ? "pending" : "closed"}
      className="flex flex-wrap items-center gap-2 text-sm">
      {open ? (
        <>
          <Badge className="bg-status-warn-bg text-status-warn">Chờ duyệt</Badge>
          {/* Without a name the server sends a role code: that is not for a person to read. */}
          {card.approver_display
            ? <span className="text-ink">Người duyệt: <span className="font-semibold">{card.approver_display}</span></span>
            : <span className="text-ink">Cần duyệt để chạy tiếp</span>}
          <Button className="px-3 py-1 text-xs" data-testid={`review-${card.approval_id}`} onClick={() => void review()}>Mở phiếu duyệt</Button>
        </>
      ) : (
        <p className="flex items-center gap-1.5 text-xs text-muted">
          <CheckCircle2 className="h-4 w-4" aria-hidden="true" />{DECIDED[card.state]}
          {/* A run may ask more than once, and only the inbox has the next ticket. */}
          {phase === "awaiting_approval" && ". Nếu ca làm vẫn chờ, anh chị xem phiếu mới ở thẻ Hộp việc."}
        </p>
      )}
      {error && <ErrorNote message={error} />}
    </div>
  );
}
