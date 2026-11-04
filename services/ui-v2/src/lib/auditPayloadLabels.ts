/** Chữ hiển thị cho `lib/auditPayload.ts` (tách riêng để file logic giữ gọn). Khoá lạ → `enumLabel` làm đẹp mã. */
import { defineMessages } from "@/lib/i18n";

export const PAYLOAD_MSG = defineMessages({
  yes: { id: "admin.audit.payload.yes", defaultMessage: "Có", description: "Giá trị true trong chi tiết sự kiện nhật ký" },
  no: { id: "admin.audit.payload.no", defaultMessage: "Không", description: "Giá trị false trong chi tiết sự kiện nhật ký" },
  errorCode: { id: "admin.audit.payload.error-code", defaultMessage: "Mã lỗi", description: "Nhãn mã tham chiếu (tên lớp lỗi) trong phần kỹ thuật của sự kiện nhật ký" },
  errPermission: { id: "admin.audit.payload.err.permission", defaultMessage: "Không đủ quyền để thực hiện. Mở “Chi tiết kỹ thuật” để xem nội dung gốc.", description: "Câu trung tính thay thông điệp lỗi quyền thô" },
  errTimeout: { id: "admin.audit.payload.err.timeout", defaultMessage: "Hết thời gian chờ. Mở “Chi tiết kỹ thuật” để xem nội dung gốc.", description: "Câu trung tính thay thông điệp lỗi hết giờ thô" },
  errConnection: { id: "admin.audit.payload.err.connection", defaultMessage: "Không kết nối được tới hệ thống đích. Mở “Chi tiết kỹ thuật” để xem nội dung gốc.", description: "Câu trung tính thay thông điệp lỗi kết nối thô" },
  errGeneric: { id: "admin.audit.payload.err.generic", defaultMessage: "Hệ thống gặp lỗi khi xử lý. Mở “Chi tiết kỹ thuật” để xem nội dung gốc.", description: "Câu trung tính thay thông điệp lỗi Python thô" },
});

const KEY = defineMessages({
  seen: { id: "admin.audit.payload.key.seen", defaultMessage: "Đã thấy", description: "Nhãn khoá payload `seen` (số mục quét được)" },
  tool: { id: "admin.audit.payload.key.tool", defaultMessage: "Công cụ", description: "Nhãn khoá payload `tool`" },
  server: { id: "admin.audit.payload.key.server", defaultMessage: "Máy chủ", description: "Nhãn khoá payload `server`" },
  actingAs: { id: "admin.audit.payload.key.acting-as", defaultMessage: "Thực hiện bằng tài khoản", description: "Nhãn khoá payload `acting_as` (tài khoản/credential đã thực hiện lệnh gọi)" },
  approvedBy: { id: "admin.audit.payload.key.approved-by", defaultMessage: "Người duyệt", description: "Nhãn khoá payload `approved_by` (người bấm duyệt phiếu gác bước này)" },
  requester: { id: "admin.audit.payload.key.requester", defaultMessage: "Người yêu cầu", description: "Nhãn khoá payload `requester` (người chạy lượt)" },
  detail: { id: "admin.audit.payload.key.detail", defaultMessage: "Chi tiết", description: "Nhãn khoá payload `detail`" },
  status: { id: "admin.audit.payload.key.status", defaultMessage: "Trạng thái", description: "Nhãn khoá payload `status`" },
  stepType: { id: "admin.audit.payload.key.step-type", defaultMessage: "Loại bước", description: "Nhãn khoá payload `step_type`" },
  role: { id: "admin.audit.payload.key.role", defaultMessage: "Vai trò", description: "Nhãn khoá payload `role`" },
  amount: { id: "admin.audit.payload.key.amount", defaultMessage: "Số tiền", description: "Nhãn khoá payload `amount`" },
  escalated: { id: "admin.audit.payload.key.escalated", defaultMessage: "Đã chuyển cấp", description: "Nhãn khoá payload `escalated`" },
  readyCount: { id: "admin.audit.payload.key.ready-count", defaultMessage: "Số sẵn sàng", description: "Nhãn khoá payload `ready_count`" },
  failedCount: { id: "admin.audit.payload.key.failed-count", defaultMessage: "Số lỗi", description: "Nhãn khoá payload `failed_count`" },
  approvals: { id: "admin.audit.payload.key.approvals", defaultMessage: "Đã ký", description: "Nhãn khoá payload `approvals`" },
  required: { id: "admin.audit.payload.key.required", defaultMessage: "Cần", description: "Nhãn khoá payload `required`" },
  requiredApprovers: { id: "admin.audit.payload.key.required-approvers", defaultMessage: "Số người duyệt cần có", description: "Nhãn khoá payload `required_approvers` (số người duyệt tối thiểu của phiếu duyệt)" },
  title: { id: "admin.audit.payload.key.title", defaultMessage: "Tiêu đề", description: "Nhãn khoá payload `title`" },
  reason: { id: "admin.audit.payload.key.reason", defaultMessage: "Lý do", description: "Nhãn khoá payload `reason`" },
  comment: { id: "admin.audit.payload.key.comment", defaultMessage: "Ghi chú", description: "Nhãn khoá payload `comment`" },
  error: { id: "admin.audit.payload.key.error", defaultMessage: "Lỗi", description: "Nhãn khoá payload `error`" },
  decision: { id: "admin.audit.payload.key.decision", defaultMessage: "Quyết định", description: "Nhãn khoá payload `decision`" },
  count: { id: "admin.audit.payload.key.count", defaultMessage: "Số lượng", description: "Nhãn khoá payload `count`" },
  total: { id: "admin.audit.payload.key.total", defaultMessage: "Tổng", description: "Nhãn khoá payload `total`" },
  name: { id: "admin.audit.payload.key.name", defaultMessage: "Tên", description: "Nhãn khoá payload `name`" },
  file: { id: "admin.audit.payload.key.file", defaultMessage: "Tệp", description: "Nhãn khoá payload `filename`/`file`" },
  tenant: { id: "admin.audit.payload.key.tenant", defaultMessage: "Pháp nhân", description: "Nhãn khoá payload `tenant`" },
  from: { id: "admin.audit.payload.key.from", defaultMessage: "Từ", description: "Nhãn khoá payload `from` (trạng thái trước khi đổi)" },
  to: { id: "admin.audit.payload.key.to", defaultMessage: "Sang", description: "Nhãn khoá payload `to` (trạng thái sau khi đổi)" },
  faqRemoved: { id: "admin.audit.payload.key.faq-removed", defaultMessage: "FAQ đã gỡ", description: "Nhãn khoá payload `faq_removed` (số FAQ bị gỡ theo văn bản)" },
  rowVersion: { id: "admin.audit.payload.key.row-version", defaultMessage: "Phiên bản bản ghi", description: "Nhãn khoá payload `row_version`" },
  displayCode: { id: "admin.audit.payload.key.display-code", defaultMessage: "Mã văn bản", description: "Nhãn khoá payload `display_code`" },
  replaces: { id: "admin.audit.payload.key.replaces", defaultMessage: "Thay cho văn bản", description: "Nhãn khoá payload `replaces` (id văn bản bị thay)" },
  fileRevision: { id: "admin.audit.payload.key.file-revision", defaultMessage: "Lần tải tệp", description: "Nhãn khoá payload `file_revision`" },
  chars: { id: "admin.audit.payload.key.chars", defaultMessage: "Số ký tự", description: "Nhãn khoá payload `chars`" },
  effectiveFrom: { id: "admin.audit.payload.key.effective-from", defaultMessage: "Có hiệu lực từ", description: "Nhãn khoá payload `effective_from`" },
  effectiveTo: { id: "admin.audit.payload.key.effective-to", defaultMessage: "Hết hiệu lực vào", description: "Nhãn khoá payload `effective_to`" },
});

