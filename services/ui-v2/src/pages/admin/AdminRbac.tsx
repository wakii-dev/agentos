/** Trang `/admin/rbac` — ma trận quyền → vai trò (quyền `rbac.admin`). */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { defineMessages, t } from "@/lib/i18n";
import { RbacMatrixPanel } from "@/components/admin/RbacMatrixPanel";

const MSG = defineMessages({
  desc: { id: "admin.shell.rbac-desc", defaultMessage: "Mỗi quyền hệ thống kiểm được cấp cho những vai trò nào. Sửa ở đây có hiệu lực ngay, được ghi kiểm toán và lưu phiên bản.", description: "Mô tả dưới tiêu đề màn quản trị rbac" },
});

export function AdminRbacPage() {
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.rbac)}
      desc={t(MSG.desc)}
      capability="rbac.admin"
    >
      <RbacMatrixPanel />
    </AdminPage>
  );
}
