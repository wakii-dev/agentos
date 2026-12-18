/**
 * Tiêu đề hiển thị của một phiếu duyệt (danh sách + hộp quyết định) — `approvalTitle`.
 *
 * Phiếu tự mang tiêu đề/tóm tắt ⇒ dùng luôn, KHÔNG gọi mạng. Phiếu không có chữ ⇒ đọc tên
 * quy trình từ ca làm (`api.getRun`, cùng khoá `["run", id]` với trang kết quả ca làm nên
 * dùng chung cache). Không đọc được (không có quyền xem ca làm, lỗi mạng) ⇒ câu chung —
 * vẫn không bao giờ hiện mã bước.
 *
 * Phiếu gửi thư có mã ticket ⇒ `[MÃ] - tiêu đề` (`mailTitleOf`). Danh sách và hộp quyết định cùng
 * dùng hook này nên hai nơi luôn khớp nhau; phiếu khác không có `mail_view` ⇒ tiêu đề nguyên.
 */
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { approvalOwnTitle, approvalTitle, type Approval } from "@/lib/approvalsApi";
import { mailTitleOf, mailViewOf } from "@/lib/approvalMailView";

export function useApprovalTitle(approval: Approval | null): string {
  const runId = approval?.run_id ?? "";
  const needsRun = !!approval && !!runId && approvalOwnTitle(approval) === null;
  const run = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.getRun(runId),
    enabled: needsRun,
    staleTime: 60_000,
    retry: false,
  });
  if (!approval) return "";
  return mailTitleOf(mailViewOf(approval), approvalTitle(approval, needsRun ? run.data?.workflow_name : null));
}
