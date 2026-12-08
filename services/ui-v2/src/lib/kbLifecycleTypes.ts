/**
 * Hợp đồng FE↔BE của **vòng đời Văn bản & FAQ** (spec kb-doc-faq-lifecycle): thao tác
 * vòng đời văn bản (UC3/5/6/8/11), cảnh báo (R-15, BR-06), chỉ số chất lượng M1–M9
 * (R-19) và cấu hình vòng đời (D-5, D-7, D-15).
 *
 * Tên field giữ ĐÚNG snake_case như backend trả (rules.md §8.5). Nguồn sự thật:
 * `contracts/openapi/agentos-core.yaml` (schema `KbDocument*`, `KbWarning*`,
 * `KbQuality*`, `KbMyPermissions`, `KbCancelReason*`, `KbLifecycleSetting*`);
 * route `services/api/routes_kb_doc_lifecycle.py`, `routes_kb_ocr.py`,
 * `routes_kb_warnings.py`, `routes_kb_quality.py`, `routes_kb_lifecycle_admin.py`.
 * Cột vòng đời của chính hàng văn bản nằm ở `lib/kbDocTypes.ts`.
 */
import type {
  KbDocumentTransition, KbLifecycleDocumentDetail,
} from "@/lib/kbDocTypes";

// ── Thao tác vòng đời văn bản ────────────────────────────────────────────────

/** Body `PATCH /kb/documents/{id}/dates` (UC11). Bỏ trống = giữ nguyên ngày đó. */
export interface KbDocumentDatesInput {
  /** `YYYY-MM-DD`. */
  effective_from?: string | null;
  /** `YYYY-MM-DD`; phải sau hôm nay và sau ngày hiệu lực (BR-07). */
  effective_to?: string | null;
  /** Xoá ngày hết hiệu lực. */
  clear_effective_to?: boolean;
  row_version: number;
}

/** `{result, document}` của `PATCH …/dates`. `transition` = bước chuyển do ngày mới gây ra. */
export interface KbDocumentDatesResult {
  result: { document_id: number; transition: KbDocumentTransition | null };
  document: KbLifecycleDocumentDetail;
}

/** `{result, document}` của `POST …/remove` và `…/replacement/reject`. */
export interface KbDocumentTransitionResult {
  result: KbDocumentTransition;
  document: KbLifecycleDocumentDetail;
}

/** Kết quả xác nhận thay thế (UC8). */
export type KbReplacementOutcome = "cut_over" | "deferred" | "independent";

export interface KbReplacementConfirmResult {
  result: {
    outcome: KbReplacementOutcome;
    old_id: number | null;
    new_id: number;
    new_serving: boolean;
    /** Chỉ khi `cut_over` — FAQ của bản cũ gỡ với `CASCADE_THAY_THE`. */
    retracted_faq?: number[];
  };
  document: KbLifecycleDocumentDetail;
}

/**
 * `POST /kb/documents/{id}/reupload` (UC6) — hai bước trên MỘT route.
 * `confirm_required: true` ⇒ xem trước ("Sẽ gỡ N FAQ, trong đó M FAQ thêm thủ công"),
 * chưa ghi gì; `false` ⇒ đã bắt đầu xử lý lại, poll `kbApi.getJob(job_id)`.
 */
export type KbDocumentReuploadResult =
  | { confirm_required: true; active_faq: number; manual_faq: number; message_vi: string }
  | {
    confirm_required: false;
    job_id: string;
    result: { document_id: number; cleared_faq: number[]; file_revision: number; row_version: number };
  };

/** `PATCH /kb/documents/{id}/ocr-text` (UC3) — văn bản vẫn ở Chờ duyệt OCR. */
export interface KbOcrTextResult {
  document: KbLifecycleDocumentDetail;
  status: string | null;
}

// ── Cảnh báo (R-15, BR-06) ───────────────────────────────────────────────────

export type KbWarningKind =
  | "empty_faq_serving" | "empty_faq_not_serving" | "cutover_overdue" | "expiring_soon"
  | "ocr_over_sla"
  /** v2 R-32 — FAQ chờ trong chuỗi duyệt quá `faq_review_sla_business_days`. */
  | "faq_over_sla"
  /** #2737 R-7 — quyền xem có nhóm / vai trò không có trong danh bạ. */
  | "audience_unmatched";

