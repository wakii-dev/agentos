/**
 * Kiểu cho kênh "Báo lỗi & góp ý" (spec platform-feedback, GitLab #1809) — bản sao tay của
 * `components.schemas.Feedback*` trong `contracts/openapi/agentos-core.yaml` (ui-v2 không import
 * client sinh ra). `feedbackApi.test.ts` so từng vốn từ + tên trường với
 * `contracts/generated/ts/openapi.ts`: đổi hợp đồng mà quên file này ⇒ đỏ.
 * snake_case giữ nguyên như các `*Types.ts` khác.
 */

export const FEEDBACK_CATEGORIES = ["bug", "how_to", "suggestion"] as const;
export type FeedbackCategory = (typeof FEEDBACK_CATEGORIES)[number];

export const FEEDBACK_SEVERITIES = ["blocker", "major", "minor"] as const;
export type FeedbackSeverity = (typeof FEEDBACK_SEVERITIES)[number];

export const FEEDBACK_STATUSES = [
  "received", "triaging", "need_info", "in_progress", "resolved", "not_a_bug", "duplicate", "closed",
] as const;
export type FeedbackStatus = (typeof FEEDBACK_STATUSES)[number];

export const FEEDBACK_ACTOR_KINDS = ["reporter", "team", "system", "lead"] as const;
export type FeedbackActorKind = (typeof FEEDBACK_ACTOR_KINDS)[number];

export const FEEDBACK_EVENT_KINDS = ["created", "status_changed", "reply"] as const;
export type FeedbackEventKind = (typeof FEEDBACK_EVENT_KINDS)[number];

export const FEEDBACK_ATTACHMENT_KINDS = ["screenshot", "recording", "file"] as const;
export type FeedbackAttachmentKind = (typeof FEEDBACK_ATTACHMENT_KINDS)[number];

/** Một báo cáo (mọi khoá luôn có mặt). `description`/`context` đã được server che. */
export interface Feedback {
  feedback_id: string;
  code: string;
  tenant_id: string;
  reporter_sub: string;
  category: FeedbackCategory;
  severity: FeedbackSeverity;
  status: FeedbackStatus;
  description: string;
  context: Record<string, unknown>;
  ai_category: string | null;
  ai_summary: string | null;
  jira_key: string | null;
  created_at: string;
  updated_at: string;
}

/**
 * Mục danh sách (`/feedback/mine`, `/feedback/triage`): `Feedback` bỏ `context` (≤64 KiB/dòng — danh sách
 * không hiển thị; chi tiết/gửi vẫn trả `Feedback` đủ). Review finding 9.
 */
export type FeedbackSummary = Omit<Feedback, "context">;

export interface FeedbackPage {
  items: FeedbackSummary[];
  next_cursor: string | null;
  has_more: boolean;
}

/** Một mục dòng thời gian (không lộ ai trong team đã làm — chỉ `actor_kind`). */
export interface FeedbackEvent {
  event_id: string;
  feedback_id: string;
  actor_kind: FeedbackActorKind;
  kind: FeedbackEventKind;
  from_status: FeedbackStatus | null;
  to_status: FeedbackStatus | null;
  body: string | null;
  created_at: string;
}

/** Tệp đã lưu; `event_id` = sự kiện mà tệp đi kèm (`created` hoặc `reply`). */
export interface FeedbackAttachment {
  attachment_id: string;
  feedback_id: string;
  event_id: string | null;
  kind: FeedbackAttachmentKind;
  file_name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
}

/** Chi tiết LỒNG (không phẳng): báo cáo + dòng thời gian cũ→mới + tệp còn hiệu lực. */
export interface FeedbackDetail {
  feedback: Feedback;
  events: FeedbackEvent[];
  attachments: FeedbackAttachment[];
  /** Số tệp đã hết hạn lưu và bị xoá (R-16) — không còn trong `attachments`. */
  expired_attachments: number;
}

export interface FeedbackLimits {
  max_files: number;
  max_total_bytes: number;
  max_description: number;
  /** Độ dài tối đa nội dung trả lời (ký tự). */
  max_reply: number;
  max_recording_seconds: number;
  /** MIME + đuôi (".log"), dùng thẳng cho `<input accept>`. */
  allowed_types: string[];
  /** Số ngày giữ tệp đính kèm kể từ khi gửi (R-16). */
  attachment_retention_days: number;
  /** Số ngày giữ tệp sau khi báo cáo đóng (R-16). */
  closed_retention_days: number;
}

export interface FeedbackSettings {
  enabled: true;
  limits: FeedbackLimits;
  /** Bảng chuyển trạng thái của server (R-28): trạng thái → các trạng thái được chuyển tới. */
  transitions: Partial<Record<FeedbackStatus, FeedbackStatus[]>>;
}

/** Body `PATCH /feedback/{id}` (team AI, R-28) — chỉ khoá gửi lên được áp; `null` xoá `jira_key`. */
export interface FeedbackTriagePatch {
  status?: FeedbackStatus;
  reply?: string;
  jira_key?: string | null;
}

/** Trường của form `POST /feedback` (multipart). */
export interface FeedbackCreateInput {
  category: FeedbackCategory;
  severity: FeedbackSeverity;
  description: string;
  /** Đối tượng ngữ cảnh — gửi dạng chuỗi JSON. */
  context?: unknown;
  files?: File[];
}

/** Lọc danh sách (`/feedback/domain`, `/feedback/export`) — cùng một luật lọc với hàng đợi triage (AD-40). */
export interface FeedbackListFilters {
  status?: FeedbackStatus;
  category?: FeedbackCategory;
}

/** Định dạng tệp xuất `GET /feedback/export?format=` (giá trị khác ⇒ 422 `FEEDBACK_INVALID`). */
export const FEEDBACK_EXPORT_FORMATS = ["xlsx", "csv"] as const;
export type FeedbackExportFormat = (typeof FEEDBACK_EXPORT_FORMATS)[number];

/** Query của `GET /feedback/export` (1d, R-22): lọc như hàng đợi triage + `tenant_id`. */
export interface FeedbackExportParams extends FeedbackListFilters {
  format?: FeedbackExportFormat;
  tenant_id?: string;
}
