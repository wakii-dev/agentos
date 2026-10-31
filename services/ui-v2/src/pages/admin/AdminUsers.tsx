/** Trang `/admin/users` — quản lý người dùng realm (quyền `rbac.admin`). */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { defineMessages, t } from "@/lib/i18n";
import { UsersPanel } from "@/components/admin/UsersPanel";

const MSG = defineMessages({
  desc: { id: "admin.shell.users-desc", defaultMessage: "Tài khoản trong hệ thống định danh: xem, thêm, gán vai trò và vô hiệu hoá. Danh tính do Keycloak giữ — màn này gọi sang đó.", description: "Mô tả dưới tiêu đề màn quản trị users" },
});

export function AdminUsersPage() {
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.users)}
      desc={t(MSG.desc)}
      capability="rbac.admin"
    >
      <UsersPanel />
    </AdminPage>
  );
}
