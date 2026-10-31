/**
 * Chữ hiển thị của `lib/approvalsApi.ts` (phiếu duyệt + việc chờ tôi) — descriptor, dịch lúc
 * gọi (spec ui-i18n-en T-9). Tách file vì `approvalsApi.ts` đã gần budget 500 LOC.
 */
import { defineMessages } from "@/lib/i18n";

export const APPROVALS_API_MSG = defineMessages({
  audiencePublic: { id: "work.approvals-api.audience-public", defaultMessage: "Công khai", description: "Người đọc của lần gửi ra ngoài: công khai" },
  audienceDirect: { id: "work.approvals-api.audience-direct", defaultMessage: "Tin nhắn tới một người", description: "Người đọc của lần gửi ra ngoài: tin nhắn riêng tới một người" },
  externalLabel: { id: "work.approvals-api.external-content", defaultMessage: "Nội dung từ bên ngoài", description: "Nhãn huy hiệu: nội dung dựa trên dữ liệu đọc từ hãng ngoài" },
  externalHint: {
    id: "work.approvals-api.external-content-hint",
    defaultMessage: "Bài/trả lời này dựa trên dữ liệu đọc từ hãng ngoài (comment, tin nhắn) — dữ liệu không tin cậy, đọc kỹ trước khi duyệt.",
    description: "Giải thích huy hiệu nội dung từ bên ngoài (dữ liệu không tin cậy)",
  },
  titleWithName: { id: "work.approvals-api.title-with-workflow", defaultMessage: "{name} — cần anh/chị duyệt", description: "Tiêu đề dự phòng của phiếu duyệt; {name} = tên quy trình" },
  titleGeneric: { id: "work.approvals-api.title-generic", defaultMessage: "Một ca làm cần anh/chị duyệt", description: "Tiêu đề dự phòng khi phiếu không có tiêu đề và không biết tên quy trình" },
  reasonCompliance: { id: "work.approvals-api.reason-compliance", defaultMessage: "Tuân thủ quy định", description: "Nhóm lý do quyết định: tuân thủ" },
  reasonRisk: { id: "work.approvals-api.reason-risk", defaultMessage: "Rủi ro", description: "Nhóm lý do quyết định: rủi ro" },
  reasonDataQuality: { id: "work.approvals-api.reason-data-quality", defaultMessage: "Chất lượng dữ liệu", description: "Nhóm lý do quyết định: chất lượng dữ liệu" },
  reasonProcessException: { id: "work.approvals-api.reason-process-exception", defaultMessage: "Ngoại lệ quy trình", description: "Nhóm lý do quyết định: ngoại lệ quy trình" },
  reasonOther: { id: "work.approvals-api.reason-other", defaultMessage: "Lý do khác", description: "Nhóm lý do quyết định: khác" },
  statusPending: { id: "work.approvals-api.status-pending", defaultMessage: "Chờ duyệt", description: "Trạng thái phiếu duyệt: đang chờ" },
  statusApproved: { id: "work.approvals-api.status-approved", defaultMessage: "Đã duyệt", description: "Trạng thái phiếu duyệt: đã duyệt" },
  statusRejected: { id: "work.approvals-api.status-rejected", defaultMessage: "Đã từ chối", description: "Trạng thái phiếu duyệt: đã từ chối" },
  riskLow: { id: "work.approvals-api.risk-low", defaultMessage: "Rủi ro thấp", description: "Huy hiệu mức rủi ro thấp" },
  riskMed: { id: "work.approvals-api.risk-med", defaultMessage: "Rủi ro trung bình", description: "Huy hiệu mức rủi ro trung bình" },
  riskHigh: { id: "work.approvals-api.risk-high", defaultMessage: "Rủi ro cao", description: "Huy hiệu mức rủi ro cao" },
  errSelfApproval: {
    id: "work.approvals-api.error-self-approval",
    defaultMessage: "Bạn là người tạo yêu cầu này nên không thể tự duyệt. Nhờ một người duyệt khác xử lý phiếu này.",
    description: "Lỗi khi người tạo yêu cầu tự duyệt phiếu của mình",
  },
  listLoadError: { id: "work.approvals-api.list-load-error", defaultMessage: "Không tải được danh sách — vui lòng thử lại.", description: "Lỗi chung khi tải danh sách phiếu duyệt / việc chờ (thao tác ĐỌC, chưa ghi gì)" },
  errRetry: { id: "work.approvals-api.error-retry", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung khi quyết định phiếu thất bại" },
  errNoDecide: { id: "work.approvals-api.error-no-decide", defaultMessage: "Bạn không có quyền quyết định phiếu này (cần quyền approvals.decide).", description: "Lỗi 403 khi quyết định phiếu (giữ nguyên tên quyền approvals.decide)" },
  errNotFound: { id: "work.approvals-api.error-not-found", defaultMessage: "Không tìm thấy phiếu duyệt này — có thể nó vừa bị xoá.", description: "Lỗi 404 phiếu duyệt" },
  errRedelivery: {
    id: "work.approvals-api.error-redelivery",
    defaultMessage: "Đã ghi quyết định nhưng chưa báo được cho quy trình. Hệ thống đã xếp hàng gửi lại — kiểm tra lại sau ít phút.",
    description: "Lỗi 503: quyết định đã ghi nhưng chưa gửi được tín hiệu cho quy trình",
  },
  taskOtp: { id: "work.approvals-api.task-otp", defaultMessage: "Nhập mã OTP", description: "Loại việc chờ: nhập mã OTP" },
  taskCredential: { id: "work.approvals-api.task-credential", defaultMessage: "Nhập thông tin đăng nhập", description: "Loại việc chờ: nhập thông tin đăng nhập" },
  taskCaptcha: { id: "work.approvals-api.task-captcha", defaultMessage: "Giải captcha", description: "Loại việc chờ: giải captcha" },
  taskConfirm: { id: "work.approvals-api.task-confirm", defaultMessage: "Xác nhận", description: "Loại việc chờ: xác nhận" },
  taskInput: { id: "work.approvals-api.task-input", defaultMessage: "Nhập dữ liệu", description: "Loại việc chờ: nhập dữ liệu" },
  taskLogin: { id: "work.approvals-api.task-login-required", defaultMessage: "Cần đăng nhập / kết nối", description: "Loại việc chờ: cần đăng nhập cổng nguồn hoặc đăng ký kết nối" },
  taskChatConfirm: { id: "work.approvals-api.task-chat-confirm", defaultMessage: "Xác nhận trong trò chuyện", description: "Loại việc chờ: xác nhận kế hoạch trong khung trò chuyện" },
  taskErrRetry: { id: "work.approvals-api.task-error-retry", defaultMessage: "Không gửi được — vui lòng thử lại.", description: "Lỗi chung khi hoàn thành việc chờ" },
  taskErrNotPending: { id: "work.approvals-api.task-error-not-pending", defaultMessage: "Việc này không còn ở trạng thái chờ — có thể người khác đã xử lý.", description: "Lỗi 400 khi việc không còn chờ" },
  taskErrNotFound: { id: "work.approvals-api.task-error-not-found", defaultMessage: "Không tìm thấy việc này — có thể nó đã hết hạn.", description: "Lỗi 404 việc chờ" },
  taskErrNoManage: { id: "work.approvals-api.task-error-no-manage", defaultMessage: "Bạn không có quyền xử lý việc này (cần quyền tasks.manage).", description: "Lỗi 403 khi xử lý việc (giữ nguyên tên quyền tasks.manage)" },
});
