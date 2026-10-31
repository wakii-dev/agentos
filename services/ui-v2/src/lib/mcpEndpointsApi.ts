/**
 * Typed API + nhãn cho bảng **Địa chỉ hệ thống theo môi trường** (quyết định B 2026-10-25).
 *
 * Route `services/api/routes_mcp_endpoints.py` (quyền `mcp.admin`, mọi thao tác ghi có lý do
 * và được ghi kiểm toán `admin.mcp.endpoint_*`). Không prefix `/api` (ingress strip — §5.6).
 * Kiểu khớp field-by-field với `runtime/tools/mcp_endpoints.py` (`_COLS`, `ActiveEndpoint`).
 */
import { call } from "@/lib/http";
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

export type McpEnvironment = "ci" | "uat" | "prod";
export type McpEndpointStatus = "planned" | "ready" | "verified";
/** Vùng của hệ thống (spec mcp-external-gateway): nội bộ, hoặc hãng ngoài qua cổng ngoài. */
export type McpZone = "internal" | "external";

export interface McpEndpointRow {
  server_key: string;
  environment: McpEnvironment;
  base_url: string;
  auth_method: string;
  credential_headers: string[];
  gateway_target: string;
  test_account: string;
  rate_limit: string;
  notes: string;
  /** Môi trường được mượn URL (hệ thống không có môi trường này); `null` = có URL riêng. */
  cross_env_of: McpEnvironment | null;
  zone: McpZone;
  /** Host hãng được phép gọi ra Internet (chỉ vùng ngoài; FQDN chính xác). */
  allowed_hosts: string[];
  status: McpEndpointStatus;
  source: "admin" | "import";
  verified_at: string | null;
  verified_by: string | null;
  updated_by: string;
  created_at: string;
  updated_at: string;
}

export interface McpActiveEndpoint {
  server_key: string;
  environment: McpEnvironment;
  source_environment: McpEnvironment;
  base_url: string;
  auth_method: string;
  credential_headers: string[];
  gateway_target: string;
  status: McpEndpointStatus;
  cross_env: boolean;
}

export interface McpEndpointServer {
  server_key: string;
  environments: Record<McpEnvironment, McpEndpointRow | null>;
  active: McpActiveEndpoint | null;
  /** Lý do không có địa chỉ đang dùng (`no_row`, `planned`, `cross_env_target_missing` …). */
  unresolved: string;
}

export interface McpEndpointList {
  environments: McpEnvironment[];
  auth_methods: string[];
  zones: McpZone[];
  statuses: McpEndpointStatus[];
  /** Môi trường của chính bản triển khai này; `null` khi thiếu cấu hình (kèm lỗi). */
  active_environment: McpEnvironment | null;
  active_environment_error: string;
  servers: McpEndpointServer[];
}

export interface McpEndpointUpdate {
  base_url?: string;
  auth_method?: string;
  credential_headers?: string[];
  gateway_target?: string;
  test_account?: string;
  rate_limit?: string;
  notes?: string;
  /** `""` = bỏ mượn URL. */
  cross_env_of?: string;
  status?: "planned" | "ready";
  zone?: McpZone;
  allowed_hosts?: string[];
  reason: string;
}

const enc = encodeURIComponent;

export const mcpEndpointsApi = {
  list(): Promise<McpEndpointList> {
    return call<McpEndpointList>(`/admin/mcp/endpoints`);
  },
  put(serverKey: string, env: McpEnvironment, body: McpEndpointUpdate): Promise<McpEndpointRow> {
    return call<McpEndpointRow>(`/admin/mcp/endpoints/${enc(serverKey)}/${env}`, { method: "PUT", body });
  },
  verify(serverKey: string, env: McpEnvironment, reason: string): Promise<McpEndpointRow> {
    return call<McpEndpointRow>(`/admin/mcp/endpoints/${enc(serverKey)}/${env}/verify`, {
      method: "POST", body: { reason },
    });
  },
};

export const MCP_ENDPOINTS_KEY = ["admin", "mcp", "endpoints"] as const;

