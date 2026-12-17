/**
 * Kiểu cho "Đăng ký Oshin số" (spec work-intake R-20, T-14) — bản sao tay của
 * `components.schemas.WorkIntake*` (+ `AskBackQuestion`, `SixRoField`, `DuplicateCheck`, `TeachBrief`) trong
 * `contracts/openapi/agentos-core.yaml` (ui-v2 không import client sinh ra; khuôn `feedbackTypes.ts`).
 * `workIntakeApi.test.ts` so từng vốn từ + tên trường với `contracts/generated/ts/openapi.ts`: đổi hợp đồng
 * mà quên file này ⇒ đỏ. snake_case giữ nguyên như các `*Types.ts` khác.
 *
 * Riêng lời kể (`WorkIntakeStory*`) lấy THẲNG kiểu sinh ra từ `story_schema.py::STORY_SCHEMA` (decisions-s2
 * "ONE SOURCE"): không có bản chép thứ hai tên trường lời kể ở FE.
 */
import type { components } from "../../../../contracts/generated/ts/openapi";


export const WORK_INTAKE_STATUSES = [
  "draft", "asking", "submitted", "triaging", "need_info", "approved", "in_build", "live", "rejected",
  "duplicate", "withdrawn",
] as const;
export type WorkIntakeStatus = (typeof WORK_INTAKE_STATUSES)[number];

/** Mọi chế độ nơi làm (lọc ở màn quản lý). Form chỉ hiện `settings.workplace_modes` = các chế độ của tenant người gửi. */
export const WORK_INTAKE_WORKPLACE_MODES = ["office", "fptshop", "longchau", "vaccine", "lab"] as const;
export type WorkIntakeWorkplaceMode = (typeof WORK_INTAKE_WORKPLACE_MODES)[number];

export const WORK_INTAKE_LANES = ["teach", "factory", "kb", "not_fit"] as const;
export type WorkIntakeLane = (typeof WORK_INTAKE_LANES)[number];

export const WORK_INTAKE_ATTACHMENT_ROLES = ["input", "result", "other"] as const;
export type WorkIntakeAttachmentRole = (typeof WORK_INTAKE_ATTACHMENT_ROLES)[number];

export const WORK_INTAKE_DUPLICATE_LEVELS = ["none", "possible", "strong"] as const;
export type WorkIntakeDuplicateLevel = (typeof WORK_INTAKE_DUPLICATE_LEVELS)[number];

export const WORK_INTAKE_DUPLICATE_STATUSES = ["ok", "unavailable"] as const;
export type WorkIntakeDuplicateStatus = (typeof WORK_INTAKE_DUPLICATE_STATUSES)[number];

export const WORK_INTAKE_DUPLICATE_CHOICES = ["proceed_different", "use_existing", "merge_into"] as const;
export type WorkIntakeDuplicateChoice = (typeof WORK_INTAKE_DUPLICATE_CHOICES)[number];

/** Bộ lọc `dup` của màn quản lý / xuất: mức trùng hoặc "chưa kiểm được". */
export const WORK_INTAKE_DUP_FILTERS = ["none", "possible", "strong", "unavailable"] as const;
export type WorkIntakeDupFilter = (typeof WORK_INTAKE_DUP_FILTERS)[number];

export const WORK_INTAKE_EXPORT_FORMATS = ["xlsx", "csv", "json"] as const;
export type WorkIntakeExportFormat = (typeof WORK_INTAKE_EXPORT_FORMATS)[number];

/**
 * 15 khoá phiếu 6 RÕ theo thứ tự form — MỘT nguồn là `contracts/schemas/work-intake-six-clear.schema.json`
 * (`WorkIntakeSixClearFieldId`); test so đúng thứ tự với client sinh ra.
 */
export const WORK_INTAKE_SIX_CLEAR_FIELD_IDS = [
  "problem.current", "problem.pain", "problem.ask", "problem.kpi",
  "goal.why", "goal.systems", "goal.users",
  "deadline.target", "deadline.roadmap",
  "output.steps", "output.result",
  "owner.pic", "owner.teacher", "owner.units",
  "budget",
] as const;
export type WorkIntakeSixClearFieldId = (typeof WORK_INTAKE_SIX_CLEAR_FIELD_IDS)[number];

/** 6 tag của form (P:441-442). */
export const WORK_INTAKE_SIX_CLEAR_STATES = ["story", "answer", "suggested", "override", "missing", "optional"] as const;
export type WorkIntakeSixClearState = (typeof WORK_INTAKE_SIX_CLEAR_STATES)[number];

export const WORK_INTAKE_FLOW_GROUPS = ["get", "do", "out"] as const;
export type WorkIntakeFlowGroup = (typeof WORK_INTAKE_FLOW_GROUPS)[number];

