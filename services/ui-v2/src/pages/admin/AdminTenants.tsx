/** Trang `/admin/tenants` — registry chuỗi (quyền `tenants.admin`). */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { defineMessages, t } from "@/lib/i18n";
import { TenantsPanel } from "@/components/admin/TenantsPanel";

const MSG = defineMessages({
  desc: { id: "admin.shell.tenants-desc", defaultMessage: "Danh sách chuỗi kinh doanh và metadata hiển thị của chúng. Đây là danh mục, không phải ranh giới bảo mật.", description: "Mô tả dưới tiêu đề màn quản trị tenants" },
});

export function AdminTenantsPage() {
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.tenants)}
      desc={t(MSG.desc)}
      capability="tenants.admin"
    >
      <TenantsPanel />
    </AdminPage>
  );
}
