/**
 * Typed API + nhãn tiếng Việt cho màn **Kết nối hệ thống** (spec mcp-enablement R-12).
 *
 * Bề mặt quản trị danh mục công cụ MCP — route `services/api/routes_mcp_servers.py`
 * (quyền `mcp.admin`, mọi thao tác ghi đều có lý do và được ghi kiểm toán). Cùng
 * quy ước với `lib/adminApi.ts`: route đăng ký THẲNG trên API app, không prefix
 * `/api` (ingress strip — rules §5.6), gọi qua `call()` của `lib/http.ts`.
 *
 * Module riêng thay vì nhét vào `lib/api.ts` vì cùng mẫu với `adminApi`/`guardApi`
 * (mỗi bề mặt một client) và để `api.ts` không vượt ngân sách 500 dòng (rules §6.2).
 *
 * Kiểu dữ liệu khớp field-by-field với `contracts/openapi/agentos-core.yaml`
 * (`McpServerList`, `McpServer`, `McpTool`, `McpToolOverride`, `McpRefreshReport`,
 * `McpAllowTools`, `McpServer{Create,Update}Request`).
 */
import { call, qs } from "@/lib/http";

export type McpEffects = "read" | "write";
export type McpLevel = "L0" | "L1" | "L2" | "L3" | "L4" | "L5";
export type McpTokenStrategy = "user" | "client_credentials" | "skill_owner_secret";
export type McpLabelSource = "seed" | "annotation" | "default" | "admin";

export const MCP_LEVELS: McpLevel[] = ["L0", "L1", "L2", "L3", "L4", "L5"];

export interface McpToolOverride {
  effects: McpEffects | null;
  delegation_level: McpLevel | null;
  reason: string | null;
  by: string | null;
  at: string | null;
}

export interface McpTool {
  /** Khoá danh mục `mcp:<server>.<tool>`. */
  name: string;
  server_key: string;
  tool_name: string;
  description: string;
  effects: McpEffects;
  delegation_level: McpLevel;
  enabled: boolean;
  source: "seed" | "gateway";
  label_source: McpLabelSource;
  upstream_effects: McpEffects | null;
  annotations: Record<string, unknown> | null;
  override: McpToolOverride | null;
  last_seen_at: string | null;
}

export interface McpServer {
  server_key: string;
  display_name: string;
  enabled: boolean;
  source: "seed" | "gateway";
  base_url: string;
  timeout_s: number;
  token_strategy: McpTokenStrategy;
  /** Tên header nhận mã truy cập cá nhân (chỉ có nghĩa với `skill_owner_secret`). */
  credential_headers: string[];
  /** `null` = không giới hạn (theo danh mục); mảng = chỉ các tool này; `[]` = chặn hết. */
  allow_tools: string[] | null;
  tools: McpTool[];
  /** `"aegis"` ⇒ gọi qua cổng AI của công ty; `base_url` do aegis cấp và bị khoá (spec mcp-aegis-inside R-8). */
  transport?: "aegis" | null;
}

/** Luật header do server công bố (`mcp_credentials_resolve.credential_header_rules`). */
export interface McpCredentialHeaderRules {
  pattern: string;
  reserved: string[];
  max: number;
}

export interface McpServerList {
  tenant_id: string;
  gateway: { configured: boolean; transport: "gateway" | "legacy_http" };
  credential_header_rules: McpCredentialHeaderRules;
  servers: McpServer[];
}

export interface McpRefreshReport {
  tenant_id: string;
  seen: number;
  upserted: string[];
  disabled: string[];
  skipped: { name: string; reason: string }[];
  /** Write tools the upstream now marks read-only — kept write until an admin decides. */
  label_drift: string[];
  /** Máy chủ aegis không lấy được `tools/list` — báo riêng, các máy chủ khác vẫn được làm mới. */
  per_server_errors: { server_key: string; reason: string; error: string }[];
}

export interface McpServerCreate {
  tenant_id: string;
  server_key: string;
  display_name: string;
  base_url: string;
  token_strategy: McpTokenStrategy;
  timeout_s: number;
  credential_headers: string[];
  reason: string;
}

export interface McpServerUpdate {
  tenant_id: string;
  display_name?: string;
  base_url?: string;
  token_strategy?: McpTokenStrategy;
  timeout_s?: number;
  enabled?: boolean;
  credential_headers?: string[];
  reason: string;
}

export interface McpToolLabelUpdate {
  tenant_id: string;
  effects?: McpEffects | null;
  delegation_level?: McpLevel | null;
  reason: string;
  clear?: boolean;
}

/** Lý do tối thiểu backend nhận (≥5 ký tự — `mcp_catalog_sync._MIN_REASON_CHARS`). */
export const MIN_REASON = 5;

const enc = encodeURIComponent;

export const mcpAdminApi = {
  listServers(tenantId: string): Promise<McpServerList> {
    return call<McpServerList>(`/admin/mcp/servers${qs({ tenant_id: tenantId })}`);
  },
  createServer(body: McpServerCreate): Promise<McpServer> {
    return call<McpServer>(`/admin/mcp/servers`, { method: "POST", body });
  },
  updateServer(serverKey: string, body: McpServerUpdate): Promise<McpServer> {
    return call<McpServer>(`/admin/mcp/servers/${enc(serverKey)}`, { method: "PATCH", body });
  },
  refresh(tenantId: string): Promise<McpRefreshReport> {
    return call<McpRefreshReport>(`/admin/mcp/refresh`, { method: "POST", body: { tenant_id: tenantId } });
  },
  setToolLabel(serverKey: string, toolName: string, body: McpToolLabelUpdate): Promise<McpTool> {
    return call<McpTool>(`/admin/mcp/servers/${enc(serverKey)}/tools/${enc(toolName)}/label`, {
      method: "PUT", body,
    });
  },
  setAllowTools(
    serverKey: string, body: { tenant_id: string; tools: string[] | null; reason: string },
  ): Promise<{ tenant_id: string; server_key: string; allow_tools: string[] | null }> {
    return call(`/admin/mcp/servers/${enc(serverKey)}/allow-tools`, { method: "PUT", body });
  },
};

// ── Nhãn hiển thị (nguồn DUY NHẤT cho màn này) ──────────────────────────────

export const EFFECTS_LABEL: Record<McpEffects, string> = { read: "Chỉ đọc", write: "Ghi / thay đổi" };

export const LABEL_SOURCE_LABEL: Record<McpLabelSource, string> = {
  annotation: "Theo khai báo của máy chủ",
  default: "Mặc định an toàn (chưa khai báo ⇒ ghi)",
  admin: "Quản trị viên đã chỉnh",
  seed: "Khai báo sẵn",
};

export const TOKEN_STRATEGY_LABEL: Record<McpTokenStrategy, string> = {
  user: "Dùng quyền của chính người dùng",
  client_credentials: "Tài khoản dịch vụ của nền tảng",
  skill_owner_secret: "Mã truy cập cá nhân của chủ sở hữu nhân viên số",
};

export const SOURCE_LABEL: Record<McpServer["source"], string> = {
  gateway: "Từ cổng MCP",
  seed: "Khai báo tay",
};

/** Mức uỷ quyền tối thiểu cho tool ghi (cổng duyệt — `mcp_catalog_sync.WRITE_LEVEL`). */
export const WRITE_FLOOR: McpLevel = "L3";
