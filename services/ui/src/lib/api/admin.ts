// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call } from './_client';
import type { AdminUserCreate, Department, DomainCreate, DomainMeta, DomainUpdate, IdentityInfo, NistProfile, NistUpdate, NotificationChannels, NotificationChannelsResponse, Policy, RbacPermission, RedactionPolicy, RedactionUpdate, TenantCreate, TenantDomainBinding, TenantFlag, TenantMeta, TenantUpdate, User } from '@/types/api';

export const adminApi = {

  getNotificationChannels: () => call<NotificationChannelsResponse>('/me/notifications/channels'),
  updateNotificationChannels: (prefs: NotificationChannels) => call<unknown>('/me/notifications/channels', { method: 'PUT', body: prefs }),

  // Identity provider + account-console URL (Security panel links here instead of
  // fabricating MFA/SSO/session statuses AgentOps does not expose).
  getIdentity: () => call<IdentityInfo>('/me/identity'),

  // Tenant registry (tenant-management-db-sot). GET /tenants is the DB source of
  // truth for the switcher (active only, any authenticated caller); admin CRUD is
  // platform.admin-gated. The registry is metadata only — NOT a security boundary.
  listTenants: async (): Promise<TenantMeta[]> => {
    const res = await call<{ tenants: TenantMeta[]; count: number }>("/tenants");
    return res.tenants ?? [];
  },
  adminListTenants: async (): Promise<TenantMeta[]> => {
    const res = await call<{ tenants: TenantMeta[]; count: number }>("/admin/tenants");
    return res.tenants ?? [];
  },
  adminCreateTenant: (body: TenantCreate) =>
    call<TenantMeta>("/admin/tenants", { method: "POST", body }),
  adminUpdateTenant: (slug: string, body: TenantUpdate) =>
    call<TenantMeta>(`/admin/tenants/${encodeURIComponent(slug)}`, { method: "PUT", body }),

  // Admin per-tenant feature flags (admin-tenant-feature-flags R-4). platform.admin
  // only; the target tenant is explicit (admin is cross-tenant).
  listTenantFlags: async (tenantId: string): Promise<TenantFlag[]> => {
    const res = await call<{ tenant_id: string; flags: TenantFlag[] }>(
      `/admin/tenant-flags?tenant_id=${encodeURIComponent(tenantId)}`,
    );
    return res.flags ?? [];
  },
  setTenantFlag: (tenantId: string, flagKey: string, enabled: boolean) =>
    call<TenantFlag>("/admin/tenant-flags", {
      method: "PUT",
      body: { tenant_id: tenantId, flag_key: flagKey, enabled },
    }),

  // Domain catalog + governance SoT (config-sot P1 — Domain SoT). GET /domains is
  // the DB source of truth for the FE domain/vertical enum (active only, any
  // authenticated caller); admin CRUD + NIST/redaction/tenant-domain bindings are
  // platform.admin-gated. The catalog is metadata only — NOT a security boundary.
  // NIST + redaction edits are compliance/PII-sensitive: every edit is audited
  // AND versioned server-side.
  listDomains: async (): Promise<DomainMeta[]> => {
    const res = await call<{ domains: DomainMeta[]; count: number }>("/domains");
    return res.domains ?? [];
  },
  adminListDomains: async (): Promise<DomainMeta[]> => {
    const res = await call<{ domains: DomainMeta[]; count: number }>("/admin/domains");
    return res.domains ?? [];
  },
  adminCreateDomain: (body: DomainCreate) =>
    call<DomainMeta>("/admin/domains", { method: "POST", body }),
  adminUpdateDomain: (slug: string, body: DomainUpdate) =>
    call<DomainMeta>(`/admin/domains/${encodeURIComponent(slug)}`, { method: "PUT", body }),

  // NIST profile (audited + versioned). GET returns {vertical, profile, history};
  // PUT returns {vertical, profile}. We surface the profile (with its vertical).
  adminGetNistProfile: async (slug: string): Promise<NistProfile> => {
    const res = await call<{ vertical: string; profile: NistProfile; history: NistProfile[] }>(
      `/admin/domains/${encodeURIComponent(slug)}/nist`,
    );
    return { ...res.profile, vertical: res.profile.vertical ?? res.vertical };
  },
  adminUpdateNistProfile: async (slug: string, body: NistUpdate): Promise<NistProfile> => {
    const res = await call<{ vertical: string; profile: NistProfile }>(
      `/admin/domains/${encodeURIComponent(slug)}/nist`, { method: "PUT", body },
    );
    return { ...res.profile, vertical: res.profile.vertical ?? res.vertical };
  },

  // Redaction policies (audited + versioned). GET returns {domain, policies, count};
  // PUT returns {domain, policy}. A domain can have several (domain, feature) rows.
  adminGetRedaction: async (slug: string): Promise<RedactionPolicy[]> => {
    const res = await call<{ domain: string; policies: RedactionPolicy[]; count: number }>(
      `/admin/domains/${encodeURIComponent(slug)}/redaction`,
    );
    return res.policies ?? [];
  },
  adminUpdateRedaction: async (slug: string, body: RedactionUpdate): Promise<RedactionPolicy> => {
    const res = await call<{ domain: string; policy: RedactionPolicy }>(
      `/admin/domains/${encodeURIComponent(slug)}/redaction`, { method: "PUT", body },
    );
    return res.policy;
  },

  // Tenant↔domain bindings (admin). GET returns {tenant_id, bindings, count}; PUT
  // upserts a single binding and returns it.
  adminListTenantDomains: async (tenantId: string): Promise<TenantDomainBinding[]> => {
    const res = await call<{ tenant_id: string; bindings: TenantDomainBinding[]; count: number }>(
      `/admin/tenant-domains?tenant_id=${encodeURIComponent(tenantId)}`,
    );
    return res.bindings ?? [];
  },
  adminSetTenantDomain: (tenantId: string, domainSlug: string, enabled: boolean) =>
    call<TenantDomainBinding>("/admin/tenant-domains", {
      method: "PUT",
      body: { tenant_id: tenantId, domain_id: domainSlug, enabled },
    }),

  // RBAC permission matrix (config-sot P4 — RBAC matrix). The ~20 scattered
  // endpoint role tuples are DB-overridable rows; role identities stay code-defined
  // (VALID_ROLES). All endpoints are platform.admin-gated; platform.admin is an
  // un-removable floor on admin-class permissions (server refuses to orphan it).
  // Writes are audited + versioned server-side. NOT a tenant boundary.
  adminListRbacPermissions: async (): Promise<RbacPermission[]> => {
    const res = await call<{ permissions: RbacPermission[]; count: number }>(
      "/admin/rbac-permissions",
    );
    return res.permissions ?? [];
  },
  adminListRoles: async (): Promise<string[]> => {
    const res = await call<{ roles: string[]; count: number }>("/admin/roles");
    return res.roles ?? [];
  },
  adminSetRbacPermission: (permissionKey: string, roles: string[]) =>
    call<RbacPermission>(
      `/admin/rbac-permissions/${encodeURIComponent(permissionKey)}`,
      { method: "PUT", body: { roles } },
    ),

  // Admin users (admin-users-keycloak). Identity lives in Keycloak — these proxy the
  // realm Admin REST API. GET returns a bare User[]. Roles are MULTI-role: the PUT
  // body carries the FULL desired app-role set (server reconciles add/remove). Create
  // mints a Keycloak user; enable/disable is the soft-delete (no hard delete in-app).
  adminListUsers: (search?: string) =>
    call<User[]>(`/admin/users${search ? `?search=${encodeURIComponent(search)}` : ""}`),
  adminCreateUser: (body: AdminUserCreate) =>
    call<{ id: string }>("/admin/users", { method: "POST", body }),
  adminSetUserRoles: (userId: string, roles: string[]) =>
    call<{ ok: boolean }>(`/admin/users/${encodeURIComponent(userId)}/roles`, { method: "PUT", body: { roles } }),
  adminSetUserEnabled: (userId: string, enabled: boolean) =>
    call<{ ok: boolean }>(`/admin/users/${encodeURIComponent(userId)}/enabled`, { method: "PUT", body: { enabled } }),
  adminListPolicies: () => call<Policy[]>("/admin/policies"),
  adminSavePolicy: (policy: Policy) => call<unknown>("/admin/policies", { method: "POST", body: policy }),
  // Department catalog SoT (sot-closeout A1). GET /departments is the DB source of
  // truth for the FE dept picker (TeamCreation) + the Templates dept→domain filter
  // (enabled only, any authed caller). Admin CRUD is platform.admin-gated. Each row
  // carries `domain` (the vertical link) + `domain_filters`. NOT a security boundary.
  // All list endpoints return a {departments, count} envelope — unwrap to the list.
  listDepartments: async (): Promise<Department[]> => {
    const res = await call<{ departments: Department[]; count: number }>("/departments");
    return res.departments ?? [];
  },
  adminListDepartments: async (): Promise<Department[]> => {
    const res = await call<{ departments: Department[]; count: number }>("/admin/departments");
    return res.departments ?? [];
  },
  adminCreateDepartment: (dept: Partial<Department>) =>
    call<Department>("/admin/departments", { method: "POST", body: dept }),
  adminUpdateDepartment: (slug: string, body: Partial<Department>) =>
    call<Department>(`/admin/departments/${encodeURIComponent(slug)}`, { method: "PUT", body }),
};
