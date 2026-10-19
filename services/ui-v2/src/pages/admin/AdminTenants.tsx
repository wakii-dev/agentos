/** Trang `/admin/tenants` — registry chuỗi (quyền `tenants.admin`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { TenantsPanel } from "@/components/admin/TenantsPanel";

export function AdminTenantsPage() {
  return (
    <AdminPage
      title="Chuỗi (tenant)"
      desc="Danh sách chuỗi kinh doanh và metadata hiển thị của chúng. Đây là danh mục, không phải ranh giới bảo mật."
      capability="tenants.admin"
    >
      <TenantsPanel />
    </AdminPage>
  );
}
