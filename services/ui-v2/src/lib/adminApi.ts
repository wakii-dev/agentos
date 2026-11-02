/**
 * Typed API + nhãn tiếng Việt cho khu vực **Quản trị hệ thống** (7 màn `/admin/*`
 * thay cho v2) và trang **Cài đặt cá nhân** (`/settings`).
 *
 * Cùng quy ước với `lib/guardApi.ts`: route admin đăng ký THẲNG trên API app,
 * KHÔNG có prefix `/api` (ingress strip — rules §5.6) và FE đi qua BFF
 * (`BASE = /bff/api`, proxy mọi path trừ `/auth/login` + `/metrics`), nên ở đây
 * chỉ cần `call("/admin/...")`. Mọi page/component gọi qua module này —
 * cấm raw `fetch()` ngoài `lib/` (rules §3.7).
 *
 * Hai nhóm export, một file (biên sở hữu của việc P-8 nhóm C):
 *   • `adminApi` — bề mặt quản trị (quyền `rbac.admin` / `tenants.admin` /
 *     `departments.admin` / `domains.admin` / `admin_flags.manage`).
 *   • `meApi`    — tuỳ chọn CỦA CHÍNH người dùng (`/me/*`, chỉ cần đã đăng nhập).
 *
 * Quyền THỰC SỰ do backend quyết (`require_permission`); `capabilities` ở FE chỉ
 * bật/tắt hiển thị.
 */
import { ApiError, call, qs } from "@/lib/http";
import { t } from "@/lib/i18n";
import { enumLabel } from "@/lib/enumLabel";
import { ADMIN_API_MSG, FLAG_DESCRIPTIONS, FLAG_LABELS, SOURCE_LABELS } from "@/lib/adminApi.messages";

// ── Kiểu dữ liệu (biên: khớp services/api/routes_admin_users · _rbac · _tenants ·
//    _departments · _domains · _admin_policies · _admin_flags · _me) ───────────

/** Người dùng realm Keycloak theo contract `/admin/users` (`_to_contract`). */
export interface AdminUser {
  id: string;
  username: string;
  name: string;
  email: string;
  department: string;
  chain: string;
  roles: string[];
  enabled: boolean;
}

export interface CreateUserBody {
  username: string;
  email: string;
  name?: string;
  chain: string;
  roles: string[];
  temporary_password?: string;
}

/** Một dòng ma trận RBAC (`rbac_permissions_store.list_permissions`). */
export interface RbacPermission {
  permission_key: string;
  label: string;
  roles: string[];
  default_roles: string[];
  admin_floor: boolean;
  open_to_all: boolean;
  /** `db` = admin đã override · `default` = mặc định code · `open_all` = mọi vai trò. */
  source: "db" | "default" | "open_all" | string;
  version: number;
  updated_by?: string | null;
  updated_at?: string | null;
}

/** Ngưỡng duyệt cấp nền tảng (`governance_policy_store`). */
export interface ApprovalPolicy {
  auto_approve_below: number;
  escalation_threshold: number;
  max_approvers: number;
}

export interface TenantMeta {
  slug: string;
  display_name: string;
  sub_label: string;
  logo: string;
  brand_color: string;
  timezone: string;
  status: string;
  /** Chuỗi cha (kb-v2-port R-19): chuỗi con đọc được tài liệu kho văn bản của chuỗi cha. `null` = không có. */
  parent_slug: string | null;
}

export interface CreateTenantBody {
  slug: string;
  display_name: string;
  sub_label?: string;
  logo?: string;
  brand_color?: string;
}

/** `parent_slug: ""` = bỏ chuỗi cha. Server từ chối cha không tồn tại / chính nó / tạo vòng (422). */
export type UpdateTenantBody = Partial<Omit<CreateTenantBody, "slug">> & { status?: string; parent_slug?: string };

export interface Department {
  slug: string;
  name: string;
  domain: string;
  domain_filters: string[];
  icon: string;
  display_order: number;
  enabled: boolean;
  updated_at?: string | null;
}

export interface CreateDepartmentBody {
  slug: string;
  name: string;
  domain?: string;
  icon?: string;
  display_order?: number;
  enabled?: boolean;
}

export type UpdateDepartmentBody = Partial<Omit<CreateDepartmentBody, "slug">>;

export interface DomainMeta {
  slug: string;
  name: string;
  vertical: string;
  owner_role: string;
  default_approver_role: string;
  status: string;
  template_ids: string[];
  keywords: string[];
  updated_at?: string | null;
}

export interface CreateDomainBody {
  slug: string;
  name: string;
  vertical?: string;
  owner_role?: string;
  default_approver_role?: string;
  status?: string;
}

