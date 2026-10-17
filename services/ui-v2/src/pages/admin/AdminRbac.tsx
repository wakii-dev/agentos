/** Trang `/admin/rbac` — ma trận quyền → vai trò (quyền `rbac.admin`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { RbacMatrixPanel } from "@/components/admin/RbacMatrixPanel";

export function AdminRbacPage() {
  return (
    <AdminPage
      title="Quyền theo vai trò"
      desc="Mỗi quyền hệ thống kiểm được cấp cho những vai trò nào. Sửa ở đây có hiệu lực ngay, được ghi kiểm toán và lưu phiên bản."
      capability="rbac.admin"
    >
      <RbacMatrixPanel />
    </AdminPage>
  );
}
