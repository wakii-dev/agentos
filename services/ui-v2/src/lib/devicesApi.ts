/**
 * Typed API + nhãn tiếng Việt cho màn "Thiết bị" (spec `v3-overnight-fe-device` R-2).
 *
 * Cùng quy ước với `lib/workforceApi.ts`: route core đăng ký KHÔNG có tiền tố
 * `/api` (ingress strip — rules §5.6), nên FE gọi `<BASE=/bff/api>` + path. Mọi
 * page/component gọi qua đây (rules §3.7: cấm raw fetch ngoài lib).
 *
 * Shape lấy NGUYÊN từ backend, không thêm field suy diễn:
 *   • `Device`             ← services/api/_devices_shapes.py::DEVICE_FIELDS
 *   • `DevicePairing`      ← routes_devices.py::create_device_pairing (3 field)
 *   • `DeviceGrantsResult` ← routes_device_grants.py::replace_device_grants
 *   • `os_info`            ← apps/cowork/src-tauri/src/device.rs::OsInfo
 *
 * Hai chỗ ranh giới dễ nói sai, nên nói rõ ở đây:
 *   1. **Không có route ĐỌC danh sách thư mục đã cấp.** `PUT .../grants` là
 *      replace-toàn-bộ và `DEVICE_FIELDS` không mang `grants`, nên FE KHÔNG thể
 *      hiện "đang cấp những thư mục nào". Màn Thiết bị phải nói thẳng điều đó
 *      thay vì vẽ một danh sách rỗng mà người dùng hiểu là "chưa cấp gì".
 *   2. **FE không gọi `POST /devices/enroll`.** Enroll cần khoá EdDSA sinh trong
 *      keychain của máy + `proof`; đó là việc của app Cowork (`device.rs`).
 *      Portal chỉ phát deep link và người dùng mở link đó TRÊN máy.
 */
import { ApiError, call, qs } from "@/lib/http";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

// ── Shape ───────────────────────────────────────────────────────────────────

/** Máy tự khai lúc enrol — advisory, server không tin (`OsInfo`). */
export interface DeviceOsInfo {
  os?: string;
  /** Thường là `"unknown"`: host không gọi API riêng từng OS để lấy build. */
  ver?: string;
  arch?: string;
  app_version?: string;
}

export interface Device {
  device_id: string;
  display_name: string;
  user_sub: string | null;
  os_info: DeviceOsInfo | null;
  capabilities: string[] | null;
  /** `registry.STATUS_VALUES` */
  status: string;
  credential_kid: string | null;
  pubkey_fp: string | null;
  last_seen_at: string | null;
  created_at: string | null;
  revoked_at: string | null;
  revoke_reason: string | null;
  /**
   * SERVER tính (`last_seen_at` mới hơn `registry.PRESENCE_TTL_SECONDS` = 60s) —
   * không phải cờ client gửi lên. Đừng tự suy từ `last_seen_at` ở FE: cửa sổ
   * tươi là của backend, hai chỗ tính sẽ lệch.
   */
  online: boolean;
}