export type UpdateDomainBody = Partial<Omit<CreateDomainBody, "slug">>;

/** Hồ sơ NIST theo vertical của domain (sửa được, có phiên bản + lịch sử). */
export interface NistProfile {
  vertical: string;
  name: string;
  mandatory_controls: string[];
  delegation_max: string;
  confidence_threshold: number | null;
  amount_threshold_vnd: number | null;
  version: number;
  updated_by?: string | null;
  updated_at?: string | null;
}

export interface NistResponse {
  vertical: string;
  profile: NistProfile;
  history: NistProfile[];
}

export interface UpdateNistBody {
  mandatory_controls?: string[];
  delegation_max?: string;
  confidence_threshold?: number;
  amount_threshold_vnd?: number;
}

/** Policy che dữ liệu theo (domain, feature) — PII, có phiên bản. */
export interface RedactionPolicy {
  domain: string;
  feature: string;
  mask_identity: boolean;
  mask_sample_values: boolean;
  preserve_deidentified_amounts: boolean;
  version: number;
  updated_by?: string | null;
  updated_at?: string | null;
}

export interface UpdateRedactionBody {
  feature: string;
  mask_identity?: boolean;
  mask_sample_values?: boolean;
  preserve_deidentified_amounts?: boolean;
}

export interface TenantDomainBinding {
  tenant_id: string;
  domain_id: string;
  enabled: boolean;
  default_vertical: boolean;
}

export interface TenantFlag {
  key: string;
  /** i18n key của v2 — ui-v2 không có i18n ⇒ dùng `flagLabel()`. */
  label: string;
  description: string;
  enabled: boolean;
  source: "tenant" | "env" | "default" | string;
  /** `live_action` = tác động thật ra ngoài, không đảo ngược được. */
  risk: string | null;
  security_sensitive: boolean;
}

/** Miền email chuỗi được phép nhận thông báo FPT Chat (ngoài chính chủ ca làm). */
export interface NotifyRecipientDomains {
  tenant_id: string;
  /** Danh sách admin đã đặt; rỗng = dùng mặc định. */
  domains: string[];
  /** `tenant` (admin đặt) · `tenant_users` (miền của người dùng chuỗi) · `unknown` (không ai). */
  source: string;
  effective_domains: string[];
}

export interface NotificationChannels {
  in_app: boolean;
  email: boolean;
  teams: boolean;
  zalo: boolean;
}

export interface NotificationChannelsResponse extends NotificationChannels {
  /** Kênh gửi THẬT của nền tảng — cấp tổ chức, người dùng không tự bật/tắt. */
  fptchat?: { enabled: boolean; configured: boolean };
}

export interface IdentityInfo {
  provider: string;
  account_url: string | null;
}

// ── Nhãn hiển thị (descriptor ở `adminApi.messages.ts`, dịch lúc gọi) ────────

export { REDACTION_FIELD_LABELS } from "@/lib/adminApi.messages";

export function flagDescription(flag: TenantFlag): string | null {
  const msg = FLAG_DESCRIPTIONS[flag.key];
  return msg ? t(msg) : null;
}

export function flagLabel(flag: TenantFlag): string {
  // Truthy-fallback (không dùng `??`): backend có thể trả `label: ""`, và một ô
  // chọn không có nhãn là lỗi a11y — thà hiện key còn hơn hiện chuỗi rỗng.
  const msg = FLAG_LABELS[flag.key];
  return (msg && t(msg)) || flag.label || flag.key;
}

/** Nguồn giá trị đang có hiệu lực của một cờ / một dòng RBAC. */
export function sourceLabel(source: string): string {
  const msg = SOURCE_LABELS[source];
  return msg ? t(msg) : source;
}

/** Nhãn trạng thái tenant/domain (`active` / `inactive`). */
export function statusLabel(status: string | null | undefined): string {
  // enumLabel: trạng thái ngoài bảng (backend mở thêm) ⇒ mã làm đẹp, không in mã máy thô (#1697).
  return enumLabel(STATUS_MESSAGES, status, "STATUS_MESSAGES");
}
const STATUS_MESSAGES = { active: ADMIN_API_MSG.statusActive, inactive: ADMIN_API_MSG.statusInactive };

// ── Lỗi: bóc body RFC-9457 của backend (error_handlers.build_problem_dict) ───

interface ProblemBody {
  detail?: unknown;
  resolution?: { detail?: string };
  code?: string;
  message?: string;
}

function parseProblem(error: ApiError): ProblemBody | null {
  try {
    const body = JSON.parse(error.body) as ProblemBody;
    return body && typeof body === "object" ? body : null;
  } catch {
    return null;
  }
}

