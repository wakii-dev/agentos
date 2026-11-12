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
import { ApiError, call, isPermissionDenied, noPermissionMessage, qs } from "@/lib/http";
import type { RecordingStep } from "@/lib/types";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  statusActive: { id: "teach.recording-api.status-active", defaultMessage: "Đang dùng", description: "Trạng thái thao tác đã dạy: đang dùng" },
  statusDraft: { id: "teach.recording-api.status-draft", defaultMessage: "Bản nháp", description: "Trạng thái: bản nháp" },
  statusArchived: { id: "teach.recording-api.status-archived", defaultMessage: "Đã lưu trữ", description: "Trạng thái: đã lưu trữ" },
  statusRecording: { id: "teach.recording-api.status-recording", defaultMessage: "Đang ghi", description: "Trạng thái: đang ghi thao tác" },
  statusFailed: { id: "teach.recording-api.status-failed", defaultMessage: "Lỗi", description: "Trạng thái: lỗi" },
  actClick: { id: "teach.recording-api.action-click", defaultMessage: "Bấm", description: "Loại thao tác đã ghi: bấm chuột" },
  actType: { id: "teach.recording-api.action-type", defaultMessage: "Nhập chữ", description: "Loại thao tác đã ghi: nhập chữ" },
  actSelect: { id: "teach.recording-api.action-select", defaultMessage: "Chọn trong danh sách", description: "Loại thao tác đã ghi: chọn trong danh sách" },
  actNavigate: { id: "teach.recording-api.action-navigate", defaultMessage: "Mở trang", description: "Loại thao tác đã ghi: mở trang" },
  actScroll: { id: "teach.recording-api.action-scroll", defaultMessage: "Cuộn trang", description: "Loại thao tác đã ghi: cuộn trang" },
  actWait: { id: "teach.recording-api.action-wait", defaultMessage: "Chờ", description: "Loại thao tác đã ghi: chờ" },
  actDownload: { id: "teach.recording-api.action-download", defaultMessage: "Tải tệp", description: "Loại thao tác đã ghi: tải tệp" },
  actPress: { id: "teach.recording-api.action-press", defaultMessage: "Bấm phím", description: "Loại thao tác đã ghi: bấm phím" },
  actPaste: { id: "teach.recording-api.action-paste", defaultMessage: "Dán", description: "Loại thao tác đã ghi: dán" },
  actScreenshot: { id: "teach.recording-api.action-screenshot", defaultMessage: "Chụp ảnh", description: "Loại bước: chụp ảnh trang web làm bằng chứng (chèn trong màn sửa bước)" },
  errFallback: { id: "teach.recording-api.error-fallback", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung khi thao tác với thư viện bản ghi" },
  err400: { id: "teach.recording-api.error-nothing-to-save", defaultMessage: "Không có gì để lưu (chưa thay đổi bước nào).", description: "Lỗi 400: chưa thay đổi bước nào" },
  err403: { id: "teach.recording-api.error-forbidden", defaultMessage: "Bạn chưa được cấp quyền quản lý bản ghi (recording.manage).", description: "Lỗi 403: thiếu quyền recording.manage" },
  err404: { id: "teach.recording-api.error-not-found", defaultMessage: "Không tìm thấy bản ghi này cho kỹ năng đang mở.", description: "Lỗi 404: không tìm thấy bản ghi" },
});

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

/** Nhãn trạng thái — giữ descriptor, dịch lúc gọi `recordingStatusLabel`. */
export const RECORDING_STATUS_LABELS: Record<string, { message: MessageDescriptor; cls: string }> = {
  active: { message: MSG.statusActive, cls: "bg-status-ok-bg text-status-ok" },
  draft: { message: MSG.statusDraft, cls: "bg-status-info-bg text-status-info" },
  archived: { message: MSG.statusArchived, cls: "bg-line-soft text-muted" },
  recording: { message: MSG.statusRecording, cls: "bg-status-warn-bg text-status-warn" },
  failed: { message: MSG.statusFailed, cls: "bg-status-err-bg text-status-err" },
};

export function recordingStatusLabel(status: string | null | undefined): { text: string; cls: string } {
  if (!status) return { text: "—", cls: "bg-line-soft text-muted" };
  const known = RECORDING_STATUS_LABELS[status];
  return known ? { text: t(known.message), cls: known.cls } : { text: status, cls: "bg-line-soft text-muted" };
}

/** Nhãn thao tác đã ghi — giữ nguyên key của engine, chỉ dịch phần hiển thị. */
export const STEP_ACTION_LABELS: Record<string, MessageDescriptor> = {
  click: MSG.actClick,
  type: MSG.actType,
  fill: MSG.actType,
  select: MSG.actSelect,
  navigate: MSG.actNavigate,
  goto: MSG.actNavigate,
  scroll: MSG.actScroll,
  wait: MSG.actWait,
  download: MSG.actDownload,
  press: MSG.actPress,
  paste: MSG.actPaste,
  screenshot: MSG.actScreenshot,
};

/**
 * Bước `screenshot` (spec recording-screenshot-evidence R-1; schema
 * `services/runtime/skill_types/_schemas.py::RECORDED_STEP_SCHEMA`). Chỉ màn sửa bước
 * chèn bước này (trình ghi không ghi ra); chỉ trình duyệt phía server chạy nó — Cowork
 * từ chối bản ghi có bước chụp (R-9).
 */
export const SCREENSHOT_ACTION = "screenshot";
export type ScreenshotScope = "viewport" | "full_page" | "element";
export const SCREENSHOT_SCOPES: ScreenshotScope[] = ["full_page", "viewport", "element"];
/** `scope` vắng ⇒ chụp cả trang (OQ-5) — cũng là giá trị editor đề xuất. */
export const SCREENSHOT_DEFAULT_SCOPE: ScreenshotScope = "full_page";
/** `name`: tên ảnh (tệp `<name>.png`), duy nhất trong một bản ghi. */
export const SCREENSHOT_NAME_PATTERN = /^[a-z][a-z0-9-]{0,62}$/;

/** Field riêng của bước `screenshot`; `selectors` (bắt buộc khi `element`) dùng field chung. */
export interface ScreenshotFields {
  name?: string;
  scope?: ScreenshotScope;
  /** Vùng bị che bằng khối đặc — danh sách dấu nhận biết, cùng shape `selectors`. */
  mask?: { strategy: string; value: string }[];
}

export function stepActionLabel(action: string | null | undefined): string {
  if (!action) return "—";
  const known = STEP_ACTION_LABELS[action];
  return known ? t(known) : action;
}

export function recordingErrorMessage(error: unknown, fallback?: string): string {
  const otherwise = fallback ?? t(MSG.errFallback);
  if (!(error instanceof ApiError)) return otherwise;
  if (error.status === 400) return t(MSG.err400);
  if (isPermissionDenied(error)) return noPermissionMessage();
  if (error.status === 403) return t(MSG.err403);
  if (error.status === 404) return t(MSG.err404);
  return otherwise;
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
