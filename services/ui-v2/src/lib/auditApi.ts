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
import { readableRunMessage } from "@/lib/labels";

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
  label: string;
  severity: AuditSeverity;
}

/**
 * Nhãn + mức độ cho các loại sự kiện đã biết. Nguồn: `store.audit(event_type=…)`
 * rải trong `services/api` + `services/runtime` (grep `event_type=`), giữ đúng bộ
 * mà màn v2 đã có rồi bổ sung các loại v3 (`inbox.task.*`, `approval.signed`,
 * `approval.signal_failed`). Loại chưa biết vẫn hiện nguyên `event_type` — không
 * nuốt sự kiện lạ.
 */
const EVENT_META: Record<string, AuditEventMeta> = {
  login: { label: "Đăng nhập", severity: "ok" },
  logout: { label: "Đăng xuất", severity: "ok" },
  "rbac.check": { label: "Kiểm tra quyền", severity: "ok" },
  "rbac.deny": { label: "Từ chối quyền", severity: "err" },
  "run.created": { label: "Tạo ca làm", severity: "ok" },
  "run.completed": { label: "Ca làm hoàn thành", severity: "ok" },
  "run.failed": { label: "Ca làm lỗi", severity: "err" },
  "run.cancelled": { label: "Ca làm bị hủy", severity: "warn" },
  "step.start": { label: "Bắt đầu bước", severity: "ok" },
  "step.success": { label: "Bước xong", severity: "ok" },
  "step.failure": { label: "Bước lỗi", severity: "err" },
  "upload.created": { label: "Tải dữ liệu lên", severity: "ok" },
  "upload.previewed": { label: "Xem trước dữ liệu", severity: "ok" },
  "detection.found": { label: "Phát hiện chênh lệch", severity: "warn" },
  "artifact.generated": { label: "Sinh báo cáo", severity: "ok" },
  "approval.requested": { label: "Xin duyệt", severity: "ok" },
  "approval.decided": { label: "Đã quyết định duyệt", severity: "ok" },
  "approval.signed": { label: "Đã ký duyệt (chưa đủ người)", severity: "warn" },
  "approval.approved": { label: "Duyệt đồng ý", severity: "ok" },
  "approval.rejected": { label: "Duyệt từ chối", severity: "err" },
  "approval.signal_failed": { label: "Chưa báo được cho quy trình", severity: "err" },
  "session.captured": { label: "Lưu phiên đăng nhập", severity: "ok" },
  "session.expired": { label: "Phiên đăng nhập hết hạn", severity: "warn" },
  "inbox.task.created": { label: "Tạo việc", severity: "ok" },
  "inbox.task.updated": { label: "Cập nhật việc", severity: "ok" },
  "inbox.task.claimed": { label: "Nhận việc", severity: "ok" },
  "inbox.task.completed": { label: "Hoàn thành việc", severity: "ok" },
  "inbox.task.cancelled": { label: "Hủy việc", severity: "warn" },
  // Vòng đời ca làm v3 (`store.audit` ở `services/runtime` — workflow/activities/
  // session_resume): nhật ký của một ca làm gần như chỉ gồm các loại này, nên thiếu nhãn
  // là cả dòng thời gian hiện chuỗi máy (spec mcp-aegis-jira-confluence R-13).
  "run.running": { label: "Ca làm chạy tiếp", severity: "ok" },
  "run.succeeded": { label: "Ca làm hoàn thành", severity: "ok" },
  "run.partially_failed": { label: "Ca làm xong một phần", severity: "warn" },
  "run.degraded": { label: "Ca làm dừng có lý do", severity: "warn" },
  "run.awaiting_approval": { label: "Chờ duyệt", severity: "warn" },
  "run.awaiting_login": { label: "Chờ đăng nhập / đăng ký PAT", severity: "warn" },
  "run.login_resolved": { label: "Đã đăng nhập / đăng ký — chạy tiếp", severity: "ok" },
  "run.handoff": { label: "Chuyển việc sang quy trình khác", severity: "ok" },
  run_result: { label: "Tổng kết ca làm", severity: "ok" },
  "step.started": { label: "Bước bắt đầu", severity: "ok" },
  "step.succeeded": { label: "Bước hoàn thành", severity: "ok" },
  "step.failed": { label: "Bước chưa làm được", severity: "err" },
  "tool.call.succeeded": { label: "Gọi hệ thống thành công", severity: "ok" },
  "tool.call.failed": { label: "Gọi hệ thống không thành công", severity: "err" },
  "approval.created": { label: "Tạo phiếu duyệt", severity: "ok" },
  "artifact.created": { label: "Tạo file kết quả", severity: "ok" },
  "artifact.downloaded": { label: "Tải file kết quả", severity: "ok" },
};

/** Danh sách loại sự kiện cho bộ lọc (sắp theo nhãn tiếng Việt). */
export const KNOWN_EVENT_TYPES: string[] = Object.keys(EVENT_META).sort((a, b) =>
  EVENT_META[a]!.label.localeCompare(EVENT_META[b]!.label, "vi"),
);

export function auditEventLabel(eventType: string): string {
  return EVENT_META[eventType]?.label ?? eventType;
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

/**
 * Khoá payload chỉ phục vụ truy vết / trạng thái nội bộ, không hiện cho người đọc.
 * `narrative_status` (của `run_result`) là trạng thái kiểm câu kể — thẻ "Tóm tắt kết quả"
 * đã thể hiện hệ quả của nó.
 */
const PAYLOAD_NOISE_KEYS = new Set(["__type", "request_id", "client_ip", "user_agent", "trace_id", "narrative_status"]);

/** Tóm payload thành một dòng `k=v` ngắn (bỏ khoá truy vết, tối đa `max` cặp). */
export function summarizePayload(payload: Record<string, unknown> | null | undefined, max = 4): string {
  if (!payload) return "";
  return Object.entries(payload)
    .filter(([k]) => !PAYLOAD_NOISE_KEYS.has(k))
    .slice(0, max)
    .map(([k, v]) => `${k}=${v !== null && typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

/**
 * Câu cho người đọc của một sự kiện có `error` là chữ (bước chưa làm được, ca làm chờ đăng
 * ký PAT / dừng có lý do …): đó là câu backend soạn cho người dùng, nên hiện nguyên văn
 * (bỏ tiền tố máy — `readableRunMessage`) thay vì dòng `error=[?:fetch] …`. Không có
 * ⇒ `""` và nơi gọi lùi về `summarizePayload`.
 */
export function payloadSentence(payload: Record<string, unknown> | null | undefined): string {
  const error = payload?.error;
  return typeof error === "string" ? readableRunMessage(error) : "";
}

/** Thông điệp tiếng Việt khi không đọc được nhật ký. */
export function auditErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 403) {
    return "Bạn chưa được cấp quyền đọc nhật ký (audit.read). Liên hệ quản trị nền tảng.";
  }
  return "Không tải được nhật ký — vui lòng thử lại.";
}

export const auditApi = {
  /** `GET /audit?run_id=&page=&page_size=` — envelope `{items, page, page_size, total}`. */
  list(params: AuditListParams = {}): Promise<AuditPage> {
    return call(`/audit${qs({ ...params })}`);
  },
};
