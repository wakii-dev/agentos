/**
 * Typed API + nhãn tiếng Việt cho màn "Nhật ký" (`pages/Audit.tsx`) và cho
 * component nhật ký nhúng trong chi tiết ca làm (`components/audit/AuditTimeline.tsx`).
 *
 * Route: `GET /audit` (`services/api/routes_audit_inbox.py:21`) — phân trang
 * offset thật, envelope `{items, page, page_size, total}`; `run_id` là bộ lọc
 * **server-side** nên nó scope cả `total`.
 *
 * KHÔNG dùng `GET /runs/{id}/audit`: đó là **AuditExport JSON** (chuỗi trách nhiệm
 * 3 vai cho một ca làm, quyền `runs.audit_export`), không phải dòng thời gian sự
 * kiện. Tab nhật ký trong chi tiết ca làm dùng `GET /audit?run_id=…`.
 *
 * Cùng quy ước với `lib/guardApi.ts`: route không có prefix `/api` (ingress strip
 * — rules.md §5.6). Mọi page/component gọi qua đây (rules.md §3.7).
 */
import { ApiError, call, qs } from "@/lib/http";
import { intlLocale } from "@/lib/format";
import { CATALOG_EVENT_META, EVENT_FAMILY_LABELS } from "@/lib/auditEventCatalog";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  forbidden: { id: "admin.audit.error.forbidden", defaultMessage: "Bạn chưa được cấp quyền đọc nhật ký (audit.read). Liên hệ quản trị nền tảng.", description: "403 thiếu quyền audit.read" },
  unknownEvent: { id: "admin.audit.event.unknown", defaultMessage: "Sự kiện khác", description: "Nhãn trung tính cho loại sự kiện nhật ký chưa có tên hiển thị (mã máy không hiện cho người dùng)" },
  loadError: { id: "admin.audit.error.load", defaultMessage: "Không tải được nhật ký — vui lòng thử lại.", description: "Lỗi chung tải nhật ký" },
});

/**
 * Một sự kiện nhật ký — khớp bảng `audit_events`
 * (`services/runtime/migrations/base_schema.py:59` + `_steps_core.py:196` thêm
 * `tenant_id`). `payload` do `_row(json_cols=["payload_json"])` sinh ra.
 *
 * ⚠ Bản v2 của màn này còn đọc cột loại nhân viên cũ / `display_name_at_decision`: hai cột
 * đó **không có** trong `audit_events` của v3, nên không khai ở đây (rules §13.1.5
 * — không dùng field chưa xác nhận tồn tại).
 */
export interface AuditEvent {
  id: number | string;
  event_type: string;
  created_at: string;
  actor?: string | null;
  run_id?: string | null;
  payload?: Record<string, unknown> | null;
  tenant_id?: string | null;
}

export interface AuditPage {
  items: AuditEvent[];
  page: number;
  page_size: number;
  total: number;
}

export interface AuditListParams {
  run_id?: string;
  page?: number;
  page_size?: number;
}

/** Giới hạn `page_size` của backend (`Query(20, ge=1, le=200)`). */
export const AUDIT_PAGE_SIZE_MAX = 200;

export type AuditSeverity = "ok" | "warn" | "err";

interface AuditEventMeta {
  label: MessageDescriptor;
  severity: AuditSeverity;
}

/**
 * Nhãn + mức độ cho các loại sự kiện đã biết. Nguồn: `store.audit(event_type=…)`
 * rải trong `services/api` + `services/runtime` (grep `event_type=`), giữ đúng bộ
 * mà màn v2 đã có rồi bổ sung các loại v3 (`inbox.task.*`, `approval.signed`,
 * `approval.signal_failed`). Loại chưa biết vẫn hiện nguyên `event_type` — không
 * nuốt sự kiện lạ.
 */