/**
 * Thông điệp tiếng Việt cho một lỗi gọi API quản trị.
 *
 * Ưu tiên chữ của backend (`detail` + `resolution.detail`) — đó là nơi DUY NHẤT
 * biết vì sao từ chối (SELF_LOCKOUT, INVALID_CHAIN, VERSION…). Không parse được
 * thì nói theo status, không bao giờ im lặng.
 */
export function adminErrorMessage(error: unknown, fallback?: string): string {
  const fb = fallback ?? t(ADMIN_API_MSG.errorFallback);
  if (!(error instanceof ApiError)) return fb;
  const body = parseProblem(error);
  // `detail` của FastAPI RequestValidationError là MẢNG → không render thô.
  const detail = typeof body?.detail === "string" ? body.detail : undefined;
  const resolution = body?.resolution?.detail;
  if (detail) return resolution ? `${detail} ${resolution}` : detail;
  if (typeof body?.message === "string" && body.message) return body.message;
  if (error.status === 403) return t(ADMIN_API_MSG.error403);
  if (error.status === 422) return t(ADMIN_API_MSG.error422);
  if (error.status === 409) return t(ADMIN_API_MSG.error409);
  if (error.status === 503) return t(ADMIN_API_MSG.error503);
  return fb;
}

/** Mã lỗi canonical (nếu có) — dùng để phân biệt 503 Keycloak với 503 khác. */
export function adminErrorCode(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  return parseProblem(error)?.code ?? null;
}

// ── Bề mặt quản trị ─────────────────────────────────────────────────────────

