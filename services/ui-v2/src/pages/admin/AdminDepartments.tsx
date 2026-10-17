/** Trang `/admin/departments` — danh mục phòng ban (quyền `departments.admin`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { DepartmentsPanel } from "@/components/admin/DepartmentsPanel";

export function AdminDepartmentsPage() {
  return (
    <AdminPage
      title="Phòng ban"
      desc="Danh mục phòng ban dùng chung cho toàn hệ thống, kèm lĩnh vực tương ứng. Tắt một phòng ban để ẩn khỏi các màn khác."
      capability="departments.admin"
    >
      <DepartmentsPanel />
    </AdminPage>
  );
}
