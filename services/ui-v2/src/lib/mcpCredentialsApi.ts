/**
 * Typed API cho **Kết nối của tôi** (spec mcp-enabler T-7 · R-6 · R-7 · R-11).
 *
 * BE: `services/api/routes_mcp_credentials.py` — route đăng ký thẳng (không prefix `/api`,
 * rules §5.6), gọi qua `call()` của `lib/http.ts`. Module riêng theo mẫu `mcpAdminApi`
 * (mỗi bề mặt một client) để `api.ts` không vượt ngân sách dòng.
 *
 * Mã truy cập (PAT) chỉ ĐI VÀO (`register` / `rotate`); không response nào trả lại nó —
 * kiểu dữ liệu dưới đây cố ý không có field giá trị.
 */
import { ApiError, call, qs } from "@/lib/http";
import { adminErrorMessage } from "@/lib/adminApi";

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
}

export interface OwnerSecretServer {
  server_key: string;
  display_name: string;
  enabled: boolean;
}

export interface MyCredentials {
  items: McpCredential[];
  servers: OwnerSecretServer[];
  max_days: number;
  consent: { version: string; text: string };
}

export interface CredentialRegister {
  server_key: string;
  secret: string;
  label: string;
  /** ISO 8601 có múi giờ. */
  expires_at: string;
  consent_text_version: string;
}

export interface SkillUsage {
  usage_id: string;
  server_key: string;
  server_name: string;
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
  /** Chỉ có ở GET quy trình: kết nối đang hiệu lực của chủ sở hữu. */
  candidates?: McpCredential[];
}

export interface WorkerReadiness {
  worker_id: string;
  worker_name: string | null;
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

export const CREDENTIAL_STATUS_LABEL: Record<CredentialStatus, { text: string; cls: string }> = {
  active: { text: "Đang dùng", cls: "bg-status-ok-bg text-status-ok" },
  expired: { text: "Hết hạn", cls: "bg-status-warn-bg text-status-warn" },
  revoked: { text: "Đã thu hồi", cls: "bg-line-soft text-muted" },
};

export function usageStatusChip(status: UsageStatus): { text: string; cls: string } {
  if (status === "ready") return { text: "✓ Đã có kết nối", cls: "bg-status-ok-bg text-status-ok" };
  if (status === "expired") return { text: "Hết hạn", cls: "bg-status-warn-bg text-status-warn" };
  return { text: "Thiếu kết nối", cls: "bg-status-err-bg text-status-err" };
}

/** Ngày cuối (yyyy-mm-dd, giờ địa phương) → ISO cuối ngày đó, có múi giờ. */
export function endOfDayIso(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1, 23, 59, 0).toISOString();
}

/** Câu lỗi cho người dùng: 404 của bề mặt này = không thuộc quyền của bạn. */
export function connectionErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 404) {
    return "Không tìm thấy — mục này không thuộc quyền của bạn hoặc đã bị xoá.";
  }
  return adminErrorMessage(error, fallback);
}

const enc = encodeURIComponent;

export const mcpCredentialsApi = {
  listMine(): Promise<MyCredentials> {
    return call<MyCredentials>("/mcp/credentials");
  },
  register(body: CredentialRegister): Promise<McpCredential> {
    return call<McpCredential>("/mcp/credentials", { method: "POST", body });
  },
  rotate(id: string, body: { secret: string; expires_at: string }): Promise<McpCredential> {
    return call<McpCredential>(`/mcp/credentials/${enc(id)}`, { method: "PUT", body });
  },
  revoke(id: string): Promise<RevokeResult> {
    return call<RevokeResult>(`/mcp/credentials/${enc(id)}`, { method: "DELETE" });
  },
  workflow(workflowId: string): Promise<WorkflowReadiness> {
    return call<WorkflowReadiness>(`/mcp/credentials/workflows/${enc(workflowId)}`);
  },
  bind(workflowId: string, usageId: string, serverKey: string, credentialId: string): Promise<WorkflowReadiness> {
    return call<WorkflowReadiness>(`/mcp/credentials/workflows/${enc(workflowId)}/usages/${enc(usageId)}`, {
      method: "PUT", body: { server_key: serverKey, credential_id: credentialId },
    });
  },
  unbind(workflowId: string, usageId: string, serverKey: string): Promise<WorkflowReadiness> {
    return call<WorkflowReadiness>(
      `/mcp/credentials/workflows/${enc(workflowId)}/usages/${enc(usageId)}${qs({ server_key: serverKey })}`,
      { method: "DELETE" },
    );
  },
  worker(workerId: string): Promise<WorkerReadiness> {
    return call<WorkerReadiness>(`/mcp/credentials/workers/${enc(workerId)}`);
  },
  bindWorkerServer(workerId: string, serverKey: string, credentialId: string): Promise<WorkerReadiness> {
    return call<WorkerReadiness>(`/mcp/credentials/workers/${enc(workerId)}/servers/${enc(serverKey)}`, {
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
  mine: ["mcp-credentials", "mine"] as const,
  workflow: (id: string) => ["mcp-credentials", "workflow", id] as const,
  worker: (id: string) => ["mcp-credentials", "worker", id] as const,
  admin: (tenantId: string) => ["mcp-credentials", "admin", tenantId] as const,
};
