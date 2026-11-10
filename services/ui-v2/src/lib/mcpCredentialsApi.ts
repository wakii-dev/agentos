/**
 * Typed API cho **Kết nối của tôi** (spec mcp-enabler T-7 · R-6 · R-7 · R-11).
 *
 * BE: `services/api/routes_mcp_credentials.py` — route đăng ký thẳng (không prefix `/api`,
 * rules §5.6), gọi qua `call()` của `lib/http.ts`. Module riêng theo mẫu `mcpAdminApi`
 * (mỗi bề mặt một client) để `api.ts` không vượt ngân sách dòng.
 *
 * Nhân viên số dùng chung HO (X1): mỗi đơn vị (chuỗi) có một bản của nhân viên số; chủ sở
 * hữu quản kết nối của MỌI bản bằng tham số `tenant` (server chỉ cho chủ của đúng họ
 * nhân viên số đó hoặc quản trị — người khác nhận 404). Bỏ `tenant` = đơn vị của mình.
 *
 * Mã truy cập (PAT) chỉ ĐI VÀO (`register` / `rotate`); không response nào trả lại nó —
 * kiểu dữ liệu dưới đây cố ý không có field giá trị.
 */
import { ApiError, call, qs } from "@/lib/http";
import { adminErrorMessage } from "@/lib/adminApi";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  active: { id: "work.connections-api.status.active", defaultMessage: "Đang dùng", description: "Trạng thái mã kết nối: đang dùng" },
  expired: { id: "work.connections-api.status.expired", defaultMessage: "Hết hạn", description: "Trạng thái mã kết nối: hết hạn" },
  revoked: { id: "work.connections-api.status.revoked", defaultMessage: "Đã thu hồi", description: "Trạng thái mã kết nối: đã thu hồi" },
  usageReady: { id: "work.connections-api.usage.ready", defaultMessage: "✓ Đã có kết nối", description: "Chip: bước đã có kết nối sẵn sàng" },
  usageMissing: { id: "work.connections-api.usage.missing", defaultMessage: "Thiếu kết nối", description: "Chip: bước còn thiếu kết nối" },
  notFound: { id: "work.connections-api.not-found", defaultMessage: "Không tìm thấy — mục này không thuộc quyền của bạn hoặc đã bị xoá.", description: "Lỗi 404 của bề mặt Kết nối của tôi" },
});

export type CredentialStatus = "active" | "expired" | "revoked";
/** `ready` hoặc một lý do của `USAGE_REASONS` (`mcp_credentials_resolve.py`). */
export type UsageStatus =
  | "ready" | "missing" | "binding_revoked" | "credential_revoked" | "expired"
  | "owner_changed" | "server_mismatch" | "no_credential_headers";

export interface McpCredential {
  id: string;
  tenant_id: string;
  owner_sub: string;
  server_key: string;
  label: string;
  status: CredentialStatus;
  expires_at: string;
  consent_at: string;
  consent_text_version: string;
  rotation_reminded_at: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
  revoked_at: string | null;
  revoked_by: string | null;
  /** `pat` = mã cá nhân dán tay; `vendor_oauth` = kết nối hãng ngoài (xem `vendorOAuthApi`). */
  credential_kind?: "pat" | "vendor_oauth";
  account_kind?: string | null;
  account_ref?: string;
  /** Hệ thống (R-12) của máy chủ kết nối được đăng ký — dùng để lọc khi gắn. */
  credential_system?: string | null;
  /** Các bản ghi của cùng MỘT lần đăng ký nhiều đơn vị (spec cross-tenant-person-pat); `null` = bản ghi đơn. */
  group_id?: string | null;
  /** Các đơn vị mà lần đăng ký này phủ (đổi mã / thu hồi áp cho cả nhóm); `[]` = chỉ đơn vị này. */
  group_tenants?: string[];
}

/**
 * Kết nối `c` dùng được cho máy chủ `s` — CÙNG quy tắc với `mcp_credentials_resolve.serves_server`
 * (R-12): đúng máy chủ, hoặc hai máy chủ cùng `credential_system` khác rỗng. Rỗng ⇒ chỉ đúng máy chủ.
 */
export function servesServer(
  c: Pick<McpCredential, "server_key" | "credential_system">,
  s: { server_key: string; credential_system?: string | null },
): boolean {
  return c.server_key === s.server_key || (!!c.credential_system && c.credential_system === s.credential_system);
}

/** Mã truy cập cá nhân (không phải kết nối hãng ngoài — khối riêng trên cùng trang). */
export function isPat(c: Pick<McpCredential, "credential_kind">): boolean {
  return (c.credential_kind ?? "pat") === "pat";
}