const EVENT_MSG = defineMessages({
  login: { id: "admin.audit.event.login", defaultMessage: "Đăng nhập", description: "Nhãn loại sự kiện nhật ký `login`" },
  logout: { id: "admin.audit.event.logout", defaultMessage: "Đăng xuất", description: "Nhãn loại sự kiện nhật ký `logout`" },
  rbacCheck: { id: "admin.audit.event.rbac-check", defaultMessage: "Kiểm tra quyền", description: "Nhãn loại sự kiện nhật ký `rbac.check`" },
  rbacDeny: { id: "admin.audit.event.rbac-deny", defaultMessage: "Từ chối quyền", description: "Nhãn loại sự kiện nhật ký `rbac.deny`" },
  runCreated: { id: "admin.audit.event.run-created", defaultMessage: "Tạo ca làm", description: "Nhãn loại sự kiện nhật ký `run.created`" },
  runCompleted: { id: "admin.audit.event.run-completed", defaultMessage: "Ca làm hoàn thành", description: "Nhãn loại sự kiện nhật ký `run.completed`" },
  runFailed: { id: "admin.audit.event.run-failed", defaultMessage: "Ca làm lỗi", description: "Nhãn loại sự kiện nhật ký `run.failed`" },
  runCancelled: { id: "admin.audit.event.run-cancelled", defaultMessage: "Ca làm bị hủy", description: "Nhãn loại sự kiện nhật ký `run.cancelled`" },
  stepStart: { id: "admin.audit.event.step-start", defaultMessage: "Bắt đầu bước", description: "Nhãn loại sự kiện nhật ký `step.start`" },
  stepSuccess: { id: "admin.audit.event.step-success", defaultMessage: "Bước xong", description: "Nhãn loại sự kiện nhật ký `step.success`" },
  stepFailure: { id: "admin.audit.event.step-failure", defaultMessage: "Bước lỗi", description: "Nhãn loại sự kiện nhật ký `step.failure`" },
  uploadCreated: { id: "admin.audit.event.upload-created", defaultMessage: "Tải dữ liệu lên", description: "Nhãn loại sự kiện nhật ký `upload.created`" },
  uploadPreviewed: { id: "admin.audit.event.upload-previewed", defaultMessage: "Xem trước dữ liệu", description: "Nhãn loại sự kiện nhật ký `upload.previewed`" },
  detectionFound: { id: "admin.audit.event.detection-found", defaultMessage: "Phát hiện chênh lệch", description: "Nhãn loại sự kiện nhật ký `detection.found`" },
  artifactGenerated: { id: "admin.audit.event.artifact-generated", defaultMessage: "Sinh báo cáo", description: "Nhãn loại sự kiện nhật ký `artifact.generated`" },
  approvalRequested: { id: "admin.audit.event.approval-requested", defaultMessage: "Xin duyệt", description: "Nhãn loại sự kiện nhật ký `approval.requested`" },
  approvalDecided: { id: "admin.audit.event.approval-decided", defaultMessage: "Đã quyết định duyệt", description: "Nhãn loại sự kiện nhật ký `approval.decided`" },
  approvalSigned: { id: "admin.audit.event.approval-signed", defaultMessage: "Đã ký duyệt (chưa đủ người)", description: "Nhãn loại sự kiện nhật ký `approval.signed`" },
  approvalApproved: { id: "admin.audit.event.approval-approved", defaultMessage: "Duyệt đồng ý", description: "Nhãn loại sự kiện nhật ký `approval.approved`" },
  approvalRejected: { id: "admin.audit.event.approval-rejected", defaultMessage: "Duyệt từ chối", description: "Nhãn loại sự kiện nhật ký `approval.rejected`" },
  approvalCancelled: { id: "admin.audit.event.approval-cancelled", defaultMessage: "Đóng phiếu vì ca làm đã kết thúc", description: "Nhãn loại sự kiện nhật ký `approval.cancelled` (#2111)" },
  approvalSignalFailed: { id: "admin.audit.event.approval-signal-failed", defaultMessage: "Chưa báo được cho quy trình", description: "Nhãn loại sự kiện nhật ký `approval.signal_failed`" },
  sessionCaptured: { id: "admin.audit.event.session-captured", defaultMessage: "Lưu phiên đăng nhập", description: "Nhãn loại sự kiện nhật ký `session.captured`" },
  sessionExpired: { id: "admin.audit.event.session-expired", defaultMessage: "Phiên đăng nhập hết hạn", description: "Nhãn loại sự kiện nhật ký `session.expired`" },
  inboxTaskCreated: { id: "admin.audit.event.inbox-task-created", defaultMessage: "Tạo việc", description: "Nhãn loại sự kiện nhật ký `inbox.task.created`" },
  inboxTaskUpdated: { id: "admin.audit.event.inbox-task-updated", defaultMessage: "Cập nhật việc", description: "Nhãn loại sự kiện nhật ký `inbox.task.updated`" },
  inboxTaskClaimed: { id: "admin.audit.event.inbox-task-claimed", defaultMessage: "Nhận việc", description: "Nhãn loại sự kiện nhật ký `inbox.task.claimed`" },
  inboxTaskCompleted: { id: "admin.audit.event.inbox-task-completed", defaultMessage: "Hoàn thành việc", description: "Nhãn loại sự kiện nhật ký `inbox.task.completed`" },
  inboxTaskCancelled: { id: "admin.audit.event.inbox-task-cancelled", defaultMessage: "Hủy việc", description: "Nhãn loại sự kiện nhật ký `inbox.task.cancelled`" },
  runRunning: { id: "admin.audit.event.run-running", defaultMessage: "Ca làm chạy tiếp", description: "Nhãn loại sự kiện nhật ký `run.running`" },
  runSucceeded: { id: "admin.audit.event.run-succeeded", defaultMessage: "Ca làm hoàn thành", description: "Nhãn loại sự kiện nhật ký `run.succeeded`" },
  runPartiallyFailed: { id: "admin.audit.event.run-partially-failed", defaultMessage: "Ca làm xong một phần", description: "Nhãn loại sự kiện nhật ký `run.partially_failed`" },
  runDegraded: { id: "admin.audit.event.run-degraded", defaultMessage: "Ca làm dừng có lý do", description: "Nhãn loại sự kiện nhật ký `run.degraded`" },
  runAwaitingApproval: { id: "admin.audit.event.run-awaiting-approval", defaultMessage: "Chờ duyệt", description: "Nhãn loại sự kiện nhật ký `run.awaiting_approval`" },
  runAwaitingLogin: { id: "admin.audit.event.run-awaiting-login", defaultMessage: "Chờ đăng nhập / đăng ký PAT", description: "Nhãn loại sự kiện nhật ký `run.awaiting_login`" },
  runLoginResolved: { id: "admin.audit.event.run-login-resolved", defaultMessage: "Đã đăng nhập / đăng ký — chạy tiếp", description: "Nhãn loại sự kiện nhật ký `run.login_resolved`" },
  runHandoff: { id: "admin.audit.event.run-handoff", defaultMessage: "Chuyển việc sang quy trình khác", description: "Nhãn loại sự kiện nhật ký `run.handoff`" },
  approvalAutoRuleSkipped: { id: "admin.audit.event.approval-auto-rule-skipped", defaultMessage: "Không tự duyệt lần này — người đứng tên chưa có PAT", description: "Nhãn loại sự kiện nhật ký `approval.auto_rule.skipped`" },
  runHandoffBumped: { id: "admin.audit.event.run-handoff-bumped", defaultMessage: "Phiếu đang chờ được đưa lên đầu — không tạo phiếu mới", description: "Nhãn loại sự kiện nhật ký `run.handoff.bumped`" },
  runHandoffSuperseded: { id: "admin.audit.event.run-handoff-superseded", defaultMessage: "Phiếu cũ đã huỷ, thay bằng phiếu mới", description: "Nhãn loại sự kiện nhật ký `run.handoff.superseded`" },
  runHandoffReused: { id: "admin.audit.event.run-handoff-reused", defaultMessage: "Việc này đã được chuyển trước đó — không chuyển lại", description: "Nhãn loại sự kiện nhật ký `run.handoff.reused`" },
  runResult: { id: "admin.audit.event.run-result", defaultMessage: "Tổng kết ca làm", description: "Nhãn loại sự kiện nhật ký `run_result`" },
  stepStarted: { id: "admin.audit.event.step-started", defaultMessage: "Bước bắt đầu", description: "Nhãn loại sự kiện nhật ký `step.started`" },
  stepSucceeded: { id: "admin.audit.event.step-succeeded", defaultMessage: "Bước hoàn thành", description: "Nhãn loại sự kiện nhật ký `step.succeeded`" },
  stepFailed: { id: "admin.audit.event.step-failed", defaultMessage: "Bước chưa làm được", description: "Nhãn loại sự kiện nhật ký `step.failed`" },
  toolCallSucceeded: { id: "admin.audit.event.tool-call-succeeded", defaultMessage: "Gọi hệ thống thành công", description: "Nhãn loại sự kiện nhật ký `tool.call.succeeded`" },
  toolCallFailed: { id: "admin.audit.event.tool-call-failed", defaultMessage: "Gọi hệ thống không thành công", description: "Nhãn loại sự kiện nhật ký `tool.call.failed`" },
  approvalCreated: { id: "admin.audit.event.approval-created", defaultMessage: "Tạo phiếu duyệt", description: "Nhãn loại sự kiện nhật ký `approval.created`" },
  artifactCreated: { id: "admin.audit.event.artifact-created", defaultMessage: "Tạo file kết quả", description: "Nhãn loại sự kiện nhật ký `artifact.created`" },
  artifactDownloaded: { id: "admin.audit.event.artifact-downloaded", defaultMessage: "Tải file kết quả", description: "Nhãn loại sự kiện nhật ký `artifact.downloaded`" },
  reconProjectionReady: { id: "admin.audit.event.reconciliation-projection-ready", defaultMessage: "Đã lưu kết quả đối soát", description: "Nhãn loại sự kiện nhật ký `reconciliation_projection.ready`" },
  reconProjectionDegraded: { id: "admin.audit.event.reconciliation-projection-degraded", defaultMessage: "Lưu kết quả đối soát chưa đủ", description: "Nhãn loại sự kiện nhật ký `reconciliation_projection.degraded`" },
  runLoginWaitClosed: { id: "admin.audit.event.run-login-wait-closed", defaultMessage: "Đã đóng việc chờ đăng nhập", description: "Nhãn loại sự kiện nhật ký `run.login_wait_closed`" },
  approvalAmended: { id: "admin.audit.event.approval-amended", defaultMessage: "Sửa dữ liệu khi duyệt", description: "Nhãn loại sự kiện nhật ký `approval.amended`" },
  approvalAutoApproved: { id: "admin.audit.event.approval-auto-approved", defaultMessage: "Tự duyệt (dưới ngưỡng)", description: "Nhãn loại sự kiện nhật ký `approval.auto_approved_below_threshold`" },
});

