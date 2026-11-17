/**
 * Nhãn dùng chung của "Báo lỗi & góp ý" (spec platform-feedback R-2, R-3, R-11, AD-13): loại, mức độ,
 * 8 trạng thái, người thực hiện trên dòng thời gian, lỗi chụp/quay theo mã typed của module capture.
 * Tiếng Việt là bản gốc; EN ở `src/i18n/en/feedback.json`. Tra bằng `enumLabel` (giá trị lạ không làm sập trang).
 */
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";
import type { CaptureErrorCode } from "@/components/feedback/screenCapture";
import type {
  FeedbackActorKind, FeedbackCategory, FeedbackSeverity, FeedbackStatus,
} from "@/lib/feedbackTypes";

const CATEGORY = defineMessages({
  bug: { id: "feedback.category.bug", defaultMessage: "Lỗi hệ thống", description: "Loại báo cáo: chức năng chạy sai / báo lỗi" },
  how_to: { id: "feedback.category.how-to", defaultMessage: "Không biết cách dùng", description: "Loại báo cáo: người dùng không biết thao tác" },
  suggestion: { id: "feedback.category.suggestion", defaultMessage: "Góp ý", description: "Loại báo cáo: đề xuất cải tiến" },
});

const SEVERITY = defineMessages({
  blocker: { id: "feedback.severity.blocker", defaultMessage: "Chặn công việc", description: "Mức độ: không làm tiếp được việc" },
  major: { id: "feedback.severity.major", defaultMessage: "Nghiêm trọng", description: "Mức độ: ảnh hưởng lớn nhưng còn làm được" },
  minor: { id: "feedback.severity.minor", defaultMessage: "Nhỏ", description: "Mức độ: ảnh hưởng nhỏ" },
});

const STATUS = defineMessages({
  received: { id: "feedback.status.received", defaultMessage: "Đã nhận", description: "Trạng thái báo cáo: vừa gửi, chưa ai xem" },
  triaging: { id: "feedback.status.triaging", defaultMessage: "Đang xem xét", description: "Trạng thái báo cáo: team đang phân loại" },
  need_info: { id: "feedback.status.need-info", defaultMessage: "Cần thêm thông tin", description: "Trạng thái báo cáo: team chờ người báo trả lời" },
  in_progress: { id: "feedback.status.in-progress", defaultMessage: "Đang xử lý", description: "Trạng thái báo cáo: đang sửa / làm" },
  resolved: { id: "feedback.status.resolved", defaultMessage: "Đã xử lý", description: "Trạng thái báo cáo: đã sửa xong" },
  not_a_bug: { id: "feedback.status.not-a-bug", defaultMessage: "Không phải lỗi", description: "Trạng thái báo cáo: hệ thống chạy đúng thiết kế" },
  duplicate: { id: "feedback.status.duplicate", defaultMessage: "Trùng báo cáo khác", description: "Trạng thái báo cáo: đã có báo cáo cùng nội dung" },
  closed: { id: "feedback.status.closed", defaultMessage: "Đã đóng", description: "Trạng thái báo cáo: kết thúc, không trả lời thêm được" },
});

const ACTOR = defineMessages({
  reporter: { id: "feedback.actor.reporter", defaultMessage: "Bạn", description: "Người thực hiện trên dòng thời gian: chính người báo" },
  team: { id: "feedback.actor.team", defaultMessage: "Team AI", description: "Người thực hiện trên dòng thời gian: team AI xử lý báo cáo" },
  system: { id: "feedback.actor.system", defaultMessage: "Hệ thống", description: "Người thực hiện trên dòng thời gian: tự động" },
  lead: { id: "feedback.actor.lead", defaultMessage: "Lead mảng", description: "Người thực hiện trên dòng thời gian: lead mảng / người xem mọi báo cáo (không phải người báo, không phải team AI)" },
});

const CAPTURE_ERROR = defineMessages({
  unsupported: { id: "feedback.capture-error.unsupported", defaultMessage: "Trình duyệt này không hỗ trợ chụp hoặc quay màn hình — hãy tải ảnh lên.", description: "Lỗi chụp/quay: trình duyệt không có API (vd điện thoại)" },
  denied: { id: "feedback.capture-error.denied", defaultMessage: "Chưa được cho phép chụp màn hình — hãy tải ảnh lên thay thế.", description: "Lỗi chụp/quay: người dùng từ chối hoặc đóng hộp chọn màn hình" },
  cancelled: { id: "feedback.capture-error.cancelled", defaultMessage: "Đã huỷ chụp/quay màn hình.", description: "Chụp/quay bị huỷ" },
  failed: { id: "feedback.capture-error.failed", defaultMessage: "Không chụp hoặc quay được màn hình — thử lại hoặc tải ảnh lên.", description: "Lỗi chụp/quay khác" },
});

export const CATEGORY_LABELS: Readonly<Record<FeedbackCategory, MessageDescriptor>> = CATEGORY;
export const SEVERITY_LABELS: Readonly<Record<FeedbackSeverity, MessageDescriptor>> = SEVERITY;
export const STATUS_LABELS: Readonly<Record<FeedbackStatus, MessageDescriptor>> = STATUS;
export const ACTOR_LABELS: Readonly<Record<FeedbackActorKind, MessageDescriptor>> = ACTOR;
export const CAPTURE_ERROR_LABELS: Readonly<Record<CaptureErrorCode, MessageDescriptor>> = CAPTURE_ERROR;

/** Câu chung cho các thành phần feedback (kiểm tệp, nút trang). */
export const FEEDBACK_MSG = defineMessages({
  tooManyFiles: { id: "feedback.files.too-many", defaultMessage: "Tối đa {max} tệp mỗi lần gửi.", description: "Chặn trước khi gửi: quá số tệp; {max} = số tệp tối đa" },
  tooLarge: { id: "feedback.files.too-large", defaultMessage: "Tổng dung lượng tệp tối đa {size} mỗi lần gửi.", description: "Chặn trước khi gửi: quá dung lượng; {size} = dung lượng tối đa (vd 50.0 MB)" },
  badType: { id: "feedback.files.bad-type", defaultMessage: "Tệp {name} không thuộc loại được gửi (ảnh PNG/JPEG/GIF/WEBP, video WEBM/MP4, tệp TXT/LOG/JSON).", description: "Chặn trước khi gửi: loại tệp lạ; {name} = tên tệp" },
  myReports: { id: "feedback.my-reports", defaultMessage: "Báo cáo của tôi", description: "Tên trang /feedback + link từ panel báo lỗi" },
});
