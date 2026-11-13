/** Trang `/admin/departments` — danh mục phòng ban (quyền `departments.admin`). */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { defineMessages, t } from "@/lib/i18n";
import { DepartmentsPanel } from "@/components/admin/DepartmentsPanel";

const MSG = defineMessages({
  desc: { id: "admin.shell.departments-desc", defaultMessage: "Danh mục phòng ban dùng chung cho toàn hệ thống, kèm lĩnh vực tương ứng. Tắt một phòng ban để ẩn khỏi các màn khác.", description: "Mô tả dưới tiêu đề màn quản trị departments" },
});

export function AdminDepartmentsPage() {
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.departments)}
      desc={t(MSG.desc)}
      capability="departments.admin"
    >
      <DepartmentsPanel />
    </AdminPage>
  );
}
