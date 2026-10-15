import type { DiscrepancyRow, RecordingStep, SampleColumnsData } from "./types";

// ── Setup: derive-from-data (show-me, no-description) — Contract-1 ─────────────
// Khớp spec portal-v2-setup-from-data §(b): output của engine infer_intake_from_example
// (qua BFF POST /v2/setup/teams/{id}/derive). columns[] là projection thân thiện của
// intake.transforms/output — KHÔNG lộ op-chain. verified tính bằng golden trên expected
// (deterministic, KHÔNG do LLM tự chấm — R-4).
export interface DeriveColumnSource {
  file: string;
  col: string;
}
export type DeriveVerified = "match" | "mismatch" | "unknown";
export interface DeriveColumn {
  output_col: string;
  sources: DeriveColumnSource[];
  description: string;
  /** ẩn trong "ƒx" advanced (ADR carve-out) — có thể null/absent (value-only). */
  formula?: string | null;
  verified: DeriveVerified;
  sample_expected?: unknown;
  sample_actual?: unknown;
}
export interface DeriveReadiness {
  ok: boolean;
  issues: string[];
  op_issues?: unknown[];
}
export interface DeriveVerify {
  /** 0–1 fraction; null khi verify không chạy / key-error (honesty — không giả 0). */
  match_pct: number | null;
  checked_columns: number;
  mismatch_columns: number;
  ran?: boolean;
  issues?: string[];
  /** 3.4 (§h.1): nhóm lệch theo nguyên nhân (ER-1), GỘP vào chính run verify của 3.3. */
  clusters?: VerifyCluster[];
  /** 3.4b (§i.1): lỗi BUILD (op không chạy được) → gợi ý sửa; hiện trước clusters. */
  blockers?: VerifyCluster[];
}

// ── 3.4 tune-by-result: verify.clusters + apply-fix — Contract §h.1/§h.2 ───────
// reason_code MỞ (§h.1 "...") → dùng string để không vỡ khi engine thêm loại mới;
// nhãn map với fallback. message = câu mô tả sẵn (engine đã việt-hóa, không key).
export interface VerifyFixOption {
  /** nhãn thân thiện để user click (vd "31/07/2026 21:35:59 → dd/MM/yyyy HH:mm:ss"). */
  label: string;
  /** params áp khi user chọn option này (engine định hình theo op). */
  params: Record<string, unknown>;
}
export interface VerifySuggestedFix {
  op: string;
  params: Record<string, unknown>;
  requires_user_input: boolean;
  /** gợi ý cho user nhập gì khi requires_user_input=true (vd "biểu thức", "ngưỡng sai số"). */
  input_hint?: string;
  /** §i.2: lựa chọn CLICK được (dò deterministic từ dữ liệu) — có thì hiện nút chọn thay ô nhập. */
  options?: VerifyFixOption[];
}
export interface VerifyCluster {
  cluster_id: string;
  reason_code: string;
  /** §i: "blocker" (lỗi build, op không chạy được) | "mismatch" (lệch giá trị verify §h). */
  kind?: "blocker" | "mismatch";
  rows: DiscrepancyRow[];
  evidence: Record<string, unknown>;
  message: string;
  /** §i.1: cột đầu ra bị chặn/ảnh hưởng (gồm cả cột đổ dây chuyền — cascade đã gộp). */
  affected_columns?: string[];
  suggested_fix: VerifySuggestedFix;
}
// ── §k Full Validation: chạy TOÀN BỘ data + golden diff + preview output thật ─────────
export type FullValidateStatus = "idle" | "running" | "passed" | "failed" | "error";
export interface FullValidateSummary {
  input_rows: number;
  expected_rows: number;
  output_rows: number;
  matched_rows: number;
  mismatched_rows: number;
  missing_rows: number;
  extra_rows: number;
  /** fraction 0..1 over expected rows. */
  match_pct: number;
}
export interface FullValidateMismatchRow {
  bucket: "missing" | "extra" | "value_differs";
  key?: Record<string, unknown>;
  col?: string;
  expected?: unknown;
  actual?: unknown;
}
export interface FullValidateArtifact {
  filename: string;
  format: string;
  download_url?: string | null;
}
export interface FullValidateResult {
  status: FullValidateStatus;
  progress?: { phase: string; pct?: number };
  summary?: FullValidateSummary;
  key_columns?: string[] | null;
  /** ≤10 dòng OUTPUT THẬT (đã redact PII). */
  output_preview?: Record<string, unknown>[];
  mismatch_preview?: FullValidateMismatchRow[];
  issues?: string[];
  output_artifact?: FullValidateArtifact;
}

export type OutputFormat = "xlsx" | "csv" | "pdf" | "docx" | "md" | "txt";
/** User-owned report delivery config (§j). API always carries canonical format IDs, never labels like "Excel". */
export interface OutputConfig {
  format: OutputFormat;
  filename: string;
}
export interface ApplyFixBody {
  cluster_id: string;
  /** bắt buộc khi suggested_fix.requires_user_input; hình dạng do engine định (op-specific). */
  params?: Record<string, unknown>;
}
export interface DeriveResponse {
  /** IntakeSchema hợp lệ — SoT cho build (3.3). Đọc phòng thủ (shape engine). */
  intake: Record<string, unknown>;
  /** MappedProposal (map_intake) — kèm để 3.3 confirm không phải map lại. */
  mapped: Record<string, unknown>;
  columns: DeriveColumn[];
  readiness: DeriveReadiness;
  verify: DeriveVerify;
  /** 3.3 build-from-columns: đội đã persist (current_graph/skill_specs) để activate bước 4. */
  team?: { persisted?: boolean } & Record<string, unknown>;
}

// ── 3.1 describe-columns (mô tả bằng lời, KHÔNG formula/verify) — Contract §g.1 ─
export interface DescribeColumn {
  output_col: string;
  sources: DeriveColumnSource[];
  description: string;
}
export interface DescribeResponse {
  columns: DescribeColumn[];
}

// ── Portal wizard (step 1–2): recording columns + dynamic params ──────────────
// Đọc cột từ file portal tải về (C6) — cùng shape per-file như sample-columns.
export interface RecordingColumnsResponse {
  ok: boolean;
  data: { files: SampleColumnsData[] };
}

// Cấu hình tham số động của recording (C7). mode: cố định | hỏi lúc chạy | tương đối.
export type RecordingParamMode = "fixed" | "runtime" | "relative";
export interface RecordingParam {
  key: string;
  mode: RecordingParamMode;
  /** dùng khi mode="fixed". */
  value?: string;
  /** dùng khi mode="relative", vd "d-1" | "mtd" | "wtd". */
  relative?: string;
}
export interface RecordingParamsResponse {
  ok: boolean;
  data: { params: RecordingParam[] };
}

// ── Recording smart-detection (gợi ý tham số ngày sau khi ghi) ────────────────
// Khớp smart_detection.suggest_dynamic_params: mỗi date_field → 1 suggestion.
export interface RecordingSuggestion {
  seq: number;
  field: string; // "value"
  current: string | null; // literal đã ghi
  suggested: string; // "{{runtime.date_from}}"
  param: string; // "date_from"
  reason: string; // "date_field"
}
export interface RecordingDetectResult {
  steps: RecordingStep[];
  suggestions: RecordingSuggestion[];
}