export interface KbWarningCounts {
  /** Ngày nghiệp vụ (múi giờ cấu hình), `YYYY-MM-DD`. */
  day: string;
  counts: Partial<Record<KbWarningKind, number>>;
  total: number;
  /** Loại cảnh báo không kiểm được lúc này (danh bạ không phản hồi) — vắng khỏi `counts`/`total`. */
  unavailable?: KbWarningKind[];
}

export interface KbWarningPendingFaq {
  faq_id: number;
  display_seq: number | null;
  question: string;
}

export interface KbWarningItem {
  kind: KbWarningKind;
  document_id: number;
  display_code: string | null;
  title: string;
  uploader_username: string | null;
  category_id: number | null;
  department_slug: string | null;
  /** Mốc bắt đầu: thiếu FAQ từ / ngày hiệu lực / ngày hết hiệu lực / lần cập nhật cuối. */
  since: string | null;
  ai_no_faq?: boolean;
  supersedes_id?: number | null;
  supersedes_display_code?: string | null;
  /** Chỉ `cutover_overdue` — FAQ chưa Đã duyệt của bản mới. */
  pending_faq?: KbWarningPendingFaq[];
  /** Chỉ `faq_over_sla` — SLA (ngày làm việc) của phòng ban. */
  sla?: number;
  /** Chỉ `faq_over_sla` — số FAQ của văn bản đang quá SLA (`since` = lâu nhất). */
  count?: number;
  /** Chỉ `faq_over_sla` — các FAQ quá SLA. */
  faq?: KbWarningPendingFaq[];
  /** Chỉ `audience_unmatched` — các dòng quyền xem không có trong danh bạ. */
  unmatched?: { kind: "group" | "role"; value: string }[];
}

export interface KbWarningList {
  day: string;
  items: KbWarningItem[];
  counts: Partial<Record<KbWarningKind, number>>;
  /** Loại cảnh báo không kiểm được lúc này (danh bạ không phản hồi). */
  unavailable?: KbWarningKind[];
}

export interface KbWarningFilters {
  kind?: KbWarningKind[];
  department?: string;
}

// ── Chỉ số chất lượng (R-19, D-11) ───────────────────────────────────────────

/** Tỉ lệ có tử/mẫu — `value` null khi mẫu = 0 (KHÔNG hiện "0 %"). */
export interface KbRatio {
  numerator: number;
  denominator: number;
  value: number | null;
}

export interface KbQualityFilters {
  /** ISO date-time; mặc định = `until` − 30 ngày. */
  since?: string;
  until?: string;
  model_version?: string;
  prompt_version?: string;
  source_kind?: "TEXT" | "OCR";
  department?: string;
}

export interface KbQualityDocument {
  document_id: number;
  title: string;
  display_code: string | null;
  department: string | null;
  M8: KbRatio;
  M9: KbRatio;
}

export interface KbQualityMetrics {
  filters: {
    since: string; until: string; model_version: string | null; prompt_version: string | null;
    source_kind: string | null; department: string | null;
  };
  decided: number;
  cancelled: number;
  published: number;
  M1: KbRatio;
  M2: KbRatio;
  M3: KbRatio;
  M3a: { original: KbRatio; edited: KbRatio };
  M4: KbRatio;
  M5: KbRatio;
  M6: KbRatio;
  M7: {
    total: number;
    /** `counts_for_ai=false` = mã bị loại khỏi M1–M6 (vd `LOI_OCR`). */
    reasons: { code: string; count: number; share: number | null; counts_for_ai: boolean }[];
  };
  M8: { documents: number; top: KbQualityDocument[] };
  M9: KbRatio;
  excluded: { cancel_codes: Record<string, number>; removed_before_decision: number };
  flagged_manual_review: { code: string; count: number; faq_ids: number[] };
  gate_overridden: { ai: number; all: number };
  /** v2 OQ-16 — phòng ban bị loại khỏi số liệu: `["eval"]` khi không lọc phòng ban, else `[]`. */
  excluded_departments?: string[];
}

export interface KbQualityDocumentPage {
  total: number;
  items: KbQualityDocument[];
  limit: number;
  offset: number;
  /** v2 OQ-16 — như `KbQualityMetrics.excluded_departments`. */
  excluded_departments?: string[];
}

