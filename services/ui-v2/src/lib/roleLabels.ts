/**
 * Vai trò của chính người dùng, dạng người đọc được (màn Cài đặt › Tài khoản).
 *
 * `user.roles` đến từ token Keycloak nên lẫn vai trò KỸ THUẬT của IdP (`offline_access`,
 * `uma_authorization`, `default-roles-<realm>`) — lộ cả tên realm nội bộ, không có nghĩa
 * nghiệp vụ ⇒ ẩn. Vai trò nghiệp vụ có nhãn thì hiện nhãn; vai trò chưa có nhãn hiện
 * nguyên khoá (không giấu một quyền thật). Màn quản trị (RolePicker) vẫn dùng khoá thô.
 */
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  platformAdmin: { id: "settings.role.platform-admin", defaultMessage: "Quản trị nền tảng", description: "Nhãn vai trò platform.admin" },
  workflowPublish: { id: "settings.role.workflow-publish", defaultMessage: "Xuất bản quy trình", description: "Nhãn vai trò workflow.publish" },
  tenantMember: { id: "settings.role.tenant-member", defaultMessage: "Thành viên chuỗi", description: "Nhãn vai trò tenant.member" },
});

const ROLE_MESSAGES: Readonly<Record<string, MessageDescriptor>> = {
  "platform.admin": MSG.platformAdmin,
  "workflow.publish": MSG.workflowPublish,
  "tenant.member": MSG.tenantMember,
};

/** Vai trò mặc định/kỹ thuật do Keycloak thêm vào mọi tài khoản. */
export function isIdpSystemRole(role: string): boolean {
  return role === "offline_access" || role === "uma_authorization" || role.startsWith("default-roles-");
}

export function roleLabel(role: string): string {
  return Object.prototype.hasOwnProperty.call(ROLE_MESSAGES, role) ? t(ROLE_MESSAGES[role]) : role;
}

/** Danh sách vai trò nghiệp vụ của người dùng, đã đổi nhãn, để hiện ở UI. */
export function displayRoles(roles: readonly string[] | null | undefined): string[] {
  return (roles ?? []).filter((r) => !isIdpSystemRole(r)).map(roleLabel);
}
