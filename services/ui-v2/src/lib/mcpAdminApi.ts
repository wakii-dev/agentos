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
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

export type McpEffects = "read" | "write";
export type McpLevel = "L0" | "L1" | "L2" | "L3" | "L4" | "L5";
/** Giá trị `token_strategy` máy chủ trả (đối chiếu `mcp_credentials_resolve.PAT_STRATEGIES`): hai PAT theo người chạy/người duyệt chỉ do hệ thống đặt. */
export type McpTokenStrategy =
  | "user" | "client_credentials" | "skill_owner_secret" | "runner_pat" | "approver_pat"
  | "item_actor_pat" | "item_actor_sso";
/** Cách xác thực quản trị viên được chọn khi tạo/sửa (route `routes_mcp_servers` chỉ nhận ba giá trị này). */
export const MCP_WRITABLE_TOKEN_STRATEGIES: readonly McpTokenStrategy[] = ["user", "client_credentials", "skill_owner_secret"];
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
  /** Vai được dùng tool của server; `null` = mọi vai (spec kb-chat-intent-access R-12, #3033). */
  allowed_roles?: string[] | null;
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
  /** Công cụ guard ngoài đang giữ (enforce) hoặc sẽ giữ (monitor) cho tới khi quản trị viên duyệt; `off` ⇒ rỗng. */
  quarantined: { name: string; reason: "new" | "changed" | "blocked" | "no_verdict"; description: string; definition_hash: string }[];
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
  /** Vai được dùng tool; `null` = bỏ giới hạn (#3033). */
  allowed_roles?: string[] | null;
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

const MSG = defineMessages({
  effectsRead: { id: "admin.mcp.effects.read", defaultMessage: "Chỉ đọc", description: "Nhãn công cụ MCP chỉ đọc dữ liệu" },
  effectsWrite: { id: "admin.mcp.effects.write", defaultMessage: "Ghi / thay đổi", description: "Nhãn công cụ MCP có ghi/thay đổi dữ liệu" },
  labelSourceAnnotation: { id: "admin.mcp.label-source.annotation", defaultMessage: "Theo khai báo của máy chủ", description: "Nguồn nhãn đọc/ghi: do máy chủ MCP khai báo" },
  labelSourceDefault: { id: "admin.mcp.label-source.default", defaultMessage: "Mặc định an toàn (chưa khai báo ⇒ ghi)", description: "Nguồn nhãn đọc/ghi: mặc định an toàn coi là ghi" },
  labelSourceAdmin: { id: "admin.mcp.label-source.admin", defaultMessage: "Quản trị viên đã chỉnh", description: "Nguồn nhãn đọc/ghi: quản trị viên chỉnh tay" },
  labelSourceSeed: { id: "admin.mcp.label-source.seed", defaultMessage: "Khai báo sẵn", description: "Nguồn nhãn đọc/ghi: khai báo sẵn trong seed" },
  tokenUser: { id: "admin.mcp.token-strategy.user", defaultMessage: "Dùng quyền của chính người dùng", description: "Cách lấy mã truy cập: quyền của người dùng" },
  tokenClient: { id: "admin.mcp.token-strategy.client-credentials", defaultMessage: "Tài khoản dịch vụ của nền tảng", description: "Cách lấy mã truy cập: tài khoản dịch vụ" },
  tokenRunnerPat: { id: "admin.mcp.token-strategy.runner-pat", defaultMessage: "Mã truy cập cá nhân của người chạy bước", description: "Cách lấy mã truy cập: PAT của người mà lần chạy hành động thay (do hệ thống đặt)" },
  tokenApproverPat: { id: "admin.mcp.token-strategy.approver-pat", defaultMessage: "Mã truy cập cá nhân của người duyệt bước", description: "Cách lấy mã truy cập: PAT của người đã duyệt bước (do hệ thống đặt)" },
  tokenItemActorPat: { id: "admin.mcp.token-strategy.item-actor-pat", defaultMessage: "Mã truy cập cá nhân của người phụ trách từng mục", description: "Cách lấy mã truy cập: PAT của người được ghi trên từng mục (do hệ thống đặt)" },
  tokenItemActorSso: { id: "admin.mcp.token-strategy.item-actor-sso", defaultMessage: "Phiên đăng nhập SSO của người phụ trách từng mục", description: "Cách lấy mã truy cập: phiên SSO của người được ghi trên từng mục (do hệ thống đặt)" },
  tokenOwner: { id: "admin.mcp.token-strategy.skill-owner-secret", defaultMessage: "Mã truy cập cá nhân của chủ sở hữu nhân viên số", description: "Cách lấy mã truy cập: mã cá nhân của chủ sở hữu nhân viên số" },
  sourceGateway: { id: "admin.mcp.server-source.gateway", defaultMessage: "Từ cổng MCP", description: "Nguồn máy chủ: lấy từ cổng MCP" },
  sourceSeed: { id: "admin.mcp.server-source.seed", defaultMessage: "Khai báo tay", description: "Nguồn máy chủ: khai báo tay" },
});

export const EFFECTS_LABEL: Record<McpEffects, MessageDescriptor> = { read: MSG.effectsRead, write: MSG.effectsWrite };

export const LABEL_SOURCE_LABEL: Record<McpLabelSource, MessageDescriptor> = {
  annotation: MSG.labelSourceAnnotation,
  default: MSG.labelSourceDefault,
  admin: MSG.labelSourceAdmin,
  seed: MSG.labelSourceSeed,
};

export const TOKEN_STRATEGY_LABEL: Record<McpTokenStrategy, MessageDescriptor> = {
  user: MSG.tokenUser,
  client_credentials: MSG.tokenClient,
  skill_owner_secret: MSG.tokenOwner,
  runner_pat: MSG.tokenRunnerPat,
  approver_pat: MSG.tokenApproverPat,
  item_actor_pat: MSG.tokenItemActorPat,
  item_actor_sso: MSG.tokenItemActorSso,
};

export const SOURCE_LABEL: Record<McpServer["source"], MessageDescriptor> = {
  gateway: MSG.sourceGateway,
  seed: MSG.sourceSeed,
};

/** Mức uỷ quyền tối thiểu cho tool ghi (cổng duyệt — `mcp_catalog_sync.WRITE_LEVEL`). */
export const WRITE_FLOOR: McpLevel = "L3";
