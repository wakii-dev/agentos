/** Chữ hiển thị của `ApprovalDecisionDialog.tsx` (tách file vì budget 300 LOC của tsx). */
import { defineMessages } from "@/lib/i18n";

export const DECISION_MSG = defineMessages({
  run: { id: "work.approvals.decision.run", defaultMessage: "Ca làm: {id}", description: "Mã ca làm của phiếu; {id} = run_id" },
  createdAt: { id: "work.approvals.decision.created-at", defaultMessage: "Tạo lúc {time}", description: "Thời điểm tạo phiếu; {time} đã định dạng" },
  amount: { id: "work.approvals.decision.amount", defaultMessage: "Số tiền: <b>{amount} ₫</b>", description: "Số tiền của phiếu (VND); {amount} đã định dạng, in đậm qua thẻ <b>" },
  why: { id: "work.approvals.decision.why", defaultMessage: "Vì sao cần duyệt", description: "Tiêu đề phần lý do cần duyệt" },
  aiSummary: { id: "work.approvals.decision.ai-summary", defaultMessage: "AI tóm tắt (không thay quyết định của bạn)", description: "Tiêu đề phần AI tóm tắt phiếu" },
  settled: {
    id: "work.approvals.decision.settled",
    defaultMessage: "Phiếu đã {status}{hasBy, select, yes { bởi {by}} other {}}{hasAt, select, yes { lúc {at}} other {}}.{hasComment, select, yes { Ghi chú: {comment}} other {}}",
    description: "Câu trạng thái phiếu đã xong; {status} = nhãn trạng thái viết thường, {by} người quyết định, {at} thời điểm, {comment} ghi chú — từng phần chỉ hiện khi has* = yes",
  },
  note: { id: "work.approvals.decision.note", defaultMessage: "Ghi chú", description: "Nhãn ô ghi chú trong hộp Từ chối phiếu" },
  noteRequiredOnReject: { id: "work.approvals.decision.note-required-on-reject", defaultMessage: "Từ chối cần ghi chú ít nhất {min} ký tự — nói rõ vì sao để người sau tra lại được.", description: "Lỗi khi bấm Xác nhận từ chối mà ghi chú trống hoặc quá ngắn; {min} = số ký tự tối thiểu" },
  rejectTitle: { id: "work.approvals.decision.reject-title", defaultMessage: "Từ chối phiếu", description: "Tiêu đề hộp ghi chú hiện ra khi bấm Từ chối một phiếu duyệt" },
  rejectPlaceholder: { id: "work.approvals.decision.reject-placeholder", defaultMessage: "Nói rõ vì sao từ chối để người sau tra lại được.", description: "Placeholder ô ghi chú trong hộp Từ chối phiếu" },
  rejectHint: { id: "work.approvals.decision.reject-hint", defaultMessage: "Ít nhất {min} ký tự. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.", description: "Gợi ý dưới ô ghi chú của hộp Từ chối phiếu; {min} = số ký tự tối thiểu" },
  rejectCancel: { id: "work.approvals.decision.reject-cancel", defaultMessage: "Huỷ", description: "Nút đóng hộp Từ chối phiếu mà chưa gửi gì" },
  rejectConfirm: { id: "work.approvals.decision.reject-confirm", defaultMessage: "Xác nhận từ chối", description: "Nút gửi quyết định từ chối kèm ghi chú trong hộp Từ chối phiếu" },  reject: { id: "work.approvals.decision.reject", defaultMessage: "Từ chối", description: "Nút từ chối phiếu" },
  sending: { id: "work.approvals.decision.sending", defaultMessage: "Đang gửi…", description: "Nút duyệt khi đang gửi" },
  requiredEmpty: { id: "work.approvals.decision.required-empty", defaultMessage: "Ô này bắt buộc — chọn giá trị trước khi duyệt.", description: "Lỗi khi duyệt mà một ô sửa bắt buộc còn trống" },
  readOnly: { id: "work.approvals.decision.read-only", defaultMessage: "Phiếu này anh chị thấy nhưng không phải người duyệt nên chỉ xem được.", description: "Ghi chú khi phiếu chỉ xem (can_decide=false) mà không có lý do cụ thể" },
  approve: { id: "work.approvals.decision.approve", defaultMessage: "Đồng ý duyệt", description: "Nút đồng ý duyệt phiếu" },
});
