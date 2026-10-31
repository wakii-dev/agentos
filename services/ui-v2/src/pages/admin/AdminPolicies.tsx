/** Trang `/admin/policies` — ngưỡng phê duyệt cấp nền tảng (quyền `rbac.admin`). */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { defineMessages, t } from "@/lib/i18n";
import { PolicyThresholdsPanel } from "@/components/admin/PolicyThresholdsPanel";

const MSG = defineMessages({
  desc: { id: "admin.shell.policies-desc", defaultMessage: "Ngưỡng tự động duyệt, ngưỡng chuyển cấp và số người duyệt tối đa — cấu hình dùng chung cho cả nền tảng.", description: "Mô tả dưới tiêu đề màn quản trị policies" },
});

export function AdminPoliciesPage() {
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.policies)}
      desc={t(MSG.desc)}
      capability="rbac.admin"
    >
      <PolicyThresholdsPanel />
    </AdminPage>
  );
}