export type KbQualityPeriod = "week" | "document";

export interface KbQualityBreach {
  kind: "breach" | "not_configured" | "not_supported";
  metric: string;
  period: KbQualityPeriod;
  department?: string | null;
  max_ratio?: number;
  min_count?: number;
  numerator?: number;
  denominator?: number;
  value?: number | null;
  sample?: number;
  /** Chỉ REASON_SHARE. */
  reason_code?: string;
  /** `{since, until}` (tuần) hoặc `{document_id, title, display_code, department}` (văn bản). */
  scope?: Record<string, unknown>;
}

export interface KbQualityBreaches {
  period: KbQualityPeriod;
  today: string;
  items: KbQualityBreach[];
  /** v2 OQ-16 — luôn loại `eval`. */
  excluded_departments?: string[];
}

// ── Cấu hình vòng đời (kb.admin) ─────────────────────────────────────────────

export type KbConfigRowStatus = "active" | "archived";

export interface KbCancelReason {
  id: number;
  /** Mặc định dùng chung — chỉ đọc (POST cùng `code` để ghi đè cho đơn vị). */
  shared: boolean;
  code: string;
  label: string;
  counts_for_ai: boolean;
  ocr_only: boolean;
  requires_note: boolean;
  ord: number;
  status: KbConfigRowStatus;
  seeded?: boolean;
  created_at?: string;
  updated_at?: string;
  updated_by?: string | null;
}

export interface KbCancelReasonList {
  reasons: KbCancelReason[];
  total: number;
  statuses: string[];
  seeded_codes: string[];
  /** Mã luôn hoạt động + bắt buộc ghi chú (`KHAC`). */
  always_active: string;
}

export interface KbCancelReasonInput {
  code: string;
  label: string;
  counts_for_ai?: boolean;
  ocr_only?: boolean;
  requires_note?: boolean;
  ord?: number;
  status?: KbConfigRowStatus;
}

export type KbCancelReasonPatch = Partial<Omit<KbCancelReasonInput, "code">>;

export interface KbQualityThreshold {
  id: number;
  shared: boolean;
  department_slug: string | null;
  /** `^(M[1-9]a?|REASON_SHARE)$`. */
  metric: string;
  period: KbQualityPeriod;
  max_ratio: number;
  min_count: number;
  status: KbConfigRowStatus;
  created_at?: string;
  updated_at?: string;
  updated_by?: string | null;
}

export interface KbQualityThresholdList {
  thresholds: KbQualityThreshold[];
  total: number;
  periods: string[];
  metric_pattern: string;
}

export interface KbQualityThresholdInput {
  metric: string;
  period: KbQualityPeriod;
  /** 0..1. */
  max_ratio: number;
  min_count?: number;
  department_slug?: string | null;
  status?: KbConfigRowStatus;
}

export interface KbQualityThresholdPatch {
  max_ratio?: number;
  min_count?: number;
  status?: KbConfigRowStatus;
}

export type KbLifecycleSettingKey =
  | "ocr_sla_business_days" | "expiry_notice_days" | "daily_job_cron" | "daily_job_timezone"
  | "ai_quality_recipients"
  /** v2 R-32 — SLA duyệt FAQ (1..30 ngày làm việc). */
  | "faq_review_sla_business_days"
  /** v2 R-27 — nhãn hiển thị Cấp 1 / Cấp 2 theo phòng ban (chuỗi ≤ 60, không rỗng). */
  | "role_label_author" | "role_label_lead";

export interface KbLifecycleSetting {
  id: number;
  shared: boolean;
  department_slug: string | null;
  key: KbLifecycleSettingKey;
  /** Số nguyên cho ba mốc ngày, chuỗi cho cron / múi giờ / hai nhãn vai, danh sách tên
   *  đăng nhập cho người nhận cảnh báo chất lượng AI. */
  value: number | string | string[];
  created_at?: string;
  updated_at?: string;
  updated_by?: string | null;
}

/**
 * `PUT /kb/admin/lifecycle-settings/{key}` — hàng đã lưu + giá trị nó thay thế (v2 R-27,
 * `null` = trước đó chưa có). Giờ chạy job (`daily_job_cron` / `_timezone`) là MỘT giá trị
 * cho cả hệ thống (`shared: true`) và đặt lại lịch Temporal ngay; lỗi ⇒ 503
 * `SCHEDULE_UPDATE_FAILED`, giờ cũ giữ nguyên.
 */