export const WORK_INTAKE_QUESTION_FROMS = ["story", "file", "missing"] as const;
export type WorkIntakeQuestionFrom = (typeof WORK_INTAKE_QUESTION_FROMS)[number];

export const WORK_INTAKE_QUESTION_KINDS = ["files", "choice"] as const;
export type WorkIntakeQuestionKind = (typeof WORK_INTAKE_QUESTION_KINDS)[number];

export const WORK_INTAKE_EVENT_KINDS = [
  "created", "status_changed", "reply", "duplicate_checked", "duplicate_ack", "lane_set", "teach_linked", "live_linked", "updated",
] as const;
export type WorkIntakeEventKind = (typeof WORK_INTAKE_EVENT_KINDS)[number];

export const WORK_INTAKE_ACTOR_KINDS = ["submitter", "team", "system"] as const;
export type WorkIntakeActorKind = (typeof WORK_INTAKE_ACTOR_KINDS)[number];

export const WORK_INTAKE_LLM_REASONS = [
  "tier_not_self_hosted", "llm_unavailable", "timeout", "redaction_failed", "leftover_sentinel", "schema_invalid",
  "too_few_valid", "guard_input_block", "guard_output_block", "context_too_long",
] as const;
export type WorkIntakeLlmReason = (typeof WORK_INTAKE_LLM_REASONS)[number];

/** Một phiếu (không kèm lời kể / câu hỏi — xem `WorkIntakeDetail`). */
export interface WorkIntake {
  intake_id: string;
  code: string | null;
  tenant_id: string;
  submitter_sub: string;
  workplace_mode: WorkIntakeWorkplaceMode;
  /** Slug tenant của chuỗi mà việc này làm cho (phiếu cũ = chính tenant của phiếu). */
  workplace_chain: string;
  /** `tenants.display_name` của `workplace_chain`. */
  workplace_chain_name: string | null;
  title: string;
  status: WorkIntakeStatus;
  lane: WorkIntakeLane | null;
  assignee_sub: string | null;
  teacher_sub: string | null;
  pic_sub: string | null;
  duplicate_of: string | null;
  teach_session_id: string | null;
  workflow_id: string | null;
  /** Gửi lại đúng số này làm `expected_revision`. */
  revision: number;
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
}

