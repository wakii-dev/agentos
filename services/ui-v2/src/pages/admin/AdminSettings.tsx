/** Trang `/admin/settings` — cờ tính năng theo chuỗi (quyền `admin_flags.manage`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { TenantFlagsPanel } from "@/components/admin/TenantFlagsPanel";

export function AdminSettingsPage() {
  return (
    <AdminPage
      title="Cấu hình nền tảng"
      desc="Bật/tắt tính năng cho từng chuỗi. Khác trang Cài đặt cá nhân — đây là cấu hình cấp nền tảng, có ghi kiểm toán."
      capability="admin_flags.manage"
    >
      <TenantFlagsPanel />
    </AdminPage>
  );
}
