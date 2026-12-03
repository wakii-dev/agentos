/**
 * Kiểu dữ liệu khớp contract BFF /v2/* (đối chiếu services/api/_v2_shapes.py +
 * routes_v2_*.py + models trust). Đây là boundary — sửa đây khi BFF đổi shape.
 */

// ── Auth (identity exception — POST /auth/login) ──────────────────────────────
export interface User {
  id?: string;
  username?: string;
  name?: string;
  email?: string;
  roles?: string[];
  groups?: string[];
  /**
   * Permission key người dùng đang có, do SERVER tính (`GET /auth/me` →
   * `authz_evaluator.capabilities_for`). Chỉ có ở /auth/me — `POST /auth/login`
   * KHÔNG trả field này (services/api/auth.py::login).
   */
  capabilities?: string[];
}
export interface LoginResponse {
  access_token: string;
  user: User;
}

// ── Envelope ──────────────────────────────────────────────────────────────────
export interface Paginated<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

// ── Workflows ───────────────────────────────────────────────────────────────
// Vốn từ `runs.status` của hợp đồng (`contracts/openapi/agentos-core.yaml` →
// `RunStatus`) + `queued`/`success` là giá trị v2 còn sót trong dữ liệu ETL.
// `| string` giữ lại vì hàng cũ có thể mang giá trị ngoài danh sách; cổng thật
// cho "đã phủ hết vốn từ chưa" là `lib/labels.test.ts` (đọc client sinh ra).
export type RunStatus =
  | "pending" | "running" | "awaiting_approval" | "awaiting_login" | "degraded"
  | "succeeded" | "partially_failed" | "failed" | "cancelled"
  | "queued" | "success" | string;

export interface RunBrief {
  run_id: string;
  workflow_id: string | null;
  workflow_name: string | null;
  status: RunStatus | null;
  started_at: string | null;
  finished_at: string | null;
  // A1 (HANDOFF-E §A) — parity với tab Lịch sử v1.
  initiator?: string | null;
  duration_ms?: number | null;
  workflow_created_by?: string | null;
  created_at?: string | null;
}

export interface WorkflowListItem {
  id: string;
  name: string;
  description: string;
  domain: string;
  status: string | null;
  scheduled: boolean;
  step_count: number | null;
  input_count: number | null;
  updated_at: string | null;
  last_run: RunBrief | null;
}

export interface StepBrief {
  id: string | null;
  name: string | null;
  description: string;
}

export interface ScheduleBrief {
  enabled: boolean;
  mode: string;
  cron_expression: string;
  timezone: string;
  default_inputs: Record<string, unknown>;
}

export interface WorkflowInput {
  name: string;
  label?: string;
  type?: string;
  required?: boolean;
  /**
   * Nguồn lựa chọn ngoài (tool đọc MCP, spec run-form-options-datepicker R-1). Có khoá này ⇒
   * ô là dropdown nạp qua `GET /v2/workflows/{id}/input-options`; FE không đọc bên trong.
   */
  "x-agentos-options-from"?: unknown;
  /**
   * Lựa chọn ĐÃ nạp sẵn (thẻ form chat: `values` + `value_hints` do server dựng). Vẽ qua
   * cùng nhánh select với ô có nguồn, không gọi API.
   */
  choices?: InputChoice[];
  /** Ô tệp có file mẫu cho người chạy tải về (spec run-input-sample-file R-1); không phải dữ liệu lượt chạy. */
  sample?: boolean;
  /** Ghi chú của ô do người dựng quy trình viết — hiện dưới ô ở form chạy (R-6). */
  note?: string;
  [k: string]: unknown;
}

/** Một lựa chọn của ô form: `value` gửi lên run, `label` hiện, `hint` chỉ hiển thị (R-2). */
export interface InputChoice {
  value: string;
  label: string;
  hint: string | null;
}

