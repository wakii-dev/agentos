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
  reasonCategory: { id: "work.approvals.decision.reason-category", defaultMessage: "Nhóm lý do", description: "Nhãn ô chọn nhóm lý do" },
  chooseCategory: { id: "work.approvals.decision.choose-category", defaultMessage: "— Chọn nhóm lý do —", description: "Lựa chọn trống của ô nhóm lý do" },
  categoryRequired: { id: "work.approvals.decision.category-required", defaultMessage: "Hãy chọn nhóm lý do.", description: "Lỗi khi chưa chọn nhóm lý do" },
  reasonNote: { id: "work.approvals.decision.reason-note", defaultMessage: "Ghi chú lý do", description: "Nhãn ô ghi chú lý do" },
  noteCount: { id: "work.approvals.decision.note-count", defaultMessage: "Đã nhập {count}/{min} ký tự tối thiểu.", description: "Gợi ý độ dài ghi chú; {count} đã nhập, {min} tối thiểu" },
  notePlaceholder: { id: "work.approvals.decision.note-placeholder", defaultMessage: "Nói rõ căn cứ quyết định để người sau tra lại được.", description: "Placeholder ô ghi chú lý do" },
  noteTooShort: { id: "work.approvals.decision.note-too-short", defaultMessage: "Ghi chú cần ít nhất {min} ký tự.", description: "Lỗi ghi chú quá ngắn; {min} = số ký tự tối thiểu" },
  reject: { id: "work.approvals.decision.reject", defaultMessage: "Từ chối", description: "Nút từ chối phiếu" },
  sending: { id: "work.approvals.decision.sending", defaultMessage: "Đang gửi…", description: "Nút duyệt khi đang gửi" },
  requiredEmpty: { id: "work.approvals.decision.required-empty", defaultMessage: "Ô này bắt buộc — chọn giá trị trước khi duyệt.", description: "Lỗi khi duyệt mà một ô sửa bắt buộc còn trống" },
  readOnly: { id: "work.approvals.decision.read-only", defaultMessage: "Phiếu này anh chị thấy nhưng không phải người duyệt nên chỉ xem được.", description: "Ghi chú khi phiếu chỉ xem (can_decide=false) mà không có lý do cụ thể" },
  approve: { id: "work.approvals.decision.approve", defaultMessage: "Đồng ý duyệt", description: "Nút đồng ý duyệt phiếu" },
});
