/**
 * Thẻ duyệt trong chat (spec chat-inline-approval R-2/R-3/R-4): phiếu đang chờ mà server nói
 * người đang xem quyết định được (`can_decide`) ⇒ nút mở đúng `ApprovalDecisionDialog` của
 * `/approvals`, gọi đúng `POST /approvals/{id}/decide` qua `useApprovalDecision`. Còn lại thì
 * chỉ đọc, kèm `blocked_reason` nếu có.
 *
 * Container của `ApprovalView` (thuần hiển thị). Thẻ chỉ mang phần tóm tắt nên lúc bấm mới nạp
 * phiếu đầy đủ: API không có đọc một phiếu, `GET /approvals` là cổng đọc sẵn có và lọc cùng luật
 * với cổng `decide`. Không thấy phiếu trong danh sách chờ ⇒ phiếu đã được quyết ở nơi khác.
 *
 * Mọi kết cục đều nạp lại thẻ (`onDecided`). Lỗi thì hộp vẫn mở với lời của backend, kể cả khi
 * thẻ vừa thành chỉ đọc: người dùng phải đọc được vì sao lần bấm vừa rồi không ghi.
 */
import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck } from "lucide-react";
import { ErrorNote, Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import type { KbApprovalCard } from "@/lib/kbTypes";
import {
  approvalsApi, isQuorumPending, listLoadErrorMessage, type Approval,
} from "@/lib/approvalsApi";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { decisionNotice, useApprovalDecision } from "@/components/approvals/useApprovalDecision";
import { ApprovalView } from "@/components/kb/IntentRunCards";

const MSG = defineMessages({
  review: { id: "kb.chat-approval-card.review", defaultMessage: "Xem và duyệt", description: "Nút trên thẻ duyệt trong chat, mở hộp quyết định phiếu" },
  opening: { id: "kb.chat-approval-card.opening", defaultMessage: "Đang mở phiếu…", description: "Nút trên thẻ duyệt trong chat khi đang nạp phiếu" },
  gone: { id: "kb.chat-approval-card.gone", defaultMessage: "Phiếu này không còn chờ duyệt. Trạng thái trên thẻ đang được cập nhật.", description: "Bấm mở phiếu nhưng phiếu đã được quyết ở nơi khác" },
});

export function ChatApprovalCard({ card, onDecided, disabled }: {
  card: KbApprovalCard;
  /** Phiếu vừa đổi ⇒ nạp lại thẻ. Vắng ⇒ bề mặt này không quyết định được: thẻ chỉ đọc. */
  onDecided?: () => void | Promise<void>;
  disabled?: boolean;
}) {
  const queryClient = useQueryClient();
  const [approval, setApproval] = useState<Approval | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  /** Đang nạp lại thẻ sau một quyết định: ẩn nút để không mở lại phiếu vừa quyết. */
  const [refreshing, setRefreshing] = useState(false);
  /** Chữ ký đã ghi nhưng chưa đủ người: thẻ vẫn "Chờ duyệt", nên phải nói riêng. */
  const [notice, setNotice] = useState("");
  /**
   * Quyết định xong thì nút vừa mở hộp không còn: hộp trả focus vào hư không và người dùng bàn
   * phím rơi về đầu trang. Đưa focus về thẻ, nơi trạng thái mới hiện ra.
   */
  const cardRef = useRef<HTMLDivElement>(null);
  const focusCardOnClose = useRef(false);

  useEffect(() => {
    if (card.state !== "pending") setNotice("");
  }, [card.state]);

  useEffect(() => {
    if (approval || !focusCardOnClose.current) return;
    focusCardOnClose.current = false;
    cardRef.current?.focus();
  }, [approval]);

  async function refreshCard() {
    setRefreshing(true);
    try {
      await onDecided?.();
    } finally {
      setRefreshing(false);
    }
  }

  const decision = useApprovalDecision({
    onDecided: (result, vars) => {
      focusCardOnClose.current = true;
      setApproval(null);
      if (vars.status === "approved" && isQuorumPending(result)) {
        setNotice(decisionNotice(vars.status, result));
      }
      void refreshCard();
    },
    onFailed: () => {
      void queryClient.invalidateQueries({ queryKey: ["approvals"] });
      void refreshCard();
    },
  });

  async function open() {
    if (loading) return;
    setLoading(true);
    setLoadError("");
    setNotice("");
    decision.clearErrors();
    try {
      // Cùng khoá với trang `/approvals`; `staleTime: 0` vì phải là danh sách của lúc này.
      const rows = await queryClient.fetchQuery({
        queryKey: ["approvals", "pending"],
        queryFn: () => approvalsApi.list("pending"),
        staleTime: 0,
      });
      const found = rows.find((row) => row.approval_id === card.approval_id);
      if (found) {
        setApproval(found);
      } else {
        setLoadError(t(MSG.gone));
        void refreshCard();
      }
    } catch (error) {
      setLoadError(listLoadErrorMessage(error));
    } finally {
      setLoading(false);
    }
  }

  const canDecide = !!onDecided && card.state === "pending" && card.can_decide === true;
  return (
    <div ref={cardRef} tabIndex={-1} className="flex flex-col gap-2 outline-none">
      <ApprovalView card={card} action={canDecide && !refreshing ? (
        // aria-busy, không `disabled`: nút giữ focus để hộp trả focus về đúng nó khi đóng.
        <Button type="button" variant="ghost" disabled={disabled} aria-busy={loading}
          className="rounded-full px-3 py-1.5 text-xs" onClick={() => void open()}>
          <ClipboardCheck className="h-3.5 w-3.5" aria-hidden="true" />
          {loading ? t(MSG.opening) : t(MSG.review)}
        </Button>
      ) : null} />
      {notice && (
        <p className="rounded-xl bg-status-ok-bg px-3 py-2 text-sm text-status-ok" role="status">
          {notice}
        </p>
      )}
      {loadError && <ErrorNote message={loadError} />}
      <ApprovalDecisionDialog
        approval={approval}
        onClose={() => {
          setApproval(null);
          decision.clearErrors();
        }}
        deciding={decision.deciding}
        errorMessage={decision.errorMessage}
        fieldErrors={decision.fieldErrors}
        onDecide={(status, note, amendments, prefilled) => {
          if (!approval) return;
          decision.decide({ id: approval.approval_id, status, note, amendments, prefilled });
        }}
      />
    </div>
  );
}