const MSG = defineMessages({
  zoneInternal: { id: "admin.mcp.zone.internal", defaultMessage: "Nội bộ (hệ thống công ty)", description: "Vùng hệ thống: nội bộ công ty" },
  zoneExternal: { id: "admin.mcp.zone.external", defaultMessage: "Hãng ngoài (qua cổng ngoài)", description: "Vùng hệ thống: hãng ngoài, gọi qua cổng ngoài" },
  statusPlanned: { id: "admin.mcp.endpoint-status.planned", defaultMessage: "Chưa đủ thông tin", description: "Trạng thái địa chỉ môi trường: còn thiếu thông tin" },
  statusReady: { id: "admin.mcp.endpoint-status.ready", defaultMessage: "Đã khai, chưa xác minh", description: "Trạng thái địa chỉ môi trường: đã khai, chưa xác minh" },
  statusVerified: { id: "admin.mcp.endpoint-status.verified", defaultMessage: "Đã xác minh", description: "Trạng thái địa chỉ môi trường: đã xác minh" },
  authUnknown: { id: "admin.mcp.auth-method.unknown", defaultMessage: "Chưa rõ", description: "Cách xác thực chưa khai" },
  authPat: { id: "admin.mcp.auth-method.pat", defaultMessage: "Mã truy cập cá nhân (PAT)", description: "Cách xác thực: mã truy cập cá nhân (PAT)" },
  authSso: { id: "admin.mcp.auth-method.sso-passthrough", defaultMessage: "Đăng nhập một lần (chuyển tiếp)", description: "Cách xác thực: chuyển tiếp đăng nhập một lần (SSO)" },
  authService: { id: "admin.mcp.auth-method.service-account", defaultMessage: "Tài khoản dịch vụ", description: "Cách xác thực: tài khoản dịch vụ" },
  authClient: { id: "admin.mcp.auth-method.client-credentials", defaultMessage: "Client credentials", description: "Cách xác thực: OAuth client credentials (giữ tiếng Anh)" },
  authNone: { id: "admin.mcp.auth-method.none", defaultMessage: "Không xác thực", description: "Cách xác thực: không có" },
  unresolvedNoRow: { id: "admin.mcp.unresolved.no-row", defaultMessage: "chưa khai môi trường này", description: "Lý do chưa có địa chỉ đang dùng: chưa khai môi trường (chữ thường, đứng sau dấu —)" },
  unresolvedPlanned: { id: "admin.mcp.unresolved.planned", defaultMessage: "còn thiếu thông tin", description: "Lý do chưa có địa chỉ đang dùng: thiếu thông tin" },
  unresolvedTargetMissing: { id: "admin.mcp.unresolved.cross-env-target-missing", defaultMessage: "môi trường được mượn chưa có URL", description: "Lý do chưa có địa chỉ: môi trường được mượn URL chưa có URL" },
  unresolvedTargetPlanned: { id: "admin.mcp.unresolved.cross-env-target-planned", defaultMessage: "môi trường được mượn còn thiếu thông tin", description: "Lý do chưa có địa chỉ: môi trường được mượn còn thiếu thông tin" },
  unresolvedUnsafe: { id: "admin.mcp.unresolved.unsafe-url", defaultMessage: "URL không an toàn", description: "Lý do chưa có địa chỉ: URL không an toàn" },
});

export const ENV_LABEL: Record<McpEnvironment, string> = { ci: "CI", uat: "UAT", prod: "Production" };

export const ZONE_LABEL: Record<McpZone, MessageDescriptor> = {
  internal: MSG.zoneInternal,
  external: MSG.zoneExternal,
};

/** "a.com, b.com" → ["a.com", "b.com"] (chữ thường, bỏ trùng, bỏ rỗng). */
export function parseHosts(text: string): string[] {
  return [...new Set(text.split(/[\s,]+/).map((h) => h.trim().toLowerCase()).filter(Boolean))];
}

export const ENDPOINT_STATUS_LABEL: Record<McpEndpointStatus, { text: MessageDescriptor; cls: string }> = {
  planned: { text: MSG.statusPlanned, cls: "bg-line-soft text-muted" },
  ready: { text: MSG.statusReady, cls: "bg-status-warn-bg text-status-warn" },
  verified: { text: MSG.statusVerified, cls: "bg-status-ok-bg text-status-ok" },
};

export const AUTH_METHOD_LABEL: Record<string, MessageDescriptor> = {
  "": MSG.authUnknown,
  pat: MSG.authPat,
  sso_passthrough: MSG.authSso,
  service_account: MSG.authService,
  client_credentials: MSG.authClient,
  none: MSG.authNone,
};

export const UNRESOLVED_LABEL: Record<string, MessageDescriptor> = {
  no_row: MSG.unresolvedNoRow,
  planned: MSG.unresolvedPlanned,
  cross_env_target_missing: MSG.unresolvedTargetMissing,
  cross_env_target_planned: MSG.unresolvedTargetPlanned,
  unsafe_url: MSG.unresolvedUnsafe,
};