/** Trang keyset (cursor) — KHÔNG phải phân trang theo số trang. */
export interface DevicePage {
  items: Device[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface DeviceListParams {
  /** `"tenant"` = toàn đơn vị, cần `devices.manage` (403 nếu thiếu). */
  scope?: "mine" | "tenant";
  status?: string;
  include_revoked?: boolean;
  limit?: number;
  cursor?: string;
}

/** `POST /devices/pairings` — token chỉ tồn tại TRONG `deep_link`, hết sau 10 phút. */
export interface DevicePairing {
  pairing_id: string;
  deep_link: string;
  expires_at: string;
}

/** Một thư mục trong pack (`contracts/schemas/policy-pack.schema.json`). */
export interface DeviceGrant {
  root: string;
  mode: "read" | "read_write";
  patterns?: string[];
  max_bytes?: number;
}

export interface DeviceGrantsResult {
  device_id: string;
  policy_version: number;
  grants: DeviceGrant[];
  /** Pack đi theo `hello`: máy đang nối giữ pack cũ tới khi kết nối lại. */
  applies_on_reconnect: boolean;
}

/** Trần của backend (`routes_device_grants.MAX_GRANTS`) — chặn sớm để khỏi 422. */
export const MAX_GRANTS = 20;

// ── Nhãn (nguồn DUY NHẤT — mọi màn cùng đọc; descriptor, dịch lúc gọi) ──────

const MSG = defineMessages({
  capReplayWeb: { id: "work.devices-api.cap.replay-web", defaultMessage: "Chạy lại thao tác web", description: "Quyền máy replay_web" },
  capRecordWeb: { id: "work.devices-api.cap.record-web", defaultMessage: "Ghi thao tác web", description: "Quyền máy record_web" },
  capFileRead: { id: "work.devices-api.cap.file-read", defaultMessage: "Đọc tệp trong thư mục được cấp", description: "Quyền máy file.read" },
  capFileWrite: { id: "work.devices-api.cap.file-write", defaultMessage: "Ghi tệp trong thư mục được cấp", description: "Quyền máy file.write" },
  capFileUpload: { id: "work.devices-api.cap.file-upload", defaultMessage: "Gửi tệp đã duyệt tới hệ thống công ty", description: "Quyền máy file.upload" },
  capScreen: { id: "work.devices-api.cap.screen", defaultMessage: "Chụp màn hình", description: "Quyền máy screen" },
  capDesktop: { id: "work.devices-api.cap.desktop-action", defaultMessage: "Điều khiển chuột/bàn phím", description: "Quyền máy desktop_action" },
  grantRead: { id: "work.devices-api.grant.read", defaultMessage: "Chỉ đọc", description: "Chế độ thư mục được cấp: chỉ đọc" },
  grantReadWrite: { id: "work.devices-api.grant.read-write", defaultMessage: "Đọc và ghi", description: "Chế độ thư mục được cấp: đọc và ghi" },
  statusPending: { id: "work.devices-api.status.pending", defaultMessage: "Chờ liên kết", description: "Trạng thái máy: chờ liên kết" },
  statusActive: { id: "work.devices-api.status.active", defaultMessage: "Đang dùng", description: "Trạng thái máy: đang dùng" },
  statusRevoked: { id: "work.devices-api.status.revoked", defaultMessage: "Đã thu hồi", description: "Trạng thái máy: đã thu hồi" },
  statusExpired: { id: "work.devices-api.status.expired", defaultMessage: "Hết hiệu lực", description: "Trạng thái máy: hết hiệu lực" },
  errFallback: { id: "work.devices-api.error.fallback", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung của trang Thiết bị khi không có câu riêng" },
  err403: { id: "work.devices-api.error.forbidden", defaultMessage: "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng (IT).", description: "Lỗi 403 trên surface /devices (body không có câu của server)" },
  err404: { id: "work.devices-api.error.not-found", defaultMessage: "Không tìm thấy máy này — có thể đã bị thu hồi hoặc bạn không có quyền xem.", description: "Lỗi 404 trên surface /devices" },
  err503: { id: "work.devices-api.error.unavailable", defaultMessage: "Nền tảng chưa cấu hình xong phần thiết bị — liên hệ quản trị nền tảng.", description: "Lỗi 503 trên surface /devices (chưa cấu hình)" },
});

/** `runtime/devices/capabilities.CAPABILITY_VALUES` — tập ĐÓNG, lạ là lỗi. */
export const CAPABILITY_LABELS: Record<string, MessageDescriptor> = {
  replay_web: MSG.capReplayWeb,
  record_web: MSG.capRecordWeb,
  "file.read": MSG.capFileRead,
  "file.write": MSG.capFileWrite,
  "file.upload": MSG.capFileUpload,
  screen: MSG.capScreen,
  desktop_action: MSG.capDesktop,
};

/** Mặc định khi enrol không khai gì (`DEFAULT_CAPABILITIES`). */
export const DEFAULT_CAPABILITIES = ["record_web", "replay_web"];

export const GRANT_MODE_LABELS: Record<DeviceGrant["mode"], MessageDescriptor> = {
  read: MSG.grantRead,
  read_write: MSG.grantReadWrite,
};

export interface StatusChip {
  text: string;
  /** class nền + chữ theo semantic token (rules §3.7 — cấm raw palette). */
  cls: string;
}

/** `registry.STATUS_VALUES` */
const DEVICE_STATUS: Record<string, { message: MessageDescriptor; cls: string }> = {
  pending: { message: MSG.statusPending, cls: "bg-status-info-bg text-status-info" },
  active: { message: MSG.statusActive, cls: "bg-status-ok-bg text-status-ok" },
  revoked: { message: MSG.statusRevoked, cls: "bg-status-err-bg text-status-err" },
  expired: { message: MSG.statusExpired, cls: "bg-line-soft text-muted" },
};

export function deviceStatusChip(status: string | null | undefined): StatusChip {
  if (!status) return { text: "—", cls: "bg-line-soft text-muted" };
  const def = DEVICE_STATUS[status];
  return def ? { text: t(def.message), cls: def.cls } : { text: status, cls: "bg-line-soft text-muted" };
}

/** Giá trị lạ hiện NGUYÊN VĂN — im lặng bỏ thì người dùng không biết máy được cấp gì. */
export function capabilityLabel(key: string): string {
  const msg = CAPABILITY_LABELS[key];
  return msg ? t(msg) : key;
}

/**
 * `{os, ver, arch}` → một dòng đọc được. Bỏ `ver` khi host khai `"unknown"`
 * (`device.rs` cố tình khai thật thay vì bịa số bản).
 */
export function osLabel(info: DeviceOsInfo | null | undefined): string {
  if (!info) return "—";
  const ver = info.ver && info.ver !== "unknown" ? info.ver : "";
  const parts = [info.os, ver, info.arch].map((p) => (p ?? "").trim()).filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : "—";
}

export function grantModeLabel(mode: string): string {
  const msg = GRANT_MODE_LABELS[mode as DeviceGrant["mode"]];
  return msg ? t(msg) : mode;
}

// ── Lỗi ─────────────────────────────────────────────────────────────────────

/**
 * Thông điệp cho người dùng.
 *
 * Surface `/devices` dùng `HTTPException` nên body là `{"detail": "<chuỗi>"}`
 * (`error_handlers.legacy_http_exception_handler`) — KHÁC envelope canonical
 * `{"detail":{code,detail}}` của `AppException`. Bóc cả hai dạng: backend đã
 * soạn câu tiếng Việt (vd "Máy đã bị thu hồi — hãy liên kết lại máy trước khi
 * cấp quyền."), FE không viết lại luật. (Câu đó chưa có bản EN từ server —
 * xem handoff ui-i18n-en stage 2 work.)
 */
export function deviceErrorMessage(error: unknown, fallback?: string): string {
  const fb = fallback ?? t(MSG.errFallback);
  if (!(error instanceof ApiError)) return fb;
  try {
    const body = JSON.parse(error.body) as { detail?: unknown };
    const detail = body.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
    if (detail && typeof detail === "object") {
      const nested = (detail as { detail?: unknown }).detail;
      if (typeof nested === "string" && nested.trim()) return nested;
    }
  } catch {
    // không phải JSON — dùng mặc định theo status bên dưới
  }
  if (error.status === 403) return t(MSG.err403);
  if (error.status === 404) return t(MSG.err404);
  if (error.status === 503) return t(MSG.err503);
  return fb;
}

// ── Client ──────────────────────────────────────────────────────────────────

export const devicesApi = {
  /** `GET /devices` — trang keyset các máy người gọi được xem. */
  listDevices(params: DeviceListParams = {}): Promise<DevicePage> {
    return call(`/devices${qs({ ...params })}`);
  },

  /**
   * `POST /devices/pairings` — phát deep link liên kết (single-use, 10 phút).
   * Bước enrol sau đó do app Cowork trên máy thực hiện, không phải Portal.
   */
  createPairing(body: { display_name: string; requested_caps?: string[] }): Promise<DevicePairing> {
    return call(`/devices/pairings`, { method: "POST", body });
  },

  /**
   * `PATCH /devices/{id}` với `status="revoked"` — thu hồi máy VÀ huỷ việc đang
   * chờ của nó trong cùng một transaction. Không có đường ngược: mở lại =
   * liên kết mới với khoá mới (ADR-0066 §5).
   */
  revokeDevice(deviceId: string, reason: string): Promise<Device> {
    return call(`/devices/${encodeURIComponent(deviceId)}`, {
      method: "PATCH",
      body: { status: "revoked", reason },
    });
  },

  /**
   * `PUT /devices/{id}/grants` — **THAY THẾ** toàn bộ thư mục máy được chạm.
   * Gửi danh sách rỗng = thu lại hết. Một verb cho cấp/thu hẹp/lấy lại.
   */
  replaceGrants(
    deviceId: string, grants: DeviceGrant[], reason?: string,
  ): Promise<DeviceGrantsResult> {
    return call(`/devices/${encodeURIComponent(deviceId)}/grants`, {
      method: "PUT",
      body: { grants, reason },
    });
  },
};
