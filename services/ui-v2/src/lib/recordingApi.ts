/**
 * Typed API cho **thư viện bản ghi** của một kỹ năng (parity v2 recording studio /
 * review / edit).
 *
 * Ranh giới với `lib/api.ts` (KHÔNG mở đường thứ hai — rules §13.1.3):
 *   • ghi hình + chạy thử + đọc 1 bản ghi đã có sẵn ở `api.recording*`
 *     (`/v2/setup/skills/...`, có reshape của BFF) ⇒ màn studio/review dùng NGUYÊN
 *     những hàm đó qua component `components/wizard/RecordingStudio|RecordingReview`.
 *   • file này CHỈ thêm phần `lib/api.ts` chưa có: liệt kê bản ghi, danh sách phiên
 *     bản, so sánh, quay về bản cũ, và lưu bước **có đọc response**.
 *
 * Vì sao `updateRecording` không dùng `api.recordingUpdateSteps`: hàm đó trả `void`
 * nên làm MẤT `copy_on_write` + `recording_id` MỚI mà backend trả về. Bản ghi đang
 * `active` không bị sửa tại chỗ (`routes_recording_versions.py::recording_update`):
 * steps được snapshot và một bản `draft` MỚI được tạo. Nếu FE vẫn giữ id cũ thì lần
 * lưu sau sẽ ghi vào hàng đã đóng băng mà ca làm đang replay — đúng loại silent-wrong
 * rules §0 cấm. Màn `/edit` vì thế đi theo `recording_id` trong response.
 *
 * Route core đăng ký trần dưới prefix `/skills` (ingress strip `/api` — rules §5.6)
 * ⇒ FE gọi `<BASE=/bff/api>` + `/skills/...`. Quyền: `recording.manage`.
 */
import { ApiError, call, isPermissionDenied, NO_PERMISSION_MESSAGE, qs } from "@/lib/http";
import type { RecordingStep } from "@/lib/types";

/** Một dòng trong danh sách bản ghi (`GET /skills/{id}/recordings` — mảng PHẲNG). */
export interface RecordingSummary {
  id: string;
  version: number;
  status: string;
  recorded_at: string | null;
  recorded_by: string | null;
  step_count: number | null;
}

/** Một dòng phiên bản (`/versions`) — thêm `parent_recording_id` so với danh sách trên. */
export interface RecordingVersion extends RecordingSummary {
  parent_recording_id: string | null;
}

/**
 * Kết quả lưu bước. `copy_on_write=true` ⇒ `recording_id` là bản **MỚI** (draft),
 * `parent_recording_id` là bản vừa bị snapshot.
 */
export interface RecordingUpdateResult {
  ok?: boolean;
  copy_on_write?: boolean;
  recording_id?: string;
  version?: number;
  parent_recording_id?: string;
  status?: string;
}

export interface RecordingStepChange {
  seq: number;
  field: string;
  old: unknown;
  new: unknown;
}

/** `services/runtime/recording_diff.py::diff_steps`. */
export interface RecordingDiff {
  added: RecordingStep[];
  removed: RecordingStep[];
  changed: RecordingStepChange[];
}

export interface RecordingRollbackResult {
  ok?: boolean;
  recording_id: string;
  status: string;
  version: number | null;
  upgrade_proposals?: unknown[];
  dependents_notified?: number;
}

export const RECORDING_STATUS_LABELS: Record<string, { text: string; cls: string }> = {
  active: { text: "Đang dùng", cls: "bg-status-ok-bg text-status-ok" },
  draft: { text: "Bản nháp", cls: "bg-status-info-bg text-status-info" },
  archived: { text: "Đã lưu trữ", cls: "bg-line-soft text-muted" },
  recording: { text: "Đang ghi", cls: "bg-status-warn-bg text-status-warn" },
  failed: { text: "Lỗi", cls: "bg-status-err-bg text-status-err" },
};

export function recordingStatusLabel(status: string | null | undefined): { text: string; cls: string } {
  if (!status) return { text: "—", cls: "bg-line-soft text-muted" };
  return RECORDING_STATUS_LABELS[status] ?? { text: status, cls: "bg-line-soft text-muted" };
}

/** Nhãn thao tác đã ghi — giữ nguyên key của engine, chỉ dịch phần hiển thị. */
export const STEP_ACTION_LABELS: Record<string, string> = {
  click: "Bấm",
  type: "Nhập chữ",
  fill: "Nhập chữ",
  select: "Chọn trong danh sách",
  navigate: "Mở trang",
  goto: "Mở trang",
  scroll: "Cuộn trang",
  wait: "Chờ",
  download: "Tải tệp",
  press: "Bấm phím",
  paste: "Dán",
};

export function stepActionLabel(action: string | null | undefined): string {
  if (!action) return "—";
  return STEP_ACTION_LABELS[action] ?? action;
}

export function recordingErrorMessage(error: unknown, fallback = "Không thực hiện được — vui lòng thử lại."): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.status === 400) return "Không có gì để lưu (chưa thay đổi bước nào).";
  if (isPermissionDenied(error)) return NO_PERMISSION_MESSAGE;
  if (error.status === 403) return "Bạn chưa được cấp quyền quản lý bản ghi (recording.manage).";
  if (error.status === 404) return "Không tìm thấy bản ghi này cho kỹ năng đang mở.";
  return fallback;
}

/** Tham số động trong bước ghi, dạng `{{runtime.<key>}}`. */
export const RUNTIME_PARAM_PREFIX = "runtime.";

/** Bọc một giá trị thành placeholder runtime (dùng khi gán "Từ ngày"/"Đến ngày"). */
export function runtimePlaceholder(key: string): string {
  return `{{${RUNTIME_PARAM_PREFIX}${key}}}`;
}

/** Trả về tên tham số runtime nếu `value` là một placeholder, ngược lại `null`. */
export function runtimeParamOf(value: string | null | undefined): string | null {
  if (!value) return null;
  const m = /^\{\{\s*runtime\.([^}\s]+)\s*\}\}$/.exec(value);
  return m ? m[1] : null;
}

export const recordingApi = {
  list(skillId: string): Promise<RecordingSummary[]> {
    return call(`/skills/${encodeURIComponent(skillId)}/recordings`);
  },

  versions(skillId: string, recordingId: string): Promise<RecordingVersion[]> {
    return call(`/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/versions`);
  },

  diff(skillId: string, recordingId: string, compareTo: string): Promise<RecordingDiff> {
    return call(
      `/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/diff${qs({ compare_to: compareTo })}`,
    );
  },

  rollback(skillId: string, recordingId: string): Promise<RecordingRollbackResult> {
    return call(`/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/rollback`, {
      method: "POST",
    });
  },

  /** Lưu bước / mốc kết thúc đăng nhập. Caller PHẢI đi theo `recording_id` trả về. */
  updateRecording(
    skillId: string,
    recordingId: string,
    body: { recorded_steps?: RecordingStep[]; session_phase_end?: number },
  ): Promise<RecordingUpdateResult> {
    return call(`/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}`, {
      method: "PUT",
      body,
    });
  },
};