const EVENT_META: Record<string, AuditEventMeta> = {
  // Danh mục các loại sự kiện ngoài vòng đời ca làm (quản trị, thiết bị, kỹ năng…) — `lib/auditEventCatalog.ts`.
  ...CATALOG_EVENT_META,
  login: { label: EVENT_MSG.login, severity: "ok" },
  logout: { label: EVENT_MSG.logout, severity: "ok" },
  "rbac.check": { label: EVENT_MSG.rbacCheck, severity: "ok" },
  "rbac.deny": { label: EVENT_MSG.rbacDeny, severity: "err" },
  "run.created": { label: EVENT_MSG.runCreated, severity: "ok" },
  "run.completed": { label: EVENT_MSG.runCompleted, severity: "ok" },
  "run.failed": { label: EVENT_MSG.runFailed, severity: "err" },
  "run.cancelled": { label: EVENT_MSG.runCancelled, severity: "warn" },
  "step.start": { label: EVENT_MSG.stepStart, severity: "ok" },
  "step.success": { label: EVENT_MSG.stepSuccess, severity: "ok" },
  "step.failure": { label: EVENT_MSG.stepFailure, severity: "err" },
  "upload.created": { label: EVENT_MSG.uploadCreated, severity: "ok" },
  "upload.previewed": { label: EVENT_MSG.uploadPreviewed, severity: "ok" },
  "detection.found": { label: EVENT_MSG.detectionFound, severity: "warn" },
  "artifact.generated": { label: EVENT_MSG.artifactGenerated, severity: "ok" },
  "approval.requested": { label: EVENT_MSG.approvalRequested, severity: "ok" },
  "approval.decided": { label: EVENT_MSG.approvalDecided, severity: "ok" },
  "approval.signed": { label: EVENT_MSG.approvalSigned, severity: "warn" },
  "approval.approved": { label: EVENT_MSG.approvalApproved, severity: "ok" },
  "approval.rejected": { label: EVENT_MSG.approvalRejected, severity: "err" },
  "approval.cancelled": { label: EVENT_MSG.approvalCancelled, severity: "warn" },
  "approval.signal_failed": { label: EVENT_MSG.approvalSignalFailed, severity: "err" },
  "session.captured": { label: EVENT_MSG.sessionCaptured, severity: "ok" },
  "session.expired": { label: EVENT_MSG.sessionExpired, severity: "warn" },
  "inbox.task.created": { label: EVENT_MSG.inboxTaskCreated, severity: "ok" },
  "inbox.task.updated": { label: EVENT_MSG.inboxTaskUpdated, severity: "ok" },
  "inbox.task.claimed": { label: EVENT_MSG.inboxTaskClaimed, severity: "ok" },
  "inbox.task.completed": { label: EVENT_MSG.inboxTaskCompleted, severity: "ok" },
  "inbox.task.cancelled": { label: EVENT_MSG.inboxTaskCancelled, severity: "warn" },
  // Vòng đời ca làm v3 (`store.audit` ở `services/runtime` — workflow/activities/
  // session_resume): nhật ký của một ca làm gần như chỉ gồm các loại này, nên thiếu nhãn
  // là cả dòng thời gian hiện chuỗi máy (spec mcp-aegis-jira-confluence R-13).
  "run.running": { label: EVENT_MSG.runRunning, severity: "ok" },
  "run.succeeded": { label: EVENT_MSG.runSucceeded, severity: "ok" },
  "run.partially_failed": { label: EVENT_MSG.runPartiallyFailed, severity: "warn" },
  "run.degraded": { label: EVENT_MSG.runDegraded, severity: "warn" },
  "run.awaiting_approval": { label: EVENT_MSG.runAwaitingApproval, severity: "warn" },
  "run.awaiting_login": { label: EVENT_MSG.runAwaitingLogin, severity: "warn" },
  "run.login_resolved": { label: EVENT_MSG.runLoginResolved, severity: "ok" },
  "run.handoff": { label: EVENT_MSG.runHandoff, severity: "ok" },
  "approval.auto_rule.skipped": { label: EVENT_MSG.approvalAutoRuleSkipped, severity: "warn" },
  "run.handoff.bumped": { label: EVENT_MSG.runHandoffBumped, severity: "ok" },
  "run.handoff.superseded": { label: EVENT_MSG.runHandoffSuperseded, severity: "ok" },
  "run.handoff.reused": { label: EVENT_MSG.runHandoffReused, severity: "ok" },
  run_result: { label: EVENT_MSG.runResult, severity: "ok" },
  "step.started": { label: EVENT_MSG.stepStarted, severity: "ok" },
  "step.succeeded": { label: EVENT_MSG.stepSucceeded, severity: "ok" },
  "step.failed": { label: EVENT_MSG.stepFailed, severity: "err" },
  "tool.call.succeeded": { label: EVENT_MSG.toolCallSucceeded, severity: "ok" },
  "tool.call.failed": { label: EVENT_MSG.toolCallFailed, severity: "err" },
  "approval.created": { label: EVENT_MSG.approvalCreated, severity: "ok" },
  "artifact.created": { label: EVENT_MSG.artifactCreated, severity: "ok" },
  "artifact.downloaded": { label: EVENT_MSG.artifactDownloaded, severity: "ok" },
  "reconciliation_projection.ready": { label: EVENT_MSG.reconProjectionReady, severity: "ok" },
  "reconciliation_projection.degraded": { label: EVENT_MSG.reconProjectionDegraded, severity: "warn" },
  "run.login_wait_closed": { label: EVENT_MSG.runLoginWaitClosed, severity: "ok" },
  "approval.amended": { label: EVENT_MSG.approvalAmended, severity: "ok" },
  "approval.auto_approved_below_threshold": { label: EVENT_MSG.approvalAutoApproved, severity: "ok" },
};

