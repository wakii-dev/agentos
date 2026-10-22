/** Trang `/admin/settings` — cờ tính năng theo chuỗi, miền email được nhận thông báo + đăng nhập SSO (quyền `admin_flags.manage`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { NotifyRecipientDomainsPanel } from "@/components/admin/NotifyRecipientDomainsPanel";
import { SsoProvidersPanel } from "@/components/admin/SsoProvidersPanel";
import { TenantFlagsPanel } from "@/components/admin/TenantFlagsPanel";

export function AdminSettingsPage() {
  return (
    <AdminPage
      title="Cấu hình nền tảng"
      desc="Bật/tắt tính năng cho từng chuỗi, miền email được nhận thông báo và nút đăng nhập SSO. Khác trang Cài đặt cá nhân — đây là cấu hình cấp nền tảng, có ghi kiểm toán."
      capability="admin_flags.manage"
    >
      <div className="flex flex-col gap-10">
        <TenantFlagsPanel />
        <NotifyRecipientDomainsPanel />
        <SsoProvidersPanel />
      </div>
    </AdminPage>
  );
}
