/**
 * Tên của mã trên phiếu người duyệt đang mở (spec approval-picker-dropdown R-7, #3081).
 *
 * Server tra tên theo ĐÚNG phiếu này (`GET /approvals/{id}/labels`), không theo cả danh sách: thẻ nhiều
 * shop mở một ô chọn mỗi shop, và ngân sách tra chung cả danh sách từng để các ô của shop sau chỉ còn mã.
 * Chỉ gọi khi phiếu còn chờ, người xem là người duyệt và có ô chọn có tìm; lỗi / chậm ⇒ `undefined`
 * (hộp duyệt hiện mã như trước, không chặn việc mở phiếu).
 */
import { useQuery } from "@tanstack/react-query";
import { approvalAmendmentsApi, editableInputsOf, type ApprovalCardLabels } from "@/lib/approvalAmendments";
import { isApprovalSettled } from "@/lib/approvalDecider";
import type { Approval } from "@/lib/approvalsApi";

export function useApprovalLabels(approval: Approval | null): ApprovalCardLabels | undefined {
  const needs = !!approval && !isApprovalSettled(approval.status) && approval.can_decide !== false
    && editableInputsOf(approval).some((f) => f.has_options === true);
  const labels = useQuery({
    queryKey: ["approvals", approval?.approval_id ?? "", "labels"],
    queryFn: () => approvalAmendmentsApi.labels(approval?.approval_id ?? ""),
    enabled: needs,
    staleTime: 60_000,
    retry: false,
  });
  return labels.data;
}
