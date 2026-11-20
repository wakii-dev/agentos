/**
 * Typed API cho **Nhân sự của phòng** (spec cross-tenant-staff R-2 · R-3 · R-4 · R-12).
 *
 * BE: `services/api/routes_people_cross_tenant.py` (route không prefix `/api`, rules P3.3), gọi
 * qua `call()` của `lib/http.ts`. Hợp đồng: `contracts/openapi/agentos-core.yaml`
 * (`DepartmentStaff`, `CrossTenantGrant*`). Mẫu: `mcpCredentialsApi` (mỗi bề mặt một client).
 *
 * Lead đơn vị gốc cấp cho nhân sự của phòng quyền làm việc ở đơn vị khác; gỡ có hiệu lực ngay.
 * `notification` = kết quả tin FPT Chat gửi người được cấp/gỡ (`null` = không gửi: lặp lại).
 */
import { call } from "@/lib/http";
import { adminErrorMessage } from "@/lib/adminApi";

export type GrantStatus = "active" | "revoked";
/** `migration` = chuyển từ PAT nhóm tự tick trước đây (R-13). */
export type GrantSource = "lead" | "migration";
export type NotifyOutcome =
  | "sent" | "failed" | "disabled" | "no_recipients" | "empty_template" | "error" | "ambiguous";

export interface CrossTenantGrant {
  id: string;
  target_tenant: string;
  status: GrantStatus;
  source: GrantSource;
  granted_by: string;
  granted_at: string | null;
  revoked_by: string | null;
  revoked_at: string | null;
  /** Lần dùng gần nhất (nhật ký `people.cross_tenant.used`); `null` = chưa dùng. Chỉ có ở danh sách. */
  last_used_at: string | null;
}

export interface DepartmentStaffPerson {
  username: string;
  name: string;
  email: string;
  /** Vai trò của người này thuộc các phòng bạn quản lý. */
  roles_in_scope: string[];
  grants: CrossTenantGrant[];
}

export interface DepartmentStaff {
  home_tenant: string;
  /** Đơn vị chọn được: đang hoạt động, trừ đơn vị gốc và hội sở. */
  tenants_selectable: string[];
  /** Các phòng bạn quản lý (tiền tố vai trò lead, vd `ams`). */
  dept_keys: string[];
  items: DepartmentStaffPerson[];
}

export interface CrossTenantNotification {
  outcome: NotifyOutcome;
  error: string;
}

export interface GrantResult {
  grant: CrossTenantGrant;
  notification: CrossTenantNotification | null;
}

export interface RevokeGrantResult extends GrantResult {
  woken_runs: string[];
}

const enc = encodeURIComponent;

export const peopleApi = {
  departmentStaff(): Promise<DepartmentStaff> {
    return call<DepartmentStaff>("/people/department-staff");
  },
  grant(personSub: string, targetTenant: string): Promise<GrantResult> {
    return call<GrantResult>("/people/cross-tenant-grants", {
      method: "POST", body: { person_sub: personSub, target_tenant: targetTenant },
    });
  },
  revoke(grantId: string, note: string): Promise<RevokeGrantResult> {
    return call<RevokeGrantResult>(`/people/cross-tenant-grants/${enc(grantId)}`, {
      method: "DELETE", body: { note },
    });
  },
};

/** Khoá TanStack Query — mọi mutation invalidate cả nhánh `["people"]`. */
export const peopleKeys = {
  all: ["people"] as const,
  departmentStaff: () => ["people", "department-staff"] as const,
};

/** Câu lỗi của bề mặt này (detail + cách sửa của problem chuẩn). */
export function peopleErrorMessage(error: unknown, fallback: string): string {
  return adminErrorMessage(error, fallback);
}

/** Dòng quyền ĐANG có hiệu lực của một người (mỗi đơn vị tối đa một). */
export function activeGrants(person: DepartmentStaffPerson): CrossTenantGrant[] {
  return person.grants.filter((g) => g.status === "active");
}