/** Mọi loại sự kiện đã biết (thứ tự khai báo). */
export const KNOWN_EVENT_TYPES: string[] = Object.keys(EVENT_META);

/**
 * Nhãn NHÓM của một loại sự kiện chưa có nhãn riêng, theo tiền tố (`ai.narrative.` trước, rồi đoạn đầu của mã).
 * Không có nhóm nào khớp ⇒ `undefined`.
 */
function familyDescriptor(eventType: string): MessageDescriptor | undefined {
  const own = (k: string) => (Object.prototype.hasOwnProperty.call(EVENT_FAMILY_LABELS, k) ? EVENT_FAMILY_LABELS[k] : undefined);
  const two = eventType.split(".").slice(0, 2).join(".");
  return own(two) ?? own(eventType.split(".")[0] ?? "");
}

/** Loại sự kiện chưa có nhãn riêng — báo MỘT lần (FE↔BE lệch: backend thêm loại mới), giống `enumLabel`. */
const reportedUnlabeled = new Set<string>();
const MAX_REPORTED = 200;

/** Loại này có NHÃN RIÊNG (không phải nhãn nhóm / câu trung tính)? — hợp đồng `auditEventCatalog.test.ts`. */
export function hasOwnEventLabel(eventType: string): boolean {
  return Object.prototype.hasOwnProperty.call(EVENT_META, eventType);
}

