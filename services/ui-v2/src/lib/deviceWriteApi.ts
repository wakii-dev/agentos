/**
 * Typed API + nhãn tiếng Việt cho **xác nhận gửi biểu mẫu trên máy** (spec
 * mcp-enablement R-13, B 2026-10-21).
 *
 * Một bước gửi biểu mẫu chạy trên máy người dùng ở L3 (vượt trần L2 của policy
 * pack): máy điền xong thì DỪNG trước nút gửi và hỏi. Mỗi lần hỏi là một
 * `DeviceWriteConfirmation`; người dùng Xác nhận / Huỷ ở Portal (trang Phiếu
 * duyệt) hoặc Cowork. "Tự duyệt các lần sau" tạo `DeviceStandingApproval`, xem
 * và thu hồi ở trang Thiết bị.
 *
 * Cùng quy ước với `lib/devicesApi.ts`: route core KHÔNG prefix `/api` (ingress
 * strip — rules §5.6), gọi qua `call()` của `lib/http.ts`. Module riêng (mỗi bề
 * mặt một client, như `mcpAdminApi`) để `devicesApi.ts` không phình.
 *
 * Kiểu dữ liệu khớp field-by-field với `contracts/openapi/agentos-core.yaml`
 * (`DeviceWriteFormSummary`, `DeviceWriteConfirmation{,List,Decision}`,
 * `DeviceStandingApproval{,List,Revoke}`). Lỗi bóc bằng `deviceErrorMessage`
 * dùng chung của surface `/devices` (một bộ bóc, không chép).
 */
import { call, qs } from "@/lib/http";

// ── Shape ───────────────────────────────────────────────────────────────────

export interface DeviceWriteFormField {
  seq: number;
  label: string;
  /** `null` khi ô nhạy cảm — server không bao giờ gửi giá trị thật. */
  value: string | null;
  sensitive: boolean;
}

/** Mirror `edge-job.schema.json#/$defs/EdgeJobFormSummary`. */
export interface DeviceWriteFormSummary {
  workflow_id?: string | null;
  workflow_name: string;
  step_name: string;
  origin: string;
  page_url?: string | null;
  fields: DeviceWriteFormField[];
}

export type WriteConfirmationStatus =
  | "pending" | "confirmed" | "cancelled" | "expired" | "auto_approved" | "refused";
export type WriteConfirmationMode = "manual" | "standing";

export interface DeviceWriteConfirmation {
  confirmation_id: string;
  job_id: string;
  run_id: string;
  step_id: string;
  device_id: string;
  device_name?: string | null;
  user_sub: string;
  workflow_id?: string | null;
  level: number;
  status: WriteConfirmationStatus;
  mode: WriteConfirmationMode;
  standing_id?: string | null;
  summary: DeviceWriteFormSummary;
  summary_hash: string;
  decided_by?: string | null;
  decided_at?: string | null;
  reason?: string | null;
  expires_at: string;
  created_at: string;
  /** Tenant có cho tạo duyệt thường trực từ lần xác nhận này không. */
  standing_allowed: boolean;
}

export interface DeviceWriteConfirmationList {
  items: DeviceWriteConfirmation[];
}

export interface DeviceWriteConfirmationDecision {
  decision: "confirm" | "cancel";
  /** "Tự duyệt các lần sau cho quy trình này" — chỉ đi cùng `confirm`. */
  standing?: boolean;
  reason?: string | null;
}

export type StandingApprovalStatus = "active" | "revoked" | "invalidated";

export interface DeviceStandingApproval {
  standing_id: string;
  workflow_id: string;
  workflow_name?: string | null;
  step_id: string;
  step_name?: string | null;
  user_sub: string;
  device_id: string;
  device_name?: string | null;
  status: StandingApprovalStatus;
  created_from?: string | null;
  created_by: string;
  created_at: string;
  ended_by?: string | null;
  ended_at?: string | null;
  end_reason?: string | null;
  last_used_at?: string | null;
}

export interface DeviceStandingApprovalList {
  items: DeviceStandingApproval[];
  /** Cờ tenant `devices.standing_approval_enabled` — tắt ⇒ duyệt thường trực không được áp. */
  standing_enabled: boolean;
}

export type DeviceWriteScope = "mine" | "tenant";