/** `GET /v2/workflows/{id}/input-options` — chỉ input có `x-agentos-options-from` xuất hiện. */
export interface WorkflowInputOptions {
  /** `reason`: mã lỗi máy khi `error` có giá trị (`sso_required`, `timeout`, `source_invalid`…) — #1711. */
  options: Record<string, { choices: InputChoice[]; error: string | null; reason?: string | null }>;
}

export interface WorkflowDetail {
  id: string;
  name: string;
  description: string;
  domain: string;
  status: string | null;
  scheduled: boolean;
  schedule: ScheduleBrief | null;
  steps: StepBrief[];
  presentation?: WorkflowPresentation | null;
  inputs: WorkflowInput[];
  /** Bố cục form chạy khai trong định nghĩa (R-9); vắng ⇒ một cột như cũ. */
  form?: WorkflowRunForm;
  required_sessions: unknown[];
  pending_recordings: unknown[];
  updated_at: string | null;
}

/** `definition.form` do server kiểm (`services/runtime/specs/run_form.py`): chỉ `columns` ∈ {1, 2}. */
export interface WorkflowRunForm {
  columns?: 1 | 2;
}

export interface WorkflowPresentation {
  schema_version: number;
  overview: string;
  steps: string[];
}

// ── Runs ──────────────────────────────────────────────────────────────────────
export interface ArtifactBrief {
  id: string;
  name: string;
  content_type: string | null;
}
export interface StepStatus {
  id: string | null;
  status: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
}
export type RunOutcome = "completed" | "rejected";
export interface RunOutcomeDetail {
  approval_id: string | null;
  step_id: string | null;
  decided_by: string | null;
  reason: string | null;
  decided_at: string | null;
}
export interface RunDetail {
  run_id: string;
  workflow_id: string | null;
  workflow_name: string | null;
  status: RunStatus | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  /** AD-S5-4: kết quả nghiệp vụ của lượt `succeeded` — `rejected` = có người từ chối duyệt. */
  outcome?: RunOutcome | null;
  outcome_detail?: RunOutcomeDetail | null;
  steps: StepStatus[];
  artifacts: ArtifactBrief[];
  source_files: { name: string | null; size_bytes: number | null }[];
  /** spec run-rerun D-5: server quyết ca này chạy lại được (đã kết thúc + quyền); FE chỉ hiện theo cờ. */
  can_rerun?: boolean;
}

// ── Trust surface: reconciliation (ER-2) ──────────────────────────────────────
export interface StepProjection {
  step_id: string;
  summary: Record<string, unknown>;
  coverage: Record<string, unknown>;
}
export type ProjectedRow = Record<string, unknown>;
export interface ReconciliationResponse {
  run_id: string;
  schema_version: 1;
  projection_status: "ready" | "not_available" | "building" | "failed";
  reason?: "not_requested" | "legacy_run" | "no_reconciliation" | null;
  reconciliations: StepProjection[];
  rows: ProjectedRow[];
  next_cursor: string | null;
}

// ── Trust surface: questions / answers (ER-3) ─────────────────────────────────
export interface MaskedValue { display: string; masked: true; }
export interface QuestionField { name: string; label: string; type: string; }
export interface MaskedCandidate { entity_id: string; display: string; masked: true; }
export interface QuestionEntity { source_entity_id: string; }
export type QuestionState =
  | "open" | "answered" | "applying" | "resolved" | "failed"
  | "superseded" | "unknown" | "kept_separate" | "deferred";
export interface QuestionItem {
  question_id: string;
  version: number;
  kind: "field_verification" | "entity_mapping";
  step_id: string;
  field: QuestionField | null;
  entity: QuestionEntity | null;
  offered_value: MaskedValue | null;
  candidates: MaskedCandidate[];
  reason_code: string;
  allowed_actions: string[];
  state: QuestionState;
}
export interface QuestionCounts { open: number; applying: number; resolved: number; failed: number; }
export interface QuestionsResponse {
  run_id: string;
  status: "available" | "not_available";
  reason?: "not_requested" | "legacy_run" | "no_reconciliation" | null;
  items: QuestionItem[];
  counts: QuestionCounts;
  next_cursor: string | null;
}

