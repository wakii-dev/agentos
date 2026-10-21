/**
 * Typed client cho **danh sách bước + schema tham số có kiểu** của MỘT phiên bản bản ghi
 * (spec `teach-recorded-workflow-e2e` R-3 · R-4 · R-5; hợp đồng
 * `contracts/openapi/agentos-core.yaml` §recordings — `RecordingStepsView`,
 * `RecordingStepListPut/Saved`, `RecordingParamSchema`, `RecordingParamsView`).
 *
 * Ranh giới với `lib/recordingApi.ts` (rules §13.1.3 — không mở đường thứ hai):
 *   • `recordingApi` = thư viện bản ghi của MỘT kỹ năng (`/skills/{id}/recordings/...`),
 *     màn Studio cũ dùng (lưu ĐÁNH SỐ LẠI seq).
 *   • file này = route theo **id bản ghi** (`/recordings/{id}/...`), chạy được cả với bản
 *     ghi tạm của phiên dạy (`skill_id` NULL). Lưu bước giữ **seq GỐC** của mỗi bước —
 *     server đánh số lại, dời `bind`/`check` theo bước, tính lại ranh giới đăng nhập và
 *     điểm gửi, rồi tạo phiên bản `draft` MỚI.
 *
 * Kiểu ở đây là bản sao tay của contract (ui-v2 không import `contracts/generated/ts`);
 * đổi contract ⇒ đổi file này cùng lúc (rules §8.5).
 */
import { ApiError, call } from "@/lib/http";

export type RecordingEffect = "read" | "write";
export type RecordingParamType = "text" | "number" | "integer" | "date" | "datetime" | "enum" | "boolean";
export type RecordingParamMode = "fixed" | "runtime" | "relative" | "iterate";
export type NoiseReason =
  | "repeated_passive" | "duplicate_click" | "click_no_effect" | "after_last_download" | "typed_then_cleared";

export const PARAM_TYPES: RecordingParamType[] = ["text", "number", "integer", "date", "datetime", "enum", "boolean"];
export const PARAM_MODES: RecordingParamMode[] = ["fixed", "runtime", "relative", "iterate"];

/** Một bước đã ghi — object mở (shape của recorder); luôn có `seq`. */
export interface StoredStep {
  seq: number;
  action?: string;
  selectors?: { strategy?: string; value?: string }[];
  value?: string | null;
  url?: string | null;
  description_auto?: string;
  sensitive?: boolean;
  effect?: RecordingEffect;
  submits?: boolean;
  [k: string]: unknown;
}

export interface RecordingStepNoiseHint {
  seq: number;
  reason: NoiseReason;
}

export interface RecordingStepsView {
  recording_id: string;
  skill_id: string | null;
  status: string | null;
  version: number | null;
  effect: RecordingEffect | null;
  session_phase_end: number | null;
  submit_seq: number | null;
  steps: StoredStep[];
  suggestions: RecordingStepNoiseHint[];
}

export interface RecordingStepListSaved {
  recording_id: string;
  parent_recording_id: string;
  version: number;
  status: "draft";
  effect: RecordingEffect | null;
  submit_seq: number | null;
  teach_steps_rebound: number;
  upgrade_proposals: Record<string, unknown>[];
}

export interface RecordingParamRelative {
  relative: string;
}

export interface RecordingParam {
  key: string;
  label: string;
  type: RecordingParamType;
  mode: RecordingParamMode;
  required: boolean;
  format?: string | null;
  enum_values?: string[] | null;
  default?: string | number | boolean | RecordingParamRelative | null;
  min?: number | null;
  max?: number | null;
  bind?: { step_seq: number; field: "value" | "url" } | null;
  check?: { step_seq: number; op: "equals" | "contains" } | null;
}

export type FileKind = "xlsx" | "xls" | "csv" | "pdf" | "json";
export const FILE_KINDS: FileKind[] = ["xlsx", "xls", "csv", "pdf", "json"];

export interface RecordingExpectations {
  file_kind?: FileKind | null;
  required_columns?: string[];
  row_range?: { min?: number | null; max?: number | null } | null;
  account_check?: boolean;
}

export interface RecordingParamSchema {
  schema_version: 2;
  params: RecordingParam[];
  expectations?: RecordingExpectations | null;
}

export interface RecordingParamsView {
  recording_id: string;
  skill_id?: string | null;
  version: number;
  param_schema: RecordingParamSchema;
  param_schema_hash: string;
  updated_at?: string | null;
}

/** Một mục của `422` CodedError (`CodedFieldError`). */
export interface CodedFieldError {
  loc: (string | number)[];
  msg: string;
  type: string;
  key?: string | null;
  reason?: string | null;
}

/**
 * Bóc danh sách lỗi có tên từ một `422` (`{detail: CodedFieldError[]}`). Không phải 422
 * hoặc body không đúng shape ⇒ `[]` (chỗ gọi rơi về `formatApiError`).
 */
export function codedFieldErrors(error: unknown): CodedFieldError[] {
  if (!(error instanceof ApiError) || error.status !== 422) return [];
  try {
    const body = JSON.parse(error.body) as { detail?: unknown };
    if (!Array.isArray(body.detail)) return [];
    return body.detail.filter(
      (item): item is CodedFieldError =>
        !!item && typeof item === "object" && typeof (item as CodedFieldError).type === "string",
    );
  } catch {
    return [];
  }
}

export const NOISE_REASON_LABELS: Record<NoiseReason, string> = {
  repeated_passive: "Cuộn / rê chuột lặp lại",
  duplicate_click: "Bấm trùng",
  click_no_effect: "Bấm không đổi trang",
  after_last_download: "Sau lần tải cuối",
  typed_then_cleared: "Gõ rồi xoá",
};

const enc = encodeURIComponent;

export const recordingStepsApi = {
  getSteps(recordingId: string): Promise<RecordingStepsView> {
    return call(`/recordings/${enc(recordingId)}/steps`);
  },
  /** Thân = các bước GIỮ LẠI theo thứ tự mới, mỗi bước mang `seq` GỐC. */
  putSteps(recordingId: string, steps: StoredStep[]): Promise<RecordingStepListSaved> {
    return call(`/recordings/${enc(recordingId)}/steps`, { method: "PUT", body: { steps } });
  },
  getParams(recordingId: string): Promise<RecordingParamsView> {
    return call(`/recordings/${enc(recordingId)}/params`);
  },
  putParams(recordingId: string, schema: RecordingParamSchema): Promise<RecordingParamsView> {
    return call(`/recordings/${enc(recordingId)}/params`, { method: "PUT", body: schema });
  },
};