/** Lý do thu hồi tối thiểu backend nhận (`DeviceStandingApprovalRevoke.reason` minLength). */
export const MIN_REVOKE_REASON = 5;

/** Máy đang chờ người quyết ⇒ làm mới thường xuyên (ms). */
export const PENDING_REFRESH_MS = 5000;

const enc = encodeURIComponent;

// ── Client ──────────────────────────────────────────────────────────────────

export const deviceWriteApi = {
  /** `GET /devices/write-confirmations` — mặc định chỉ các lần đang chờ của máy mình. */
  listConfirmations(
    params: { status?: "pending" | "all"; scope?: DeviceWriteScope } = {},
  ): Promise<DeviceWriteConfirmationList> {
    return call(`/devices/write-confirmations${qs({ ...params })}`);
  },
  /** `POST …/{id}/decide` — chỉ chủ máy quyết; 409 khi phiếu không còn chờ. */
  decide(confirmationId: string, body: DeviceWriteConfirmationDecision): Promise<DeviceWriteConfirmation> {
    return call(`/devices/write-confirmations/${enc(confirmationId)}/decide`, { method: "POST", body });
  },
  /** `GET /devices/standing-approvals` — kèm `standing_enabled` (cờ tenant). */
  listStanding(
    params: { status?: "active" | "all"; scope?: DeviceWriteScope } = {},
  ): Promise<DeviceStandingApprovalList> {
    return call(`/devices/standing-approvals${qs({ ...params })}`);
  },
  /** `POST …/{id}/revoke` — mềm (đổi status, giữ dòng); lần chạy sau hỏi lại. */
  revokeStanding(standingId: string, reason: string): Promise<DeviceStandingApproval> {
    return call(`/devices/standing-approvals/${enc(standingId)}/revoke`, {
      method: "POST", body: { reason },
    });
  },
};

// ── Nhãn tiếng Việt (nguồn DUY NHẤT cho R-13) ───────────────────────────────

export interface StatusChip {
  text: string;
  /** Semantic token (rules §3.7 — cấm raw palette). */
  cls: string;
}

const MUTED = "bg-line-soft text-muted";

export const CONFIRMATION_STATUS: Record<WriteConfirmationStatus, StatusChip> = {
  pending: { text: "Đang chờ bạn xác nhận", cls: "bg-status-warn-bg text-status-warn" },
  confirmed: { text: "Đã xác nhận", cls: "bg-status-ok-bg text-status-ok" },
  cancelled: { text: "Đã huỷ", cls: "bg-status-err-bg text-status-err" },
  expired: { text: "Hết giờ — không gửi", cls: MUTED },
  auto_approved: { text: "Tự duyệt", cls: "bg-status-info-bg text-status-info" },
  refused: { text: "Bị từ chối — không gửi", cls: "bg-status-err-bg text-status-err" },
};

export const CONFIRMATION_MODE_LABEL: Record<WriteConfirmationMode, string> = {
  manual: "Người dùng xác nhận",
  standing: "Theo tự duyệt",
};

export const STANDING_STATUS: Record<StandingApprovalStatus, StatusChip> = {
  active: { text: "Đang áp dụng", cls: "bg-status-ok-bg text-status-ok" },
  revoked: { text: "Đã thu hồi", cls: MUTED },
  invalidated: { text: "Mất hiệu lực (quy trình đã đổi)", cls: MUTED },
};

/** Giá trị lạ hiện NGUYÊN VĂN — im lặng bỏ thì người dùng không biết trạng thái thật. */
export function confirmationStatusChip(status: string): StatusChip {
  return CONFIRMATION_STATUS[status as WriteConfirmationStatus] ?? { text: status, cls: MUTED };
}

export function standingStatusChip(status: string): StatusChip {
  return STANDING_STATUS[status as StandingApprovalStatus] ?? { text: status, cls: MUTED };
}

/** Chữ hiện thay giá trị ô nhạy cảm (server đã gửi `null`). */
export const SENSITIVE_MASK = "•••• (ẩn)";

/** Giá trị một ô để hiện: ô nhạy cảm luôn che, ô rỗng hiện "(để trống)". */
export function fieldDisplayValue(field: DeviceWriteFormField): string {
  // A null value is withheld, never "empty" — same rule as Cowork (review Pass 2).
  if (field.sensitive || field.value == null) return SENSITIVE_MASK;
  return field.value === "" ? "(để trống)" : field.value;
}