export type AnswerAction =
  | "accept_offered" | "provide_value" | "mark_unknown" | "defer" | "map" | "keep_separate";
export interface AnswerInput {
  question_id: string;
  question_version: number;
  action: AnswerAction;
  value?: unknown;
  target_entity_id?: string;
  comment?: string;
}
export interface AnswersRequest {
  idempotency_key: string;
  answers: AnswerInput[];
}
export interface AnswersAcceptedResponse {
  resolution_id: string;
  status: "queued";
  accepted_question_ids: string[];
}

// ── Sessions ──────────────────────────────────────────────────────────────────
export interface SessionItem {
  session_id: string;
  name?: string;
  status?: string;
  source_system?: string;
  entity?: string;
  target_url?: string;
  expires_at?: string;
  ttl_remaining?: string;
  expires_in_days?: number;
  expiry_unknown?: boolean;
  created_at?: string;
  revoked?: boolean;
  bound_workers?: unknown[];
  bound_workflows?: unknown[];
  bound_workflow_count?: number;
  /** Người chụp / sở hữu phiên (`GET /sessions` trả `actor`). */
  actor?: string | null;
  /** Khoá kho phiên: `api_cred:…` / `social_token:…` = khoá máy, không phải phiên đăng nhập của người. */
  key?: string | null;
}

// ── Setup wizard drafts ────────────────────────────────────────────────────────
export interface DraftListItem {
  session_id?: string;
  name?: string;
  phase?: string;
  status?: string;
  updated_at?: string;
  [k: string]: unknown;
}

// ── Sessions (rich — parity v1, B1–B9) ────────────────────────────────────────
export interface StartSessionResponse {
  session_id: string;
  key?: string;
  name: string;
  entity?: string;
  target_url: string;
  browser_ws_url: string; // đã reshape sang /v2 bởi BFF
}
export interface ProbeOutcome {
  status: string;
  [k: string]: unknown;
}
export interface PortalCatalogItem {
  source_system: string;
  display_name: string;
  login_url: string;
  success_pattern?: string;
  entities?: string[];
}
export interface SessionRemediation {
  remediation_id?: string;
  action?: string;
  [k: string]: unknown;
}

// ── Recording (T-11 — dạy portal) ─────────────────────────────────────────────
export interface RecordingStartResponse {
  recording_id: string;
  session_id?: string; // luồng kỹ năng cũ
  source_key?: string; // luồng provisional (teach trước propose)
  ws_url: string; // /v2 path
}
export interface RecordingStreamTicket {
  ticket: string;
  expires_in: number;
  ws_url: string; // /v2 path
}
export interface RecordingStep {
  seq: number;
  action: string;
  selectors: { strategy: string; value: string }[];
  url?: string;
  value: string | null;
  timeout_seconds: number;
  dynamic: boolean;
  sensitive: boolean;
  description_auto: string;
  filename_pattern?: string;
}
export interface RecordingDetail {
  recording_id: string;
  skill_id: string;
  version: number;
  status: string;
  recorded_steps: RecordingStep[];
  [k: string]: unknown;
}
export interface TestRunStart {
  status: string;
  invocation_id?: string;
  poll_url?: string;
  error?: string | null;
}
export interface TestRunStatus {
  status: string;
  invocation_id?: string;
  total_steps?: number;
  downloads: Record<string, unknown>[];
  screenshots?: Record<string, unknown>[];
  error: string | null;
  failed_step_seq: number | null;
  started_at?: string;
  finished_at?: string;
}