/** Các loại sự kiện đã gặp mà chưa có nhãn riêng (cho test / chẩn đoán). */
export function unlabeledAuditEventTypes(): string[] {
  return [...reportedUnlabeled];
}

function reportUnlabeled(eventType: string): void {
  if (reportedUnlabeled.has(eventType) || reportedUnlabeled.size >= MAX_REPORTED) return;
  reportedUnlabeled.add(eventType);
  console.warn(`[audit] event type "${eventType.slice(0, 80)}" has no label — showing its group label`);
}

/**
 * Nhãn cho bộ lọc "Loại sự kiện": MỖI NHÃN MỘT LẦN, sắp theo ngôn ngữ đang dùng (tính lúc gọi). Nhiều
 * loại sự kiện cùng nghĩa (`run.completed` ⇄ `run.succeeded`, `step.start` ⇄ `step.started`) dùng chung
 * nhãn ⇒ gộp thành một lựa chọn, và bộ lọc so theo NHÃN (`auditEventLabel`) nên vẫn lấy đủ cả hai loại.
 * Kèm nhãn các NHÓM (loại chưa có nhãn riêng hiện nhãn nhóm) để lọc được chúng.
 */
export function sortedEventLabels(): string[] {
  const locale = intlLocale();
  const labels = [...KNOWN_EVENT_TYPES.map(auditEventLabel), ...Object.values(EVENT_FAMILY_LABELS).map((d) => t(d))];
  return [...new Set(labels)].sort((a, b) => a.localeCompare(b, locale));
}