/** Dòng danh sách (`/mine`, `/manage`); `tenant_name` chỉ có ở màn quản lý. */
export interface WorkIntakeSummary {
  intake_id: string;
  code: string | null;
  tenant_id: string;
  tenant_name: string | null;
  submitter_sub: string;
  workplace_mode: WorkIntakeWorkplaceMode;
  workplace_chain: string;
  workplace_chain_name: string | null;
  title: string;
  status: WorkIntakeStatus;
  lane: WorkIntakeLane | null;
  assignee_sub: string | null;
  duplicate_level: WorkIntakeDuplicateLevel | null;
  duplicate_status: WorkIntakeDuplicateStatus | null;
  hours_per_month: number | null;
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkIntakePage {
  items: WorkIntakeSummary[];
  next_cursor: string | null;
  has_more: boolean;
}

// ---- Lời kể (story) -------------------------------------------------------------------------------
// MỘT nguồn: `services/runtime/work_intake/story_schema.py::STORY_SCHEMA`, công bố thành
// `contracts/schemas/work-intake-story.schema.json` và sinh vào `contracts/generated` (decisions-s2 "ONE SOURCE").
// FE dùng THẲNG kiểu sinh ra (import type, xoá lúc build — mẫu `kbFaqTypes.ts`), không chép tên trường.
type Schemas = components["schemas"];

export type WorkIntakeStory = Schemas["WorkIntakeStory"];
export type WorkIntakeStoryWireStep = Schemas["WorkIntakeStoryStep"];
/** Id nơi làm của bước (D2); `"other"` = "Khác". */
export type WorkIntakeStepWhere = Schemas["WorkIntakeStepWhere"];
export type WorkIntakeEmailMode = Schemas["WorkIntakeStepEmailMode"];
export type WorkIntakeVolumePer = Schemas["WorkIntakeVolumePer"];
export type WorkIntakeRunKind = Schemas["WorkIntakeRunModeKind"];
export type WorkIntakeStoryPut = Omit<Schemas["WorkIntakeStoryPut"], "expected_revision">;

/** `string | null` ⇒ `string` (chữ trống thay null); enum / số giữ `null` = chưa chọn. Suy từ kiểu hợp đồng. */
type Filled<T> = { [K in keyof T]-?: Fill<Exclude<T[K], undefined>> };
type Fill<V> = [V] extends [string | null] ? (string extends V ? string : V)
  : [V] extends [unknown[]] ? V : [V] extends [object] ? Filled<V> : V;

/** Một bước đủ khoá trong form (reducer chuẩn hoá từ `WorkIntakeStoryWireStep`). */
export type WorkIntakeStoryStep = Filled<WorkIntakeStoryWireStep>;
/** Lời kể đủ khoá trong form — cùng khoá với hợp đồng (tsc ép qua `Filled`). */
export type WorkIntakeStoryBody = Omit<Filled<WorkIntakeStory>, "steps"> & { steps: WorkIntakeStoryStep[] };

/** Một câu hỏi đóng — MỘT shape (`contracts/schemas/work-intake-ask-back-question.schema.json`). */
export interface AskBackQuestion {
  question_id: string;
  origin: "bank" | "llm";
  field: WorkIntakeSixClearFieldId;
  from: WorkIntakeQuestionFrom;
  file_ref?: string | null;
  evidence?: string | null;
  text: string;
  options: string[];
  allow_other: boolean;
  group: WorkIntakeFlowGroup | null;
  node_label: string;
  kind: WorkIntakeQuestionKind;
}

/** Một câu trả lời: `choice` trong `options` và/hoặc `other_text` khi câu `allow_other`. */
export interface WorkIntakeAnswer {
  question_id: string;
  choice?: string | null;
  other_text?: string | null;
}

export interface WorkIntakeAskBack {
  questions: AskBackQuestion[];
  answers: WorkIntakeAnswer[];
  /** Ghi chú tệp còn thiếu theo bước: `{step_key: note}` (D6, prototype `msk`). */
  missing_file_notes: Record<string, string> | null;
  questions_stale: boolean;
  llm_outcome: "llm" | "partial" | "bank_only" | null;
  llm_reason: WorkIntakeLlmReason | null;
}

/** Một ô phiếu 6 RÕ do server chiếu ra. */
export interface SixRoField {
  field_id: WorkIntakeSixClearFieldId;
  value: string;
  state: WorkIntakeSixClearState;
  required: boolean;
  stale: boolean;
}

/** Hợp đồng `six_ro` = `{fields: [...]}` (đủ 15 ô, đúng thứ tự). */
export interface WorkIntakeSixClear {
  fields: SixRoField[];
}

/** Khoá của 9 mục cần có (BE `story.CHECKLIST_KEYS`, D3), thứ tự rail. */
export const WORK_INTAKE_CHECKLIST_KEYS = [
  "title", "steps", "input_files", "volume_count", "volume_minutes", "run_mode", "recipient", "pic", "go_live",
] as const;
export type WorkIntakeChecklistKey = (typeof WORK_INTAKE_CHECKLIST_KEYS)[number];

export interface WorkIntakeChecklistItem {
  key: WorkIntakeChecklistKey;
  done: boolean;
  required: boolean;
}

export interface WorkIntakeAttachment {
  attachment_id: string;
  intake_id: string;
  event_id: string | null;
  step_key: string | null;
  role: WorkIntakeAttachmentRole;
  file_name: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  source_link: string | null;
  created_at: string;
}

export interface WorkIntakeEvent {
  event_id: string;
  intake_id: string;
  actor_kind: WorkIntakeActorKind;
  kind: WorkIntakeEventKind;
  from_status: WorkIntakeStatus | null;
  to_status: WorkIntakeStatus | null;
  body: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface DuplicateCandidate {
  kind: "intake" | "workflow";
  ref: string;
  name: string;
  tenant_id: string;
  tenant_name: string | null;
  status: string;
  owner: string | null;
  similarity: number | null;
  lexical: number | null;
  systems_overlap: number | null;
  output_match: boolean | null;
  same_submitter: boolean | null;
}

export interface DuplicateCheck {
  check_id: string;
  checked_at: string;
  input_hash: string;
  level: WorkIntakeDuplicateLevel;
  status: WorkIntakeDuplicateStatus;
  note: string | null;
  candidates: DuplicateCandidate[];
}

export interface WorkIntakeDuplicateAck {
  check_id: string;
  choice: WorkIntakeDuplicateChoice;
  target_ref: string | null;
  note: string | null;
  at: string;
}

export interface WorkIntakeDetail {
  intake: WorkIntake;
  story: WorkIntakeStory;
  askback: WorkIntakeAskBack;
  six_ro: WorkIntakeSixClear;
  checklist: WorkIntakeChecklistItem[];
  hours_per_month: number | null;
  duplicate_check: DuplicateCheck | null;
  duplicate_ack: WorkIntakeDuplicateAck | null;
  events: WorkIntakeEvent[];
  attachments: WorkIntakeAttachment[];
  expired_attachments: number;
}

export interface WorkIntakeAskResult {
  intake: WorkIntake;
  askback: WorkIntakeAskBack;
  duplicate_check: DuplicateCheck;
}

/** Ô 6 RÕ trong settings: chế độ nào bắt buộc + làn sơ đồ (một nguồn với cổng submit BE). */
export interface WorkIntakeSixRoFieldSpec {
  field_id: WorkIntakeSixClearFieldId;
  required_modes: WorkIntakeWorkplaceMode[];
  group: WorkIntakeFlowGroup | null;
}

export interface WorkIntakeWorkplaceOption {
  mode: WorkIntakeWorkplaceMode;
  chain: string;
  chain_name: string | null;
}

export interface WorkIntakeSettings {
  enabled: true;
  /** Cầu nối "Bắt đầu dạy việc" đang mở (D43, mặc định tắt) — `AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED`. */
  teach_bridge_enabled: boolean;
  limits: { max_file_bytes: number; max_files: number; max_files_per_step: number; max_ticket_bytes: number };
  retention_days: number;
  /** Đuôi + MIME, dùng thẳng cho `<input accept>`. */
  allowed_types: string[];
  workplace_modes: WorkIntakeWorkplaceMode[];
  /** Nơi làm của tenant người gọi, thứ tự chip; định danh là CẶP (mode, chain). */
  workplace_options: WorkIntakeWorkplaceOption[];
  /** Id nơi làm của bước, thứ tự select (D2); `"other"` = "Khác". */
  where_vocab: WorkIntakeStepWhere[];
  lanes: WorkIntakeLane[];
  /** Làn được chọn khi DUYỆT (D37, = `work_intake.APPROVE_LANES` của server; không có `not_fit`). */
  approve_lanes: WorkIntakeLane[];
  six_ro_fields: WorkIntakeSixRoFieldSpec[];
  duplicate: { tau_warn: number; tau_strong: number };
  /** Bảng chuyển trạng thái của server (`work_intake.TRANSITIONS`). */
  transitions: Partial<Record<WorkIntakeStatus, WorkIntakeStatus[]>>;
}

export interface WorkIntakeExamples {
  mode: WorkIntakeWorkplaceMode;
  version: string;
  items: Record<string, unknown>[];
}

/** `PUT /six-clear` 200 (D5): phiếu đã chiếu lại + revision mới. */
export interface WorkIntakeSixClearResult {
  six_ro: WorkIntakeSixClear;
  revision: number;
}

/** `POST /attachments` 201 (D34): tệp đã lưu + revision mới (thêm tệp tăng revision, D5). */
export interface WorkIntakeAttachmentsResult {
  attachments: WorkIntakeAttachment[];
  revision: number;
}

/** `DELETE /attachments/{id}` 200 (D34): revision mới sau khi gỡ tệp. */
export interface WorkIntakeRevisionResult {
  revision: number;
}

/** `POST /replies` 201 (D5): sự kiện trả lời + revision mới. */
export interface WorkIntakeReplyResult {
  event: WorkIntakeEvent;
  revision: number;
}

export interface TeachBrief {
  /** "<code> · <title>". */
  name: string;
  description: string;
  samples: { attachment_id: string; file_name: string; input_name: string; step_key: string | null }[];
}

// ---- Body gửi lên ----

export interface WorkIntakeCreate {
  title: string;
  workplace_mode: WorkIntakeWorkplaceMode;
  /** Bỏ trống = chuỗi duy nhất của chế độ đó; hub `frt` phải gửi (2 khối văn phòng). */
  workplace_chain?: string | null;
}

export interface WorkIntakeAttachmentInput {
  files: File[];
  role: WorkIntakeAttachmentRole;
  step_key?: string;
  source_link?: string;
}

export interface WorkIntakeDuplicateAckPost {
  check_id: string;
  choice: WorkIntakeDuplicateChoice;
  note?: string;
  target_ref?: string;
}

/** `PATCH /work-intake/{id}` (team) — chỉ khoá gửi lên được áp; `null` xoá. */
export interface WorkIntakePatch {
  status?: WorkIntakeStatus;
  lane?: WorkIntakeLane;
  reply?: string;
  assignee_sub?: string | null;
  teacher_sub?: string | null;
  pic_sub?: string | null;
  duplicate_of?: string | null;
  workflow_id?: string;
}

/** Bộ lọc màn quản lý (cũng là bộ lọc xuất). */
export interface WorkIntakeManageFilters {
  status?: WorkIntakeStatus;
  lane?: WorkIntakeLane;
  tenant_id?: string;
  workplace_mode?: WorkIntakeWorkplaceMode;
  workplace_chain?: string;
  assignee?: string;
  dup?: WorkIntakeDupFilter;
  q?: string;
}

export interface WorkIntakeExportParams extends WorkIntakeManageFilters {
  format?: WorkIntakeExportFormat;
}