export interface KbLifecycleSettingWritten extends KbLifecycleSetting {
  /** Server v2 luôn trả; optional về KIỂU chỉ để fixture trước v2 còn biên dịch. */
  previous_value?: number | string | string[] | null;
}

export interface KbLifecycleSettingList {
  settings: KbLifecycleSetting[];
  total: number;
  keys: KbLifecycleSettingKey[];
  /** Khoá chỉ cấu hình cho cả đơn vị (không theo phòng ban). */
  tenant_wide_keys: KbLifecycleSettingKey[];
}

export interface KbLifecycleSettingInput {
  value: number | string | string[];
  /** Bỏ trống = cả đơn vị; khoá trong `tenant_wide_keys` không nhận phòng ban (422). */
  department_slug?: string | null;
}

// ── Đọc cho Portal (S4c-BE): lịch sử FAQ · chữ OCR gốc · bộ lọc chỉ số ─────────

/**
 * R-2 — Mở · Chờ duyệt · Đã duyệt · Huỷ · Đã gỡ · Cổng chặn (server tính, `faq_review_state`).
 * `blocked` (#2769): `rejected` mà không ai huỷ (không có mã lý do) — cổng bám văn bản chặn,
 * không bao giờ hiện là "Huỷ".
 */
export type KbFaqReviewState = "open" | "pending" | "approved" | "cancelled" | "removed" | "blocked";

/** Một dòng nhật ký `kb_gate_log` của FAQ. */
export interface KbFaqHistoryLine {
  id: number;
  decision: string;
  reason_code: string;
  detail: string;
  actor: string;
  actor_role: string;
  approval_stage_id: number | null;
  stage_key: string | null;
  stage_label: string | null;
  document_id: number | null;
  at: string;
}

/** Một phiên bản nội dung (`kb_faq_revision`). */
export interface KbFaqHistoryRevision {
  id: number;
  revision: number;
  question: string;
  answer: string;
  origin: string;
  status: string;
  edited_by: string | null;
  note: string | null;
  created_at: string;
}

/** `GET /kb/faq/{id}/history` — mới nhất trước; nhật ký tối đa 500 dòng. */
export interface KbFaqHistory {
  faq_id: number;
  revisions: KbFaqHistoryRevision[];
  journal: KbFaqHistoryLine[];
  journal_truncated: boolean;
}

/** `GET /kb/documents/{id}/ocr-text` — chữ OCR GỐC (Cấp 1/Cấp 2, có ghi audit). */
export interface KbOcrTextOriginal {
  document_id: number;
  row_version: number;
  text: string;
  chars: number;
  /** > 0 ⇒ chữ đã có ô che «…»; lưu nguyên sẽ bị từ chối `OCR_TEXT_REDACTED`. */
  redaction_placeholders: number;
}

/** `GET /kb/quality/facets` — giá trị cho ô lọc tab Chỉ số AI (trong phạm vi phòng ban). */
export interface KbQualityFacets {
  model_versions: string[];
  prompt_versions: string[];
  source_kinds: string[];
  departments: string[];
}

// ── Quyền của tôi (ADR-0097) — CHỈ ĐỌC; quyền do SSO/IAM → Keycloak cấp ──────────

/** Cấp trong một phòng ban: `author` = Nhân viên soạn (Cấp 1), `lead` = Trưởng bộ phận (Cấp 2). */
export type KbDepartmentLevel = "author" | "lead";

/**
 * `GET /kb/me/permissions` — quyền KB của người đang xem, đọc từ token. `source`:
 * `groups` (nhóm `kb/<phòng-ban>/<cấp>`) · `roles_departments` (vai chung × claim
 * `departments`) · `none` (không có cấp nào). `notice` là câu tiếng Việt của server.
 */
export interface KbMyPermissions {
  source: "groups" | "roles_departments" | "none";
  departments: { department: string; level: KbDepartmentLevel }[];
  /** `platform.admin` không là thành viên ⇒ chỉ xem + cấu hình (D-15). */
  admin_read_only: boolean;
  notice: string;
}