export interface OwnerSecretServer {
  server_key: string;
  display_name: string;
  enabled: boolean;
  /** `external` = hãng ngoài: kết nối bằng "Kết nối" (OAuth), không dán mã. */
  zone?: "internal" | "external";
  /**
   * Hệ thống dùng chung một kết nối cá nhân (spec mcp-aegis-jira-confluence R-12), vd `jira`.
   * Ở "Kết nối của tôi" server gộp các máy chủ cùng hệ thống thành MỘT mục (tên hệ thống).
   */
  credential_system?: string | null;
}

/** Văn bản ủy quyền (phiên bản + câu có `{server}`) người dùng đồng ý trước khi lưu mã. */
export interface Consent { version: string; text: string }

/**
 * Hệ thống ở "Kết nối của tôi" kèm văn bản ủy quyền của ĐÚNG loại kết nối (TD-2089):
 * mã chủ sở hữu gắn cho nhân viên số (`mcp-owner-consent-v1`) hoặc mã cá nhân dùng khi chính
 * mình chạy/duyệt bước (`mcp-personal-pat-consent-v1`). Server chỉ nhận phiên bản này.
 */
export interface RegistrableServer extends OwnerSecretServer {
  consent: Consent;
  /**
   * Ủy quyền TUỲ CHỌN (spec ams-w1-03-monitor-pat-auto R-3) cho nhân viên số tự comment đứng tên
   * mình ở luồng tự động; chỉ có khi hệ thống có bước dùng `item_actor_pat`. Đánh dấu ⇒ gửi
   * phiên bản này thay cho `consent.version`; không đánh dấu ⇒ mã dùng như cũ.
   */
  auto_consent?: Consent | null;
}

export interface MyCredentials {
  /** Đơn vị của danh sách này. */
  tenant_id: string;
  /** Các đơn vị bạn được quản kết nối: đơn vị của bạn trước, rồi đơn vị của các bản nhân viên số dùng chung bạn sở hữu. */
  tenants: string[];
  items: McpCredential[];
  servers: RegistrableServer[];
  max_days: number;
  /** Văn bản của mã chủ sở hữu; văn bản dùng khi đăng ký là `servers[].consent`. */
  consent: Consent;
  /** Mọi đơn vị đang hoạt động — người làm việc xuyên đơn vị tick thêm khi đăng ký (cross-tenant-person-pat R-1). */
  tenants_selectable?: string[];
}

export interface CredentialRegister {
  server_key: string;
  secret: string;
  label: string;
  /** ISO 8601 có múi giờ. */
  expires_at: string;
  consent_text_version: string;
  /** Đơn vị của một bản nhân viên số dùng chung; bỏ trống = đơn vị của bạn. */
  tenant?: string;
  /** Đăng ký cùng mã ở thêm các đơn vị này (một bản ghi mỗi đơn vị, chung vòng đời). */
  tenants?: string[];
}

export interface SkillUsage {
  usage_id: string;
  server_key: string;
  server_name: string;
  /** Hệ thống của máy chủ bước này gọi (R-12). */
  credential_system?: string | null;
  skill_id: string | null;
  status: UsageStatus;
  /** Câu báo đúng kỹ năng + hệ thống khi chưa sẵn sàng. */
  message: string | null;
  credential_id: string | null;
  bound_at: string | null;
}

export interface WorkflowReadiness {
  workflow_id: string;
  workflow_name: string;
  worker_id: string | null;
  owner_sub: string | null;
  ready: boolean;
  usages: SkillUsage[];
  /** Chỉ có ở GET quy trình: đơn vị của quy trình. */
  tenant_id?: string;
  /** Chỉ có ở GET quy trình: kết nối đang hiệu lực của chủ sở hữu. */
  candidates?: McpCredential[];
}

/** Một bản (theo đơn vị) của nhân viên số dùng chung HO. */
export interface WorkerInstance {
  worker_id: string;
  tenant_id: string;
}

export interface WorkerReadiness {
  worker_id: string;
  worker_name: string | null;
  tenant_id: string;
  /** Mọi bản của nhân viên số dùng chung mà bạn quản (rỗng với nhân viên số thường). */
  instances: WorkerInstance[];
  ready: boolean;
  workflows: WorkflowReadiness[];
  servers: OwnerSecretServer[];
  bound?: number;
}

export interface RevokeResult {
  status: "revoked";
  credential_id: string;
  bindings_revoked: number;
}

/** Nhãn + class token. `text` là getter (dịch lúc đọc theo ngôn ngữ hiện tại), `message` là descriptor gốc. */
export interface StatusLabel { readonly text: string; readonly message: MessageDescriptor; readonly cls: string }

function statusLabel(message: MessageDescriptor, cls: string): StatusLabel {
  return { get text() { return t(message); }, message, cls };
}

export const CREDENTIAL_STATUS_LABEL: Record<CredentialStatus, StatusLabel> = {
  active: statusLabel(MSG.active, "bg-status-ok-bg text-status-ok"),
  expired: statusLabel(MSG.expired, "bg-status-warn-bg text-status-warn"),
  revoked: statusLabel(MSG.revoked, "bg-line-soft text-muted"),
};