/** Khoá payload → nhãn. Khoá không có trong bảng được `enumLabel` làm đẹp (không ném). */
export const KEY_LABELS = {
  seen: KEY.seen, tool: KEY.tool, server: KEY.server, acting_as: KEY.actingAs, approved_by: KEY.approvedBy,
  requester: KEY.requester, detail: KEY.detail,
  status: KEY.status, step_type: KEY.stepType, role: KEY.role, amount: KEY.amount,
  escalated: KEY.escalated, ready_count: KEY.readyCount, failed_count: KEY.failedCount,
  approvals: KEY.approvals, required: KEY.required, required_approvers: KEY.requiredApprovers, title: KEY.title, reason: KEY.reason,
  comment: KEY.comment, error: KEY.error, decision: KEY.decision, count: KEY.count, total: KEY.total,
  name: KEY.name, filename: KEY.file, file: KEY.file, tenant: KEY.tenant,
  from: KEY.from, to: KEY.to, faq_removed: KEY.faqRemoved, row_version: KEY.rowVersion, display_code: KEY.displayCode,
  replaces: KEY.replaces, file_revision: KEY.fileRevision, chars: KEY.chars, effective_from: KEY.effectiveFrom,
  effective_to: KEY.effectiveTo,
};

const STATUS = defineMessages({
  ready: { id: "admin.audit.payload.status.ready", defaultMessage: "Sẵn sàng", description: "Giá trị trạng thái `ready`" },
  failed: { id: "admin.audit.payload.status.failed", defaultMessage: "Lỗi", description: "Giá trị trạng thái `failed`" },
  degraded: { id: "admin.audit.payload.status.degraded", defaultMessage: "Chưa đủ", description: "Giá trị trạng thái `degraded`" },
  ok: { id: "admin.audit.payload.status.ok", defaultMessage: "Thành công", description: "Giá trị trạng thái `ok`/`succeeded`" },
  pending: { id: "admin.audit.payload.status.pending", defaultMessage: "Đang chờ", description: "Giá trị trạng thái `pending`" },
  running: { id: "admin.audit.payload.status.running", defaultMessage: "Đang chạy", description: "Giá trị trạng thái `running`" },
  skipped: { id: "admin.audit.payload.status.skipped", defaultMessage: "Bỏ qua", description: "Giá trị trạng thái `skipped`" },
});

export const STATUS_LABELS = {
  ready: STATUS.ready, failed: STATUS.failed, degraded: STATUS.degraded, ok: STATUS.ok,
  succeeded: STATUS.ok, success: STATUS.ok, pending: STATUS.pending, running: STATUS.running,
  skipped: STATUS.skipped,
};

const STEP = defineMessages({
  approval: { id: "admin.audit.payload.step.approval", defaultMessage: "Duyệt", description: "Loại bước `approval`" },
  aiGenerated: { id: "admin.audit.payload.step.ai-generated", defaultMessage: "Nhân viên số làm", description: "Loại bước `ai_generated`" },
  governanceGate: { id: "admin.audit.payload.step.governance-gate", defaultMessage: "Cổng quản trị", description: "Loại bước `governance_gate`" },
  handoff: { id: "admin.audit.payload.step.handoff", defaultMessage: "Chuyển việc", description: "Loại bước `handoff`" },
  noop: { id: "admin.audit.payload.step.noop", defaultMessage: "Không làm gì", description: "Loại bước `noop`" },
});

export const STEP_TYPE_LABELS = {
  approval: STEP.approval, ai_generated: STEP.aiGenerated, governance_gate: STEP.governanceGate,
  handoff: STEP.handoff, noop: STEP.noop,
};
