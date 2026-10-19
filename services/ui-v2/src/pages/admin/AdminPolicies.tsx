/** Trang `/admin/policies` — ngưỡng phê duyệt cấp nền tảng (quyền `rbac.admin`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { PolicyThresholdsPanel } from "@/components/admin/PolicyThresholdsPanel";

export function AdminPoliciesPage() {
  return (
    <AdminPage
      title="Ngưỡng duyệt"
      desc="Ngưỡng tự động duyệt, ngưỡng chuyển cấp và số người duyệt tối đa — cấu hình dùng chung cho cả nền tảng."
      capability="rbac.admin"
    >
      <PolicyThresholdsPanel />
    </AdminPage>
  );
}