export function usageStatusChip(status: UsageStatus): { text: string; cls: string } {
  if (status === "ready") return { text: t(MSG.usageReady), cls: "bg-status-ok-bg text-status-ok" };
  if (status === "expired") return { text: t(MSG.expired), cls: "bg-status-warn-bg text-status-warn" };
  return { text: t(MSG.usageMissing), cls: "bg-status-err-bg text-status-err" };
}

/** Ngày cuối (yyyy-mm-dd, giờ địa phương) → ISO cuối ngày đó, có múi giờ. */
export function endOfDayIso(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1, 23, 59, 0).toISOString();
}

/** Đơn vị cần gửi kèm (`tenant`) khi danh sách đang xem là của đơn vị khác — bản nhân viên
 * số dùng chung HO (X1); `undefined` với đơn vị của mình (đơn vị đầu của `tenants`). */
export function foreignTenant(data: Pick<MyCredentials, "tenant_id" | "tenants">): string | undefined {
  const home = data.tenants?.[0];
  return home && data.tenant_id && data.tenant_id !== home ? data.tenant_id : undefined;
}

/** Câu lỗi cho người dùng: 404 của bề mặt này = không thuộc quyền của bạn. */
export function connectionErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 404) {
    return t(MSG.notFound);
  }
  return adminErrorMessage(error, fallback);
}

const enc = encodeURIComponent;
/** `?tenant=` chỉ khi có (bỏ trống = đơn vị của mình; `qs` bỏ giá trị rỗng). */
const tq = (tenant?: string) => qs({ tenant });

export const mcpCredentialsApi = {
  listMine(tenant?: string): Promise<MyCredentials> {
    return call<MyCredentials>(`/mcp/credentials${tq(tenant)}`);
  },
  register(body: CredentialRegister): Promise<McpCredential> {
    return call<McpCredential>("/mcp/credentials", { method: "POST", body });
  },
  rotate(id: string, body: { secret: string; expires_at: string }, tenant?: string): Promise<McpCredential> {
    return call<McpCredential>(`/mcp/credentials/${enc(id)}${tq(tenant)}`, { method: "PUT", body });
  },
  revoke(id: string, tenant?: string): Promise<RevokeResult> {
    return call<RevokeResult>(`/mcp/credentials/${enc(id)}${tq(tenant)}`, { method: "DELETE" });
  },
  workflow(workflowId: string, tenant?: string): Promise<WorkflowReadiness> {
    return call<WorkflowReadiness>(`/mcp/credentials/workflows/${enc(workflowId)}${tq(tenant)}`);
  },
  bind(workflowId: string, usageId: string, serverKey: string, credentialId: string, tenant?: string): Promise<WorkflowReadiness> {
    return call<WorkflowReadiness>(`/mcp/credentials/workflows/${enc(workflowId)}/usages/${enc(usageId)}${tq(tenant)}`, {
      method: "PUT", body: { server_key: serverKey, credential_id: credentialId },
    });
  },
  unbind(workflowId: string, usageId: string, serverKey: string, tenant?: string): Promise<WorkflowReadiness> {
    return call<WorkflowReadiness>(
      `/mcp/credentials/workflows/${enc(workflowId)}/usages/${enc(usageId)}${qs({ server_key: serverKey, tenant })}`,
      { method: "DELETE" },
    );
  },
  worker(workerId: string, tenant?: string): Promise<WorkerReadiness> {
    return call<WorkerReadiness>(`/mcp/credentials/workers/${enc(workerId)}${tq(tenant)}`);
  },
  bindWorkerServer(workerId: string, serverKey: string, credentialId: string, tenant?: string): Promise<WorkerReadiness> {
    return call<WorkerReadiness>(`/mcp/credentials/workers/${enc(workerId)}/servers/${enc(serverKey)}${tq(tenant)}`, {
      method: "PUT", body: { credential_id: credentialId },
    });
  },
  adminList(tenantId: string): Promise<{ tenant_id: string; items: McpCredential[] }> {
    return call(`/admin/mcp/credentials${qs({ tenant_id: tenantId })}`);
  },
  adminRevoke(tenantId: string, id: string, reason: string): Promise<RevokeResult> {
    return call<RevokeResult>(`/admin/mcp/credentials/${enc(id)}/revoke`, {
      method: "POST", body: { tenant_id: tenantId, reason },
    });
  },
};

/** Khoá TanStack Query dùng chung — mọi mutation invalidate cả nhánh `["mcp-credentials"]`. */
export const credentialKeys = {
  all: ["mcp-credentials"] as const,
  mine: (tenant = "") => ["mcp-credentials", "mine", tenant] as const,
  workflow: (id: string, tenant = "") => ["mcp-credentials", "workflow", id, tenant] as const,
  worker: (id: string, tenant = "") => ["mcp-credentials", "worker", id, tenant] as const,
  admin: (tenantId: string) => ["mcp-credentials", "admin", tenantId] as const,
};
