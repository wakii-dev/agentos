/**
 * Kích hoạt bị GIỮ LẠI ở trạng thái "đã kiểm" (GitLab #1585, rules G0 inv. 4).
 *
 * `POST /teach/{id}/activate` của một quy trình có bước gọi hệ thống bằng kết nối của chủ
 * sở hữu (`skill_owner_secret`) mà chưa gắn kết nối ⇒ server KHÔNG xoá gì: quy trình được
 * lưu ở `tested` (có chủ, lịch tắt) và trả 409 problem+json kèm `workflow_id` + `missing[]`.
 * Bước Kích hoạt hiện khung "Kết nối hệ thống" (`WorkflowConnectionsPanel`) trên CHÍNH quy
 * trình đó; gắn xong ⇒ "Phát hành" = `POST /workflows/{id}/publish` (cửa phát hành duy nhất),
 * lịch tự chạy thì bật lại bằng `PUT /workflows/{id}/schedule` `{schedule_mode: "auto"}`.
 *
 * Phiên mở lại vẫn thấy trạng thái này: bản nháp mang `activation_pending` (server ghi).
 */
import { ApiError, call } from "@/lib/http";
import type { TeachDraft } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

/** Một lượt dùng kỹ năng chưa sẵn sàng kết nối (danh sách `missing` của server). */
export interface MissingConnection {
  usage_id: string;
  server_key: string;
  skill_id: string | null;
  reason: string;
  message: string;
}

/** Quy trình đã lưu ở `tested`, chờ gắn kết nối rồi phát hành. */
export interface HeldActivation {
  workflowId: string;
  reason: string;
  /** Câu tiếng Việt cho người dùng (nêu kỹ năng + hệ thống). */
  message: string;
  missing: MissingConnection[];
  scheduleMode: "manual" | "auto";
}

/** Dạng `activation_pending` trên bản nháp phiên (`GET /v2/setup/teach/{id}`). */
interface PendingWire {
  workflow_id?: string;
  reason?: string;
  schedule_mode?: string;
  missing?: MissingConnection[];
}

const HELD_MESSAGE = defineMessages({
  held: { id: "teach.teach-activation-api.held", defaultMessage: "Đã lưu quy trình nhưng chưa phát hành — cần gắn kết nối hệ thống cho các bước dưới đây.", description: "Kích hoạt bị giữ: quy trình đã lưu, thiếu kết nối hệ thống" },
}).held;

function mode(value: unknown): "manual" | "auto" {
  return value === "auto" ? "auto" : "manual";
}

/** 409 của cửa kích hoạt mang `workflow_id` ⇒ quy trình đã được giữ lại; khác ⇒ `null`. */
export function heldActivationOf(error: unknown, scheduleMode: "manual" | "auto"): HeldActivation | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  let body: Record<string, unknown>;
  try {
    body = JSON.parse(error.body) as Record<string, unknown>;
  } catch {
    return null;
  }
  const workflowId = typeof body.workflow_id === "string" ? body.workflow_id : "";
  if (!workflowId) return null;
  return {
    workflowId,
    reason: String(body.reason ?? ""),
    message: typeof body.detail === "string" && body.detail ? body.detail : t(HELD_MESSAGE),
    missing: Array.isArray(body.missing) ? (body.missing as MissingConnection[]) : [],
    scheduleMode,
  };
}

/** Trạng thái giữ lại đọc từ bản nháp (mở lại phiên); phiên đã kích hoạt ⇒ `null`. */
export function heldActivationFromDraft(draft: TeachDraft | null): HeldActivation | null {
  if (!draft || draft.activation) return null;
  const pending = (draft as TeachDraft & { activation_pending?: PendingWire | null }).activation_pending;
  if (!pending?.workflow_id) return null;
  return {
    workflowId: pending.workflow_id,
    reason: pending.reason ?? "",
    message: t(HELD_MESSAGE),
    missing: Array.isArray(pending.missing) ? pending.missing : [],
    scheduleMode: mode(pending.schedule_mode),
  };
}

export const teachActivationApi = {
  /** Phát hành quy trình đang giữ; lịch tự chạy ⇒ bật lại lịch (đã lưu, đang tắt). */
  async publishHeld(held: HeldActivation): Promise<void> {
    const id = encodeURIComponent(held.workflowId);
    await call(`/workflows/${id}/publish`, { method: "POST" });
    if (held.scheduleMode === "auto") {
      await call(`/workflows/${id}/schedule`, { method: "PUT", body: { schedule_mode: "auto" } });
    }
  },
};