// ── Setup: sample-columns (bước 2 — đọc dữ liệu) ──────────────────────────────
// Khớp _intake_routes_read.sample_columns / _intake_sampling. column_formulas chỉ có
// với .xlsx (công thức gốc theo cột); .csv/.xls → absent.
export interface SampleColumnsData {
  filename: string;
  columns: string[];
  row_sample?: Record<string, unknown>[];
  column_meta?: Record<string, { is_datetime?: boolean }>;
  column_formulas?: Record<string, string>;
}
export interface SampleColumnsSlot {
  __slot__: string;
  files: SampleColumnsData[];
  columns: string[];
  column_meta?: Record<string, { is_datetime?: boolean }>;
  column_formulas?: Record<string, string>;
}
export interface SampleColumnsResponse {
  ok: boolean;
  data: SampleColumnsData;
  slot?: SampleColumnsSlot;
}

// ── Setup: intake dry-run (bước 3 — chạy thử & đối chiếu) ──────────────────────
// Khớp routes_intake_dry_run + discrepancy_clusters + formula_preview. clusters[] chỉ
// có khi include_clusters=true + có golden. column_formulas_out: "=..." | null (value-only).
export type ClusterReason = "systematic_ratio" | "unmatched_key" | "tolerance";
export interface DiscrepancyRow {
  bucket: "missing" | "extra" | "value_differs";
  col?: string;
  key?: Record<string, unknown>;
  actual?: unknown;
  expected?: unknown;
  [k: string]: unknown;
}
export interface SuggestedFix {
  op: string;
  params: Record<string, unknown>;
  requires_user_input: boolean;
}
export interface DiscrepancyCluster {
  cluster_id: string;
  reason_code: ClusterReason;
  rows: DiscrepancyRow[];
  evidence: Record<string, unknown>;
  suggested_fix: SuggestedFix;
  message_key: string;
}
export interface GoldenDiff {
  match_pct?: number;
  tolerance?: number;
  clusters?: DiscrepancyCluster[];
  unclassified_count?: number;
  classification_complete?: boolean;
  [k: string]: unknown;
}
export interface DryRunPreview {
  per_op?: unknown[];
  final?: {
    rows?: number;
    columns?: string[];
    sample_rows?: Record<string, unknown>[];
  } & Record<string, unknown>;
  column_formulas_out?: Record<string, string | null>;
  formula_warnings?: string[];
  golden?: GoldenDiff;
  [k: string]: unknown;
}
export interface DryRunData {
  ok?: boolean;
  overall_status?: string;
  per_skill?: unknown[];
  issues?: unknown[];
  preview?: DryRunPreview;
  [k: string]: unknown;
}
export interface DryRunResponse {
  ok: boolean;
  data: DryRunData;
}

export * from "./setupTypes";

/** Một lần bắn đã xem trước: thời điểm + giá trị ngày tương đối đã giải tại lần đó. */
export interface ScheduleFiring {
  at: string;
  resolved: Record<string, unknown>;
}

/**
 * Kết quả `POST …/schedule/preview-dates` — bản sao tay của hợp đồng `SchedulePreview`
 * (ui-v2 không import `contracts/generated/ts`; review MAP-11 đưa route vào hợp đồng).
 * `resolved` / `next_fire` = lần bắn đầu (tương thích cũ); `firings` = `count` lần kế.
 */
export interface SchedulePreview {
  resolved: Record<string, unknown>;
  next_fire: string;
  timezone: string;
  firings: ScheduleFiring[];
}

/**
 * Phần "so đầu ra" của phán quyết chạy thử (spec teach-unpivot-honest-build R-4) — bản sao
 * tay của BE `trial_output_check.attach_output_check`. `output_check.status` =
 * `match | mismatch | unknown`, `source` = `report | output_sample | null`; `output_preview`
 * = vài dòng đầu của đầu ra cuối (≤ 5 dòng, mọi ô là chuỗi ≤ 200 ký tự, BE đã cắt).
 */
export interface TrialOutputWire {
  output_check?: {
    status?: string;
    expected_columns?: string[];
    actual_columns?: string[];
    missing?: string[];
    extra?: string[];
    source?: string | null;
  };
  output_preview?: { columns?: string[]; rows?: string[][] };
}
