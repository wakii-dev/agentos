/**
 * Một lần quyết định phiếu duyệt: gọi `POST /approvals/{id}/decide`, làm mới những gì phiếu
 * ảnh hưởng, giữ lời lỗi cho hộp quyết định. Dùng chung cho trang `/approvals` và thẻ duyệt
 * trong chat (spec chat-inline-approval R-3): một đường quyết định, không có bản chép thứ hai.
 *
 * Hai điều dễ sai, xử lý ở đây:
 *   1. **Chưa đủ quorum**: backend trả `{status:"pending", approvals:k, required:N}` và KHÔNG
 *      chạy tiếp ca làm. Báo "đã duyệt" lúc đó là nói sai ⇒ `decisionNotice` nêu còn thiếu ai.
 *   2. **403 tự duyệt việc của mình** (TD-0465): `errorMessage` giữ nguyên lời backend.
 */
import { useCallback, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { defineMessages, t } from "@/lib/i18n";
import { ApiError } from "@/lib/http";
import {
  approvalErrorMessage,
  approvalsApi,
  isQuorumPending,
  quorumRemaining,
  type ApprovalDecisionResult,
} from "@/lib/approvalsApi";
import { amendmentFieldErrors, type ApprovalAmendments } from "@/lib/approvalAmendments";

const MSG = defineMessages({
  quorumPending: {
    id: "work.approvals.page.quorum-pending",
    defaultMessage: "Đã ghi chữ ký của bạn. Phiếu cần thêm {n, plural, other {{n} người duyệt}} nữa mới chạy tiếp.",
    description: "Thông báo khi chưa đủ quorum; {n} = số người duyệt còn thiếu",
  },
  approved: { id: "work.approvals.page.approved", defaultMessage: "Đã duyệt phiếu.", description: "Thông báo sau khi duyệt" },
  rejected: { id: "work.approvals.page.rejected", defaultMessage: "Đã từ chối phiếu.", description: "Thông báo sau khi từ chối" },
});

export interface ApprovalDecisionVars {
  id: string;
  status: "approved" | "rejected";
  /** Ghi chú (đã trim); rỗng ⇒ không gửi `reason_note` (Đồng ý không cần ghi chú — ADR-0104). */
  note: string;
  amendments?: ApprovalAmendments;
  /** Tên ô điền sẵn người duyệt để nguyên (spec approval-card-prefill R-8). */
  prefilled?: string[];
}

/** Câu báo sau một quyết định đã ghi. */
export function decisionNotice(
  status: ApprovalDecisionVars["status"], result: ApprovalDecisionResult,
): string {
  if (status === "approved" && isQuorumPending(result)) {
    return t(MSG.quorumPending, { n: quorumRemaining(result) });
  }
  return status === "approved" ? t(MSG.approved) : t(MSG.rejected);
}

export function useApprovalDecision({ onDecided, onFailed }: {
  onDecided?: (result: ApprovalDecisionResult, vars: ApprovalDecisionVars) => void;
  onFailed?: (error: unknown) => void;
} = {}) {
  const queryClient = useQueryClient();
  const [errorMessage, setErrorMessage] = useState("");
  /** Lỗi theo ô sửa trên phiếu (R-10, 422 `fields`) — hiện dưới đúng ô. */
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const clearErrors = useCallback(() => {
    setErrorMessage("");
    setFieldErrors({});
  }, []);

  const mutation = useMutation({
    mutationFn: (vars: ApprovalDecisionVars) =>
      approvalsApi.decide(vars.id, {
        status: vars.status,
        ...(vars.note ? { reason_note: vars.note } : {}),
        // R-10: chỉ khi người duyệt đã sửa ô — không sửa ⇒ thân y như cũ.
        ...(vars.amendments ? { amendments: vars.amendments } : {}),
        ...(vars.prefilled ? { prefilled: vars.prefilled } : {}),
      }),
    onSuccess: (result, vars) => {
      // Làm mới cả danh sách phiếu lẫn ca làm liên quan (trạng thái ca làm đổi
      // khi phiếu thành terminal).
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
      queryClient.invalidateQueries({ queryKey: ["run"] });
      clearErrors();
      onDecided?.(result, vars);
    },
    onError: (error) => {
      setErrorMessage(approvalErrorMessage(error));
      setFieldErrors(amendmentFieldErrors(error));
      // 409 (phiếu chờ người phụ trách đăng ký PAT #2156, ca làm đã kết thúc #2111): đọc lại
      // danh sách để phiếu hiện đúng trạng thái server vừa nêu (khung vàng / đã đóng).
      if (error instanceof ApiError && error.status === 409) {
        queryClient.invalidateQueries({ queryKey: ["approvals"] });
      }
      onFailed?.(error);
    },
  });

  return {
    decide: mutation.mutate,
    deciding: mutation.isPending,
    errorMessage,
    fieldErrors,
    clearErrors,
  };
}
