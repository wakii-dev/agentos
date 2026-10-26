/**
 * Typed API + nhãn cho bảng **Địa chỉ hệ thống theo môi trường** (quyết định B 2026-10-25).
 *
 * Route `services/api/routes_mcp_endpoints.py` (quyền `mcp.admin`, mọi thao tác ghi có lý do
 * và được ghi kiểm toán `admin.mcp.endpoint_*`). Không prefix `/api` (ingress strip — §5.6).
 * Kiểu khớp field-by-field với `runtime/tools/mcp_endpoints.py` (`_COLS`, `ActiveEndpoint`).
 */
import { call } from "@/lib/http";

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

export const ENV_LABEL: Record<McpEnvironment, string> = { ci: "CI", uat: "UAT", prod: "Production" };

export const ZONE_LABEL: Record<McpZone, string> = {
  internal: "Nội bộ (hệ thống công ty)",
  external: "Hãng ngoài (qua cổng ngoài)",
};

/** "a.com, b.com" → ["a.com", "b.com"] (chữ thường, bỏ trùng, bỏ rỗng). */
export function parseHosts(text: string): string[] {
  return [...new Set(text.split(/[\s,]+/).map((h) => h.trim().toLowerCase()).filter(Boolean))];
}

export const ENDPOINT_STATUS_LABEL: Record<McpEndpointStatus, { text: string; cls: string }> = {
  planned: { text: "Chưa đủ thông tin", cls: "bg-line-soft text-muted" },
  ready: { text: "Đã khai, chưa xác minh", cls: "bg-status-warn-bg text-status-warn" },
  verified: { text: "Đã xác minh", cls: "bg-status-ok-bg text-status-ok" },
};

export const AUTH_METHOD_LABEL: Record<string, string> = {
  "": "Chưa rõ",
  pat: "Mã truy cập cá nhân (PAT)",
  sso_passthrough: "Đăng nhập một lần (chuyển tiếp)",
  service_account: "Tài khoản dịch vụ",
  client_credentials: "Client credentials",
  none: "Không xác thực",
};

export const UNRESOLVED_LABEL: Record<string, string> = {
  no_row: "chưa khai môi trường này",
  planned: "còn thiếu thông tin",
  cross_env_target_missing: "môi trường được mượn chưa có URL",
  cross_env_target_planned: "môi trường được mượn còn thiếu thông tin",
  unsafe_url: "URL không an toàn",
};
