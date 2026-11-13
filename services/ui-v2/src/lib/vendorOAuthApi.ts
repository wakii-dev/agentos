/**
 * Typed API cho **Kết nối hãng ngoài** (spec mcp-external-gateway T-8 · R-5 · R-13) và
 * **Hồ sơ hãng** (quản trị, "Kết nối hệ thống").
 *
 * BE: `services/api/routes_vendor_oauth.py` (quyền `mcp.credential.manage`, cùng luật
 * đơn vị `tenant` X1 với "Kết nối của tôi") và `routes_vendor_profiles.py` (quyền
 * `mcp.admin`). Không prefix `/api` (rules §5.6); mọi lời gọi qua `call()` của `lib/http.ts`.
 *
 * Không kiểu nào dưới đây có trường token: token của hãng chỉ đi từ hãng vào vault, qua
 * cổng ngoài — không bao giờ tới trình duyệt. Riêng "token hệ thống" (hãng không có OAuth
 * cho nhà phát triển trực tiếp) chỉ ĐI VÀO một lần (`staticToken`).
 */
import { call, qs } from "@/lib/http";
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

export type VendorConnectMode = "oauth" | "static_token";
export type VendorConnectionStatus = "active" | "expired" | "revoked";

export interface VendorOption {
  server_key: string;
  display_name: string;
  mode: VendorConnectMode;
  account_kinds: string[];
}

export interface VendorConnection {
  id: string;
  tenant_id: string;
  owner_sub: string;
  server_key: string;
  label: string;
  credential_kind: "vendor_oauth";
  account_kind: string;
  /** Mã tài khoản của hãng (id mờ, không phải tên hay số điện thoại). */
  account_ref: string;
  scopes: string[];
  status: VendorConnectionStatus;
  expires_at: string;
  refresh_expires_at: string | null;
  last_refreshed_at: string | null;
  /** Nền tảng tự làm mới token trước khi hết hạn. */
  refreshable: boolean;
  consent_at: string;
  consent_text_version: string;
  created_by: string;
  created_at: string;
  updated_at: string;
  revoked_at: string | null;
  revoked_by: string | null;
}

export interface VendorConnectionList {
  tenant_id: string;
  tenants: string[];
  vendors: VendorOption[];
  items: VendorConnection[];
  max_days: number;
  consent: { version: string; text: string };
}

export interface VendorStaticToken {
  account_ref: string;
  account_kind?: string;
  secret: string;
  /** ISO 8601 có múi giờ. */
  expires_at: string;
  label: string;
  consent_text_version: string;
  tenant?: string;
}

export interface VendorDisconnectResult {
  status: "revoked";
  credential_id: string;
  bindings_revoked: number;
  /** Kết quả thu hồi phía hãng: `revoked` · `unsupported` (hãng không có API thu hồi) · `failed` · … */
  vendor_revoke: string;
}

export interface VendorProfileRow {
  server_key: string;
  kind: "vendor_rest" | "vendor_mcp";
  profile: Record<string, unknown>;
  profile_hash: string;
  version: number;
  status: "active" | "retired";
  source: "admin" | "seed";
  updated_by: string;
  created_at: string;
  updated_at: string;
  retired_at: string | null;
  retired_by: string | null;
}

export interface VendorProfileVersion {
  server_key: string;
  version: number;
  action: "create" | "update" | "retire" | "restore";
  status: "active" | "retired";
  profile_hash: string;
  actor: string;
  reason: string;
  created_at: string;
}

const MSG = defineMessages({
  denied: { id: "work.connections-api.callback.denied", defaultMessage: "Bạn đã huỷ hoặc hãng từ chối cấp quyền — chưa có kết nối nào được tạo.", description: "Kết quả OAuth: người dùng huỷ hoặc hãng từ chối" },
  invalidState: { id: "work.connections-api.callback.invalid-state", defaultMessage: "Phiên kết nối không hợp lệ hoặc đã hết hạn — hãy bấm \"Kết nối\" lại.", description: "Kết quả OAuth: state không hợp lệ/hết hạn (nhắc nút Kết nối)" },
});

/** Câu cho người dùng sau khi hãng chuyển trình duyệt về Portal (`?outcome=`) — descriptor, dịch lúc hiển thị. */
export const CALLBACK_OUTCOME_LABEL: Record<string, MessageDescriptor> = {
  denied: MSG.denied,
  invalid_state: MSG.invalidState,
};

const enc = encodeURIComponent;
const tq = (tenant?: string) => qs({ tenant });

export const vendorOAuthApi = {
  list(tenant?: string): Promise<VendorConnectionList> {
    return call<VendorConnectionList>(`/integrations/vendor-oauth${tq(tenant)}`);
  },
  start(serverKey: string, body: { consent_text_version: string; label: string; tenant?: string }):
    Promise<{ authorize_url: string; expires_in: number }> {
    return call(`/integrations/vendor-oauth/${enc(serverKey)}/start`, { method: "POST", body });
  },
  complete(serverKey: string, state: string): Promise<{ server_key: string; connected: VendorConnection[] }> {
    return call(`/integrations/vendor-oauth/${enc(serverKey)}/complete`, { method: "POST", body: { state } });
  },
  staticToken(serverKey: string, body: VendorStaticToken): Promise<VendorConnection> {
    return call<VendorConnection>(`/integrations/vendor-oauth/${enc(serverKey)}/static-token`, { method: "POST", body });
  },
  disconnect(id: string, tenant?: string): Promise<VendorDisconnectResult> {
    return call<VendorDisconnectResult>(`/integrations/vendor-oauth/connections/${enc(id)}${tq(tenant)}`, { method: "DELETE" });
  },
  profiles(): Promise<{ kinds: string[]; statuses: string[]; items: VendorProfileRow[] }> {
    return call(`/admin/vendor-profiles`);
  },
  versions(serverKey: string): Promise<{ server_key: string; versions: VendorProfileVersion[] }> {
    return call(`/admin/vendor-profiles/${enc(serverKey)}/versions`);
  },
  putProfile(serverKey: string, profile: Record<string, unknown>, reason: string): Promise<VendorProfileRow & { changed: boolean }> {
    return call(`/admin/vendor-profiles/${enc(serverKey)}`, { method: "PUT", body: { profile, reason } });
  },
  retire(serverKey: string, reason: string): Promise<VendorProfileRow> {
    return call(`/admin/vendor-profiles/${enc(serverKey)}/retire`, { method: "POST", body: { reason } });
  },
  restore(serverKey: string, reason: string): Promise<VendorProfileRow> {
    return call(`/admin/vendor-profiles/${enc(serverKey)}/restore`, { method: "POST", body: { reason } });
  },
};

export const vendorKeys = {
  all: ["vendor-oauth"] as const,
  mine: (tenant = "") => ["vendor-oauth", "mine", tenant] as const,
  profiles: ["admin", "vendor-profiles"] as const,
  versions: (key: string) => ["admin", "vendor-profiles", key, "versions"] as const,
};