/**
 * Nhãn một loại sự kiện: nhãn riêng ⇒ nhãn nhóm theo tiền tố (kèm cảnh báo console một lần) ⇒ câu trung tính
 * (không in khoá máy). Khoá thật vẫn nằm ở `event_type` của bản ghi (CSV, ô tìm chữ, tooltip).
 */
export function auditEventLabel(eventType: string): string {
  const meta = EVENT_META[eventType];
  if (meta) return t(meta.label);
  reportUnlabeled(eventType);
  const family = familyDescriptor(eventType);
  return family ? t(family) : t(MSG.unknownEvent);
}

export function auditEventSeverity(eventType: string): AuditSeverity {
  return EVENT_META[eventType]?.severity ?? "ok";
}

/** Class token cho dấu mốc trên dòng thời gian (semantic token — rules §3.7). */
export const SEVERITY_DOT: Record<AuditSeverity, string> = {
  ok: "bg-status-ok",
  warn: "bg-status-warn",
  err: "bg-status-err",
};

export const SEVERITY_TEXT: Record<AuditSeverity, string> = {
  ok: "text-status-ok",
  warn: "text-status-warn",
  err: "text-status-err",
};

/** Thông điệp khi không đọc được nhật ký (theo ngôn ngữ đang dùng). */
export function auditErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 403) {
    return t(MSG.forbidden);
  }
  return t(MSG.loadError);
}

export const auditApi = {
  /** `GET /audit?run_id=&page=&page_size=` — envelope `{items, page, page_size, total}`. */
  list(params: AuditListParams = {}): Promise<AuditPage> {
    return call(`/audit${qs({ ...params })}`);
  },
};