export const adminApi = {
  // Người dùng (Keycloak). GET trả MẢNG THUẦN (không envelope).
  listUsers(search?: string): Promise<AdminUser[]> {
    return call(`/admin/users${qs({ search })}`);
  },
  createUser(body: CreateUserBody): Promise<{ id: string }> {
    return call(`/admin/users`, { method: "POST", body });
  },
  /** Gửi TOÀN BỘ tập vai trò mong muốn — server tự thêm/bớt cho khớp. */
  setUserRoles(userId: string, roles: string[]): Promise<{ ok: boolean }> {
    return call(`/admin/users/${encodeURIComponent(userId)}/roles`, { method: "PUT", body: { roles } });
  },
  /** Vô hiệu hoá = xoá mềm (không có hard delete trong app). */
  setUserEnabled(userId: string, enabled: boolean): Promise<{ ok: boolean }> {
    return call(`/admin/users/${encodeURIComponent(userId)}/enabled`, { method: "PUT", body: { enabled } });
  },

  // Danh mục vai trò (đóng, code-defined) cho mọi picker vai trò.
  async listRoles(): Promise<string[]> {
    const r = await call<{ roles?: string[] }>(`/admin/roles`);
    return r.roles ?? [];
  },

  // Ma trận RBAC.
  async listRbacPermissions(): Promise<RbacPermission[]> {
    const r = await call<{ permissions?: RbacPermission[] }>(`/admin/rbac-permissions`);
    return r.permissions ?? [];
  },
  setRbacPermission(permissionKey: string, roles: string[]): Promise<RbacPermission> {
    return call(`/admin/rbac-permissions/${encodeURIComponent(permissionKey)}`, { method: "PUT", body: { roles } });
  },

  // Ngưỡng duyệt (object, không phải list).
  getApprovalPolicy(): Promise<ApprovalPolicy> {
    return call(`/admin/policies`);
  },
  setApprovalPolicy(body: ApprovalPolicy): Promise<{ ok: boolean }> {
    return call(`/admin/policies`, { method: "POST", body });
  },

  // Tenant. `listTenants` (active, mọi người đã đăng nhập) dùng cho picker;
  // `adminListTenants` gồm cả tenant đã tắt.
  async listTenants(): Promise<TenantMeta[]> {
    const r = await call<{ tenants?: TenantMeta[] }>(`/tenants`);
    return r.tenants ?? [];
  },
  async adminListTenants(): Promise<TenantMeta[]> {
    const r = await call<{ tenants?: TenantMeta[] }>(`/admin/tenants`);
    return r.tenants ?? [];
  },
  createTenant(body: CreateTenantBody): Promise<TenantMeta> {
    return call(`/admin/tenants`, { method: "POST", body });
  },
  updateTenant(slug: string, body: UpdateTenantBody): Promise<TenantMeta> {
    return call(`/admin/tenants/${encodeURIComponent(slug)}`, { method: "PUT", body });
  },

  // Phòng ban.
  async adminListDepartments(): Promise<Department[]> {
    const r = await call<{ departments?: Department[] }>(`/admin/departments`);
    return r.departments ?? [];
  },
  createDepartment(body: CreateDepartmentBody): Promise<Department> {
    return call(`/admin/departments`, { method: "POST", body });
  },
  updateDepartment(slug: string, body: UpdateDepartmentBody): Promise<Department> {
    return call(`/admin/departments/${encodeURIComponent(slug)}`, { method: "PUT", body });
  },

  // Lĩnh vực (domain) + quản trị tuân thủ.
  async adminListDomains(): Promise<DomainMeta[]> {
    const r = await call<{ domains?: DomainMeta[] }>(`/admin/domains`);
    return r.domains ?? [];
  },
  createDomain(body: CreateDomainBody): Promise<DomainMeta> {
    return call(`/admin/domains`, { method: "POST", body });
  },
  updateDomain(slug: string, body: UpdateDomainBody): Promise<DomainMeta> {
    return call(`/admin/domains/${encodeURIComponent(slug)}`, { method: "PUT", body });
  },
  getNist(slug: string): Promise<NistResponse> {
    return call(`/admin/domains/${encodeURIComponent(slug)}/nist`);
  },
  /** PUT trả `{vertical, profile}` (không có history) — normalize về profile. */
  async updateNist(slug: string, body: UpdateNistBody): Promise<NistProfile> {
    const r = await call<{ vertical: string; profile: NistProfile }>(
      `/admin/domains/${encodeURIComponent(slug)}/nist`, { method: "PUT", body },
    );
    return { ...r.profile, vertical: r.profile?.vertical ?? r.vertical };
  },
  async listRedaction(slug: string): Promise<RedactionPolicy[]> {
    const r = await call<{ policies?: RedactionPolicy[] }>(`/admin/domains/${encodeURIComponent(slug)}/redaction`);
    return r.policies ?? [];
  },
  async updateRedaction(slug: string, body: UpdateRedactionBody): Promise<RedactionPolicy> {
    const r = await call<{ domain: string; policy: RedactionPolicy }>(
      `/admin/domains/${encodeURIComponent(slug)}/redaction`, { method: "PUT", body },
    );
    return r.policy;
  },
  /** Không có dòng nào ⇒ tenant được dùng MỌI domain (backend quy ước). */
  async listTenantDomains(tenantId: string): Promise<TenantDomainBinding[]> {
    const r = await call<{ bindings?: TenantDomainBinding[] }>(`/admin/tenant-domains${qs({ tenant_id: tenantId })}`);
    return r.bindings ?? [];
  },
  setTenantDomain(tenantId: string, domainId: string, enabled: boolean): Promise<TenantDomainBinding> {
    return call(`/admin/tenant-domains`, {
      method: "PUT",
      body: { tenant_id: tenantId, domain_id: domainId, enabled },
    });
  },

  // Cờ tính năng theo tenant. `tenant_id` BẮT BUỘC — admin là cross-tenant nên
  // đích phải tường minh, không suy từ chain của admin.
  async listTenantFlags(tenantId: string): Promise<TenantFlag[]> {
    const r = await call<{ flags?: TenantFlag[] }>(`/admin/tenant-flags${qs({ tenant_id: tenantId })}`);
    return r.flags ?? [];
  },
  setTenantFlag(tenantId: string, flagKey: string, enabled: boolean): Promise<TenantFlag> {
    return call(`/admin/tenant-flags`, {
      method: "PUT",
      body: { tenant_id: tenantId, flag_key: flagKey, enabled },
    });
  },
  getNotifyRecipientDomains(tenantId: string): Promise<NotifyRecipientDomains> {
    return call(`/admin/notify-recipient-domains${qs({ tenant_id: tenantId })}`);
  },
  /** Gửi TOÀN BỘ danh sách; rỗng = bỏ override, quay về mặc định. */
  setNotifyRecipientDomains(tenantId: string, domains: string[]): Promise<NotifyRecipientDomains> {
    return call(`/admin/notify-recipient-domains`, { method: "PUT", body: { tenant_id: tenantId, domains } });
  },
};

// ── Tuỳ chọn của chính người dùng ───────────────────────────────────────────

export const meApi = {
  getNotificationChannels(): Promise<NotificationChannelsResponse> {
    return call(`/me/notifications/channels`);
  },
  /** Contract yêu cầu đủ 4 boolean (StrictBool ở backend — không coerce). */
  setNotificationChannels(body: NotificationChannels): Promise<{ ok: boolean }> {
    return call(`/me/notifications/channels`, { method: "PUT", body });
  },
  /** Nhà cung cấp định danh + URL trang tự quản tài khoản (MFA/SSO ở Keycloak). */
  getIdentity(): Promise<IdentityInfo> {
    return call(`/me/identity`);
  },
};
