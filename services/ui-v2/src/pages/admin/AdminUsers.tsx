/** Trang `/admin/users` — quản lý người dùng realm (quyền `rbac.admin`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { UsersPanel } from "@/components/admin/UsersPanel";

export function AdminUsersPage() {
  return (
    <AdminPage
      title="Người dùng"
      desc="Tài khoản trong hệ thống định danh: xem, thêm, gán vai trò và vô hiệu hoá. Danh tính do Keycloak giữ — màn này gọi sang đó."
      capability="rbac.admin"
    >
      <UsersPanel />
    </AdminPage>
  );
}
